#!/data/data/com.termux/files/usr/bin/bash
# Builds Demon's Souls on an Android handheld or phone, in Termux, from your own disc: no computer.
#
#   bash termux_build.sh [/sdcard/Download/yourdisc.iso]
#
# This one file is enough: run outside a copy of the repository, it downloads the release's source into
# ~/demons-souls-recomp and goes on there. A .dkey file next to an encrypted image is picked up by itself; a
# dumped disc folder also works. It installs the Termux packages, extracts and decrypts the game, recompiles
# its code (setup/setup.py --lift-only, the desktop setup's own steps), builds SDL2 and glslang
# (android/build_deps.sh) and the game library, and puts the game files and the library in
# /sdcard/DemonsSoulsRecomp, where the app (the "shell" APK) reads them. Safe to run again: finished steps are
# skipped. Keep the device on the charger and Termux open.
# The game files and the library are made from your disc: they are for your devices only. Never share them.
#
# Environment: JOBS (compile jobs; default by free memory, at most 4), DES_TAG (release to download),
# DES_HOME (where to download to), DES_SRC_ARCHIVE (a source .tar.gz already on the device),
# DES_SHARED (default /sdcard/DemonsSoulsRecomp), DES_ANDROID_PREFIX / DES_ANDROID_SRC (build_deps.sh).
set -eo pipefail
REPO=timboat/demons-souls-recomp
DES_TAG=${DES_TAG:-}   # the release workflow writes the tag here in the copy it attaches to a release
TOTAL=6
NEED_GAME=8500   # MB: the extracted game files
NEED_BUILD=3000  # MB: toolkit, recompiled code, SDL2 + glslang, the library and its copy in the app
NEED_PKG=1500    # MB: the Termux packages
NEED_SPARE=1000  # MB

fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
step() { N=$((${N:-0} + 1)); printf '\n[%s/%s] %s   (%s min so far)\n' "$N" "$TOTAL" "$*" "$((SECONDS / 60))"; }
free_mb() { df -Pk "$1" | awk 'NR==2 {print int($4 / 1024)}'; }

[ "$(uname -o 2>/dev/null)" = Android ] && command -v pkg >/dev/null ||
  fail "this script runs in Termux (https://termux.dev) on an Android device"
[ "$(uname -m)" = aarch64 ] || fail "this needs a 64-bit ARM device; this one is $(uname -m)"
api=$(getprop ro.build.version.sdk 2>/dev/null || true)
[ -z "$api" ] || [ "$api" -ge 30 ] || fail "this needs Android 11 or newer (the app reads the game with 'All files access')"

