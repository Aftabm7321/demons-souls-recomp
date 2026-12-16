#!/data/data/com.termux/files/usr/bin/bash
# Builds the game on the Android device itself, in Termux, from your own disc: no computer.
#
#   bash android/termux_build.sh /sdcard/Download/yourdisc.iso
#
# (a dumped game folder also works; nothing is needed when game/ is already there). It installs the Termux
# packages it needs, extracts and decrypts the game, recompiles its code (setup/setup.py --lift-only, the
# desktop setup's own steps), builds SDL2 and glslang (android/build_deps.sh) and the game library, and puts
# libmain.so where the shell APK (android/build_apk.sh shell) looks for it. Safe to run again: finished
# steps are skipped. Keep Termux in front, the device on the charger, and allow about 18 GB of storage.
# The library holds code made from your own disc: it is for your devices only. Never share it.
#
# Environment: JOBS (compile jobs, default 4), DES_ANDROID_PREFIX / DES_ANDROID_SRC (build_deps.sh).
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
step() { printf '\n== %s (%s s so far)\n' "$*" "$SECONDS"; }
[ "$(uname -o 2>/dev/null)" = Android ] && command -v pkg >/dev/null || fail "this script runs in Termux on an Android device"

step "Termux packages"
need=()
for p in clang lld cmake ninja git python python-pycryptodomex vulkan-headers libglvnd-dev curl; do
  dpkg -s "$p" >/dev/null 2>&1 || need+=("$p")
done
[ ${#need[@]} -eq 0 ] || pkg install -y "${need[@]}"
command -v termux-wake-lock >/dev/null && termux-wake-lock || true   # the build must go on with the screen off

step "The game's code, from your disc"
python "$root/setup/setup.py" --lift-only "$@"
[ -f "$root/port/.lifted" ] || fail "the game's code was not recompiled (see above)"

step "SDL2 and glslang"
prefix=${DES_ANDROID_PREFIX:-$root/deps/android/prefix-arm64}
[ -f "$prefix/lib/libSDL2.so" ] && [ -f "$prefix/lib/libglslang.a" ] || bash "$here/build_deps.sh"

step "The game library (about 12 minutes on a Snapdragon 8 Gen 2)"
build=$root/port/build_termux
# as android/build_so.sh, with Termux's clang in place of the NDK toolchain; -g0: the phone's storage
flags="--target=aarch64-linux-android29 -ffp-contract=off -g0"
cmake -S "$root/project" -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Fast \
      -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
      -DCMAKE_PREFIX_PATH="$prefix" -DCMAKE_FIND_ROOT_PATH="$prefix" -DSDL2_DIR="$prefix/lib/cmake/SDL2" \
      -DCMAKE_C_FLAGS="$flags" -DCMAKE_CXX_FLAGS="$flags" -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
      -DDS_LIFT_OPT=ON -DDS_LIFT_OPT_PASSES=drain,mem,so,cs,cr,noalias,vscr,vbyte,nan,tail \
      -DDS_AVX2=OFF -DDS_BOOT_HARNESS=ON -DPS3RECOMP_BUILD_TESTS=OFF \
      -DPS3RECOMP_FFMPEG_RUNTIME=OFF -DPS3RECOMP_RSX_VULKAN=ON \
      -DPS3RECOMP_DIR="$root/deps/ps3recomp" -DRECOMP_DIR="$root/port/recompiled" -DSPU_DIR="$root/port/spu" ||
  fail "cmake could not configure the build"
ninja -C "$build" -j "${JOBS:-4}" DemonsSoulsRecomp || fail "the build failed (see above); run this again to go on"

step "Handing the library to the app"
# The app reads this folder only when it has "All files access"; Termux writes it after termux-setup-storage
out=/sdcard/DemonsSoulsRecomp/lib
if mkdir -p "$out" 2>/dev/null && cp "$build/libmain.so" "$PREFIX/lib/libc++_shared.so" "$out/" 2>/dev/null; then
  echo "copied to $out. In the app's settings allow \"All files access\", then start it."
else
  echo "built: $build/libmain.so"
  echo "Termux cannot write shared storage yet: run termux-setup-storage, allow it, and run this again."
fi
echo "done in $SECONDS s"
