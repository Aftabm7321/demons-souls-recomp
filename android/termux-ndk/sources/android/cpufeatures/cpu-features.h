/* Termux has no NDK, and SDL2's CMake build takes the NDK's cpufeatures library from ${ANDROID_NDK}
 * (android/build_deps.sh points it here). Only what SDL_cpuinfo.c uses, for an arm64 device. */
#ifndef CPU_FEATURES_H
#define CPU_FEATURES_H
#include <stdint.h>
typedef enum { ANDROID_CPU_FAMILY_UNKNOWN = 0, ANDROID_CPU_FAMILY_ARM, ANDROID_CPU_FAMILY_ARM64 = 4 } AndroidCpuFamily;
#define ANDROID_CPU_ARM_FEATURE_NEON (1ULL << 2)
AndroidCpuFamily android_getCpuFamily(void);
uint64_t android_getCpuFeatures(void);
#endif
