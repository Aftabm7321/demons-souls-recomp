/* See cpu-features.h. SDL asks for these only about 32-bit ARM's NEON; this build is arm64. */
#include "cpu-features.h"
AndroidCpuFamily android_getCpuFamily(void) { return ANDROID_CPU_FAMILY_ARM64; }
uint64_t android_getCpuFeatures(void) { return 0; }
