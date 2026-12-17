#!/bin/bash
# Boss rush for the phone: makes game_bossrush/ from your game/ (tools/make_boss_rush.py, as PLAY.bat and
# play.sh do) and copies only the files it changes -- about 30 files, 9 MB -- to the app's folder as
# files/game_bossrush, with the run timer's font in files/bossrush. The game reads them over files/game
# (PS3_GAME_OVERLAY) when the launcher screen's Game is "Boss rush"; nothing of files/game is changed.
# Run android/push_game.sh first, and again this script after an update of the game files or of the tool.
#
#   android/push_bossrush.sh
#
# Environment: DES_PY (the setup's Python: default .venv/bin/python, or $DES_VENV/bin/python), ADB.
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
DES_ROOT=$(cd "$here/.." && pwd)
. "$here/env.sh"
ADB=${ADB:-$ANDROID_HOME/platform-tools/adb$DES_EXE}
PKG=io.github.timboat.desrecomp${DES_APP_SUFFIX:-}     # DES_APP_SUFFIX=.name: build_apk.sh's id beside the usual app
DST=/sdcard/Android/data/$PKG/files
fail() { echo "ERROR: $*" >&2; exit 1; }
if [ "$DES_HOST_OS" = windows ]; then
  export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'
  winp() { cygpath -m "$1"; }
else
  winp() { printf '%s\n' "$1"; }
fi
PY=${DES_PY:-}
if [ -z "$PY" ]; then
  for c in "${DES_VENV:-$DES_ROOT/.venv}/bin/python" "${DES_VENV:-$DES_ROOT/.venv}/Scripts/python.exe"; do
    [ -x "$c" ] && PY=$c && break
  done
fi
[ -n "$PY" ] || fail "no setup Python (.venv): $DES_LIFT_HINT, or set DES_PY"
[ -f "$DES_ROOT/game/PS3_GAME/USRDIR/EBOOT.elf" ] || fail "no game/PS3_GAME/USRDIR/EBOOT.elf ($DES_LIFT_HINT)"
"$ADB" get-state >/dev/null 2>&1 || fail "no device (adb devices; accept the USB debugging prompt on the phone)"
"$ADB" shell "[ -f '$DST/game/PS3_GAME/USRDIR/EBOOT.elf' ]" || fail "the game is not on the phone yet: android/push_game.sh first"

"$PY" "$(winp "$DES_ROOT/tools/make_boss_rush.py")" || fail "game_bossrush could not be made from your game files (the messages above say why)"
[ -f "$DES_ROOT/bossrush/timer_font.bin" ] || fail "no bossrush/timer_font.bin after make_boss_rush.py"

# The files of game_bossrush/ that differ from game/ (by content: a hard link is the same file), as a small tree.
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
"$PY" - "$(winp "$DES_ROOT/game")" "$(winp "$DES_ROOT/game_bossrush")" "$(winp "$TMP/game_bossrush")" <<'EOF'
import filecmp, os, shutil, sys
game, br, out = sys.argv[1:4]
n = size = 0
for d, _, files in os.walk(br):
    for f in files:
        p = os.path.join(d, f)
        rel = os.path.relpath(p, br)
        g = os.path.join(game, rel)
        if os.sep not in rel:
            continue                      # the stamp file beside PS3_GAME
        if os.path.exists(g) and (os.path.samefile(p, g) or filecmp.cmp(p, g, shallow=False)):
            continue
        t = os.path.join(out, rel)
        os.makedirs(os.path.dirname(t), exist_ok=True)
        shutil.copyfile(p, t)
        n += 1; size += os.path.getsize(p)
print('  %d changed files, %.1f MB' % (n, size / 1e6))
if not 20 <= n <= 200:
    sys.exit('unexpected number of changed files: %d' % n)
EOF

STAGE=/sdcard/.desrecomp_stage_br
"$ADB" shell "rm -rf '$STAGE' && mkdir -p '$STAGE'"
"$ADB" push -q "$(winp "$TMP/game_bossrush")" "$STAGE/"
"$ADB" push -q "$(winp "$DES_ROOT/bossrush/timer_font.bin")" "$STAGE/timer_font.bin"
# Moved in by the phone's shell: adb push cannot make folders below Android/data on Android 13 (push_game.sh).
"$ADB" shell "rm -rf '$DST/game_bossrush' && mv '$STAGE/game_bossrush' '$DST/game_bossrush' &&
             mkdir -p '$DST/bossrush' && cp '$STAGE/timer_font.bin' '$DST/bossrush/timer_font.bin' &&
             rm -rf '$STAGE' && chmod -R a+rwX '$DST/game_bossrush' '$DST/bossrush'" ||
  fail "could not move the boss rush files into $DST"
echo "done: $DST/game_bossrush and $DST/bossrush/timer_font.bin (choose Boss rush on the app's first screen)"
