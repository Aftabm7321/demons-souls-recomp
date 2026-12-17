# Sourced by android/setup.sh: what it says to the launcher when it runs under it (DS_GUI=1, no questions)
# and with DS_PROGRESS=jsonl (the protocol of setup/progress.py: one "@@DS {json}" line per event).
# Without those it does nothing and the scripts talk to a console as they always did.
#
# Steps, in the order of setup.sh (setup/android_op.py's plan lists the same ids, a test keeps them equal):
#   tools deps build apk install copy bossrush
DS_STEP=
ds_jsonl() { [ "${DS_PROGRESS:-}" = jsonl ]; }
ds_gui() { [ "${DS_GUI:-}" = 1 ]; }
# JSON string body: backslash, quote and control characters escaped (a Windows path is full of backslashes)
ds_esc() { printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' | tr '\r\n\t' '   ' | tr -d '\000-\010\013\014\016-\037'; }
ds_event() {   # ds_event ev 'json fields without braces'
  ds_jsonl || return 0
  printf '@@DS {"v":1,"t":%s,"ev":"%s"%s}\n' "$(date +%s).000" "$1" "${2:+,$2}"
}
ds_step() {    # ds_step id start|done|skip|fail [why]
  [ "$2" = start ] && DS_STEP=$1
  ds_event step "\"id\":\"$1\",\"state\":\"$2\"${3:+,\"why\":\"$(ds_esc "$3")\"}"
}
ds_progress() {   # ds_progress id done total unit
  ds_event progress "\"id\":\"$1\",\"done\":$2,\"total\":$3,\"unit\":\"$4\""
}
ds_msg() { ds_event msg "\"level\":\"${2:-info}\",\"text\":\"$(ds_esc "$1")\""; }
# ds_error code text [hint]: the error event of the current step (the caller exits)
ds_error() {
  local step=null; [ -n "$DS_STEP" ] && step="\"$DS_STEP\""
  ds_event error "\"step\":$step,\"code\":\"$1\",\"text\":\"$(ds_esc "$2")\"${3:+,\"hint\":\"$(ds_esc "$3")\"}"
}
# ninja's "[12/3456] Building ..." lines (stdin) as progress of step $1, at most one event per whole percent;
# every line goes on to stdout
ds_ninja_progress() {
  if ! ds_jsonl; then cat; return; fi
  awk -v id="$1" 'BEGIN{last=-1}
    { print; fflush() }
    match($0, /^\[[0-9]+\/[0-9]+\]/) {
      s = substr($0, 2, RLENGTH - 2); split(s, a, "/")
      pct = int(a[1] * 100 / a[2])
      if (pct != last || a[1] == a[2]) { last = pct
        printf "@@DS {\"v\":1,\"ev\":\"progress\",\"id\":\"%s\",\"done\":%d,\"total\":%d,\"unit\":\"files\"}\n", id, a[1], a[2]; fflush() }
    }'
}
# sdkmanager's "[=====   ] 42% Downloading ..." (it redraws one line with \r): progress of step $1. The percentage
# is one for the whole run, over all the packages (3% ... 100%), not one per package.
# $2 = packages to install (not needed), $3 = the step's share already done, $4 = the share this takes, $5 = the step's total.
ds_sdkmanager_progress() {
  if ! ds_jsonl; then cat; return; fi
  tr '\r' '\n' | awk -v id="$1" -v base="$3" -v span="$4" -v total="$5" 'BEGIN{best=0; lastp=-1}
    { print; fflush() }
    match($0, /[0-9]+% /) {
      p = substr($0, RSTART, RLENGTH - 2) + 0
      if (p > 100) p = 100
      if (p > best) best = p
      d = int(base + span * best / 100)
      if (d != lastp) { lastp = d
        printf "@@DS {\"v\":1,\"ev\":\"progress\",\"id\":\"%s\",\"done\":%d,\"total\":%d,\"unit\":\"%%\"}\n", id, d, total; fflush() }
    }'
}
# How much of the game folder is on the phone (the copy's progress): every few seconds `du` on the phone against
# `du` here, in the background until ds_copy_watch_stop. Needs $ADB, $SRC (the game folder) and the app's folder.
DS_WATCH_PID=
ds_copy_watch_start() {   # ds_copy_watch_start id game_dir
  ds_jsonl || return 0
  local id=$1 src=$2 total
  total=$(du -sk "$src" 2>/dev/null | cut -f1); [ "${total:-0}" -gt 0 ] 2>/dev/null || return 0
  (
    # The game goes to a staging folder first and is then moved into the app's folder (a copy on some phones, minutes
    # long, the staging folder shrinking while the other grows): both are counted, and the bar never goes back.
    # The last percent is the step's own end.
    local last=0 cap=$((total * 99 / 100))
    while sleep 4; do
      got=$(MSYS_NO_PATHCONV=1 "$ADB" shell "du -sk /sdcard/.desrecomp_stage/game /sdcard/Android/data/$PKG/files/game 2>/dev/null" 2>/dev/null | tr -d '\r' | awk '{s += $1} END {print s + 0}')
      [ -n "$got" ] && [ "$got" -ge 0 ] 2>/dev/null || continue
      [ "$got" -gt "$cap" ] && got=$cap
      [ "$got" -lt "$last" ] && got=$last
      last=$got
      ds_progress "$id" $((got * 1024)) $((total * 1024)) bytes
    done
  ) &
  DS_WATCH_PID=$!
}
ds_copy_watch_stop() {
  [ -n "$DS_WATCH_PID" ] && { kill "$DS_WATCH_PID" 2>/dev/null || true; wait "$DS_WATCH_PID" 2>/dev/null || true; }
  DS_WATCH_PID=
}
