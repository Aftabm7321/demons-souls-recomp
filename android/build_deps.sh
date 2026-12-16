#!/bin/bash
# Builds SDL2 2.30.12 and glslang 15.4.0 for arm64-v8a (Android API 29) into one prefix, for
# android/build_so.sh. glslang without SPIRV-Tools (ENABLE_OPT=OFF): the Vulkan backend's shaders do not
# need its optimizer (rsx_shader_spirv.cpp). Sources are downloaded into deps/android/src (beside the SDK:
# android/env.sh), which setup/cleanup.py --android deletes once the prefix is built. Runs on Linux, macOS and
# Windows (Git Bash): android/env.sh.
#
#   android/build_deps.sh
#
# Environment: android/env.sh (ANDROID_HOME, ANDROID_NDK, DES_ANDROID_PREFIX, DES_ANDROID_SRC).
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
# In Termux on an Android device the compiler is Termux's own clang: no NDK and none of env.sh.
ON_DEVICE=; [ "$(uname -o 2>/dev/null)" = Android ] && ON_DEVICE=1
if [ -n "$ON_DEVICE" ]; then
  root=$(cd "$here/.." && pwd)
  SRC=${DES_ANDROID_SRC:-$root/deps/android/src}
  OUT=${DES_ANDROID_PREFIX:-$root/deps/android/prefix-arm64}
else
  . "$here/env.sh"
  SRC=$SRC_DIR
  OUT=$PREFIX
fi
SDL_V=2.30.12
GLSLANG_V=15.4.0
[ -n "$ON_DEVICE" ] || [ -f "$NDK/build/cmake/android.toolchain.cmake" ] || { echo "ERROR: no NDK at '$NDK' (ANDROID_NDK)" >&2; exit 1; }
mkdir -p "$SRC"
cd "$SRC"
[ -d SDL2-$SDL_V ] || curl -fsSL https://github.com/libsdl-org/SDL/releases/download/release-$SDL_V/SDL2-$SDL_V.tar.gz | tar xz
[ -d glslang-$GLSLANG_V ] || curl -fsSL https://github.com/KhronosGroup/glslang/archive/refs/tags/$GLSLANG_V.tar.gz | tar xz
X=(-G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$OUT")
SDL_X=()
if [ -n "$ON_DEVICE" ]; then
  flags=--target=aarch64-linux-android29
  X+=(-DANDROID_NDK="$here/termux-ndk")   # the one NDK file SDL2 wants: android/termux-ndk
  # This libSDL2 is only linked against: at run time the APK's own is used. So libmain.so must ask for
  # "libSDL2.so" (Termux's cmake would give it a versioned soname), and SDL's OpenGL ES renderer is not needed.
  SDL_X=(-DSDL_OPENGLES=OFF -DCMAKE_PLATFORM_NO_VERSIONED_SONAME=ON)
  X+=(-DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ -DCMAKE_C_FLAGS=$flags -DCMAKE_CXX_FLAGS=$flags)
else
  X+=(-DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=29)
fi
cmake -S SDL2-$SDL_V -B build-sdl "${X[@]}" -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TEST=OFF ${SDL_X[@]+"${SDL_X[@]}"}
ninja -C build-sdl install
cmake -S glslang-$GLSLANG_V -B build-glslang "${X[@]}" -DENABLE_OPT=OFF -DGLSLANG_TESTS=OFF \
      -DENABLE_GLSLANG_BINARIES=OFF -DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON
ninja -C build-glslang install
echo "SDL2 $SDL_V + glslang $GLSLANG_V for arm64-v8a in $OUT"
# The Java side of SDL (org.libsdl.app) in android/app/src/main/java is SDL2-$SDL_V/android-project's, unchanged.
