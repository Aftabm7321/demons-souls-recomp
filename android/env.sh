# Shared settings for android/setup.sh, build_deps.sh, build_so.sh, build_apk.sh, push_game.sh and push_bossrush.sh. Sourced, not run
# (bash 3.2 or newer: macOS's /bin/bash is 3.2). The APK is built on Linux, macOS or Windows (Git Bash /
# MSYS2); only where the Android SDK lives and the name of the NDK's host tools differ.
#
#   ANDROID_HOME         the Android SDK. Default: deps/android/sdk in this folder (android/setup.sh fetches it
#                        there; nothing is installed system-wide, NOTES fix 242). An SDK an earlier setup made in
#                        Android Studio's place (~/Android/sdk, ~/Library/Android/sdk, %LOCALAPPDATA%\Android\Sdk)
#                        with the tested NDK is used as it is when this folder has none (and never cleaned up)
#   ANDROID_NDK          the NDK (default: the newest under $ANDROID_HOME/ndk)
#   DES_ANDROID_PREFIX   SDL2 + glslang for arm64 (default: prefix-arm64 beside the SDK folder)
#   DES_ANDROID_SRC      their sources (default: src beside the SDK folder)
#   GRADLE_USER_HOME     Gradle's downloads and caches (default with the folder's own SDK: deps/android/gradle)
#   JAVA_HOME            a JDK 17 for Gradle. macOS, when unset: Homebrew's openjdk@17, else the one
#                        /usr/libexec/java_home -v 17 finds (macOS's own /usr/bin/java is only a stub)
# CMake and Ninja: the ones on PATH, else the setup's own (.venv, from setup/requirements.txt).
case "$(uname -s)" in
  Darwin)               DES_HOST_OS=darwin;  DES_NDK_HOST=darwin-x86_64;  DES_EXE=;     _sdk=$HOME/Library/Android/sdk ;;
  MINGW*|MSYS*|CYGWIN*) DES_HOST_OS=windows; DES_NDK_HOST=windows-x86_64; DES_EXE=.exe
                        _sdk=$(cygpath -u "${LOCALAPPDATA:-$USERPROFILE/AppData/Local}")/Android/Sdk ;;
  *)                    DES_HOST_OS=linux;   DES_NDK_HOST=linux-x86_64;   DES_EXE=;     _sdk=$HOME/Android/sdk ;;
esac
DES_NDK_V=28.2.13676358   # the tested NDK (android/setup.sh installs it)
_des_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
_own=$_des_root/deps/android/sdk
if [ -z "${ANDROID_HOME:-}" ]; then
  if [ ! -d "$_own" ] && [ -f "$_sdk/ndk/$DES_NDK_V/build/cmake/android.toolchain.cmake" ]; then
    ANDROID_HOME=$_sdk      # set up before the SDK moved into the folder: kept in use, never cleaned up
  else
    ANDROID_HOME=$_own
  fi
fi
export ANDROID_HOME
DES_OWN_SDK=; [ "$ANDROID_HOME" = "$_own" ] && DES_OWN_SDK=1
if [ -n "$DES_OWN_SDK" ] && [ -z "${GRADLE_USER_HOME:-}" ]; then   # Java reads it: C:/... on Windows
  GRADLE_USER_HOME=$_des_root/deps/android/gradle
  [ "$DES_HOST_OS" = windows ] && GRADLE_USER_HOME=$(cygpath -m "$GRADLE_USER_HOME")
  export GRADLE_USER_HOME
fi
# cmake + ninja from the setup's .venv after whatever is on PATH (Windows: Scripts, else bin)
for _v in "$_des_root/.venv/Scripts" "$_des_root/.venv/bin"; do
  if [ -x "$_v/cmake.exe" ] || [ -x "$_v/cmake" ]; then
    case ":$PATH:" in *":$_v:"*) ;; *) export PATH="$PATH:$_v" ;; esac
  fi
done
# The newest NDK by version number. Not "sort -V": macOS before 13 has no -V.
# A folder that is not there yet gives nothing, not an error: the callers run under "set -eo pipefail".
des_newest() { { ls "$1" 2>/dev/null || true; } | sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1; }   # names like 28.2.13676358
NDK=${ANDROID_NDK:-$ANDROID_HOME/ndk/$(des_newest "$ANDROID_HOME/ndk")}
_base=$(dirname "$ANDROID_HOME")
PREFIX=${DES_ANDROID_PREFIX:-$_base/prefix-arm64}
SRC_DIR=${DES_ANDROID_SRC:-$_base/src}
NDK_BIN=$NDK/toolchains/llvm/prebuilt/$DES_NDK_HOST/bin
if [ "$DES_HOST_OS" = darwin ] && [ -z "${JAVA_HOME:-}" ]; then
  for _j in /opt/homebrew/opt/openjdk@17 /usr/local/opt/openjdk@17; do
    [ -x "$_j/bin/java" ] && { export JAVA_HOME=$_j; break; }
  done
  [ -n "${JAVA_HOME:-}" ] || JAVA_HOME=$(/usr/libexec/java_home -v 17 2>/dev/null) || true
  [ -n "${JAVA_HOME:-}" ] && export JAVA_HOME
fi
# How the lifted code is made on this system (for the messages).
case $DES_HOST_OS in
  darwin)  DES_LIFT_HINT="mac/rebuild.sh venv game decrypt toolkit lift" ;;
  windows) DES_LIFT_HINT="SETUP.bat" ;;
  *)       DES_LIFT_HINT="linux/native/build.sh venv game decrypt toolkit lift" ;;
esac