# Outside a copy of the repository: fetch one, then run the script in it.
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
if [ ! -f "$root/setup/setup.py" ]; then
  root=${DES_HOME:-$HOME/demons-souls-recomp}
  printf '\nGetting the port into %s\n' "$root"
  mkdir -p "$root"
  command -v curl >/dev/null || pkg install -y curl || fail "could not install curl"
  archive=${DES_SRC_ARCHIVE:-}
  if [ -z "$archive" ]; then
    if [ -z "$DES_TAG" ]; then   # where the "latest release" page leads names the tag
      DES_TAG=$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/$REPO/releases/latest") ||
        fail "could not reach github.com: check the internet connection and run this again"
      DES_TAG=${DES_TAG##*/}
    fi
    archive=$root/source-$DES_TAG.tar.gz
    [ -f "$archive" ] || {
      curl -fL --retry 3 -o "$archive.part" "https://github.com/$REPO/archive/refs/tags/$DES_TAG.tar.gz" ||
        fail "could not download release $DES_TAG: check the internet connection and run this again"
      mv "$archive.part" "$archive"
    }
  fi
  # Unpacked over what is there: game/, deps/ and port/ are not in the archive, so finished work stays.
  tar -xzf "$archive" -C "$root" --strip-components=1 || fail "the source archive $archive is damaged: delete it and run this again"
  [ -f "$root/android/termux_build.sh" ] && [ -f "$root/setup/setup.py" ] ||
    fail "release ${DES_TAG:-in $archive} has no on-device build (it is from before this was added)"
  exec bash "$root/android/termux_build.sh" "$@"
fi
here=$root/android
case $(cd "$root" && pwd -P) in
  /sdcard/*|/storage/*) fail "shared storage cannot hold the build: move this folder into Termux's home (cp -r \"$root\" ~/)" ;;
esac

# Everything is also written to a log, for bug reports.
mkdir -p "$root/port"
log=$root/port/termux_build.log
exec > >(tee -a "$log") 2>&1
export PYTHONUNBUFFERED=1
printf '\n=== termux_build.sh, %s\n' "$(date)"
trap 'rc=$?; [ $rc = 0 ] || printf "\nStopped. The log is %s. Running this again goes on where it stopped.\n" "$log"' EXIT
command -v termux-wake-lock >/dev/null && termux-wake-lock || true   # the build must go on with the screen off

# --- 1: storage ----------------------------------------------------------------------------------
step "Storage"
shared=${DES_SHARED:-/sdcard/DemonsSoulsRecomp}
writable() { mkdir -p "$shared" 2>/dev/null && : > "$shared/.write_test" 2>/dev/null && rm -f "$shared/.write_test"; }
if ! writable; then
  echo "Termux needs access to shared storage (for your disc image, and to hand the result to the app)."
  command -v termux-setup-storage >/dev/null && termux-setup-storage
  [ -t 0 ] || fail "cannot write $shared: run termux-setup-storage, allow it, and run this again"
  read -r -p "Allow it in the window that opened, then press Enter here... " _
  writable || fail "still cannot write $shared (Android Settings > Apps > Termux > Permissions > Files)"
fi

game_done=; [ -f "$root/game/.extracted" ] || [ -f "$root/game/PS3_GAME/USRDIR/EBOOT.elf" ] && game_done=1
need=$NEED_SPARE
if [ -z "$game_done" ]; then   # what an earlier, stopped run extracted already counts
  got=$(du -skL "$root/game" 2>/dev/null | awk '{print int($1 / 1024)}' || true)   # no game/ yet: nothing
  [ "${got:-0}" -ge "$NEED_GAME" ] || need=$((need + NEED_GAME - ${got:-0}))
fi
[ -f "$root/port/build_termux/libmain.so" ] || need=$((need + NEED_BUILD))
command -v clang >/dev/null || need=$((need + NEED_PKG))
have=$(free_mb "$shared")
echo "free: ${have} MB, needed: about ${need} MB"
[ "$have" -ge "$need" ] || fail "not enough free storage: about $((need - have)) MB more is needed"

# The game files live in shared storage, where the app can read them: game/ here is a link to them.
if [ -z "$game_done" ] && [ ! -e "$root/game" ]; then
  mkdir -p "$shared/game"
  ln -s "$shared/game" "$root/game"
elif [ -L "$root/game" ]; then
  mkdir -p "$shared/game"
fi

# The disc image: the argument, or the one Demon's Souls image in the usual folders.
if [ $# -eq 0 ] && [ -z "$game_done" ]; then
  found=()
  for d in /sdcard/Download /sdcard/ROMs/ps3 "$shared"; do
    for f in "$d"/*[Dd]emon*[Ss]oul*.iso "$d"/*[Dd]emon*[Ss]oul*.zip; do
      [ -f "$f" ] && found+=("$f")
    done
  done
  if [ ${#found[@]} -eq 1 ]; then
    echo "disc image: ${found[0]}"
    set -- "${found[0]}"
  else
    [ ${#found[@]} -eq 0 ] || printf 'found: %s\n' "${found[@]}"
    fail "say which disc image to use: bash termux_build.sh /sdcard/Download/yourdisc.iso"
  fi
fi
if [ $# -gt 0 ] && [ "${1#-}" = "$1" ] && [ -z "$game_done" ] && [ ! -e "$1" ]; then
  fail "no such disc image: $1"
fi

# --- 2: packages ---------------------------------------------------------------------------------
step "Termux packages"
want=(clang lld cmake ninja git python python-pycryptodomex vulkan-headers libglvnd-dev curl)
missing() { need_pkg=(); for p in "${want[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || need_pkg+=("$p"); done; [ ${#need_pkg[@]} -gt 0 ]; }
if missing; then
  echo "installing: ${need_pkg[*]}"
  pkg install -y "${need_pkg[@]}" || { pkg update -y && pkg install -y "${need_pkg[@]}"; } || true
  ! missing || fail "could not install: ${need_pkg[*]}. Run 'pkg upgrade' (it updates Termux), then this again."
fi
echo "all there"

# --- 3: the game ---------------------------------------------------------------------------------
step "The game files and code, from your disc"
# a half-made clone (stopped while downloading) is removed, so that setup clones it again
r=$root/deps/ps3recomp
[ ! -d "$r/.git" ] || git -C "$r" rev-parse -q --verify HEAD >/dev/null 2>&1 || rm -rf "$r"
python "$root/setup/setup.py" --lift-only "$@"
[ -f "$root/port/.lifted" ] || fail "the game's code was not recompiled (see above)"

# --- 4: libraries --------------------------------------------------------------------------------
step "SDL2 and glslang (about 2 minutes)"
prefix=${DES_ANDROID_PREFIX:-$root/deps/android/prefix-arm64}
if [ -f "$prefix/.built" ]; then
  echo "already built"
else
  bash "$here/build_deps.sh" > "$root/port/build_deps.log" 2>&1 ||
    { tail -n 30 "$root/port/build_deps.log"; fail "SDL2 / glslang did not build (port/build_deps.log)"; }
  : > "$prefix/.built"
  echo "built"
fi

# --- 5: the library ------------------------------------------------------------------------------
if [ -z "${JOBS:-}" ]; then   # a compiler can take 2 GB
  JOBS=$(awk '/^MemAvailable/ {n = int($2 / 2000000); print (n < 1 ? 1 : n > 4 ? 4 : n)}' /proc/meminfo)
fi
step "The game library ($JOBS at a time; about 12 minutes on a Snapdragon 8 Gen 2)"
build=$root/port/build_termux
# as android/build_so.sh, with Termux's clang in place of the NDK toolchain; -g0: the phone's storage
flags="--target=aarch64-linux-android29 -ffp-contract=off -g0 -w"   # -w: progress lines, not screens of warnings
cmake -S "$root/project" -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Fast \
      -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
      -DCMAKE_PREFIX_PATH="$prefix" -DCMAKE_FIND_ROOT_PATH="$prefix" -DSDL2_DIR="$prefix/lib/cmake/SDL2" \
      -DCMAKE_C_FLAGS="$flags" -DCMAKE_CXX_FLAGS="$flags" -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
      -DDS_LIFT_OPT=ON -DDS_LIFT_OPT_PASSES=drain,mem,so,cs,cr,noalias,vscr,vbyte,nan,tail \
      -DDS_AVX2=OFF -DDS_BOOT_HARNESS=ON -DPS3RECOMP_BUILD_TESTS=OFF \
      -DPS3RECOMP_FFMPEG_RUNTIME=OFF -DPS3RECOMP_RSX_VULKAN=ON \
      -DPS3RECOMP_DIR="$root/deps/ps3recomp" -DRECOMP_DIR="$root/port/recompiled" -DSPU_DIR="$root/port/spu" \
      > "$root/port/cmake.log" 2>&1 ||
  { tail -n 30 "$root/port/cmake.log"; fail "cmake could not configure the build (port/cmake.log)"; }
ninja -C "$build" -j "$JOBS" DemonsSoulsRecomp ||
  fail "the build failed (see above). Run this again to go on; if it was killed for memory, run: JOBS=2 bash $here/termux_build.sh"

# --- 6: hand over --------------------------------------------------------------------------------
step "Handing over to the app"
mkdir -p "$shared/lib"
cp "$PREFIX/lib/libc++_shared.so" "$shared/lib/" || fail "could not copy to $shared/lib"
cp "$build/libmain.so" "$shared/lib/libmain.so.part" && mv "$shared/lib/libmain.so.part" "$shared/lib/libmain.so" ||
  fail "could not copy to $shared/lib"
if [ ! -L "$root/game" ] && [ ! -f "$shared/game/PS3_GAME/USRDIR/EBOOT.elf" ]; then
  echo "note: the game files are in $root/game (not moved). The app reads $shared/game."
fi
printf '\nDone in %s minutes. Game files and library are in %s.\n' "$((SECONDS / 60))" "$shared"
echo "Now install the app (the Android APK of the same release), open it, and allow it file access when it asks."
