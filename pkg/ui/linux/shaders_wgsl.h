#pragma once

// C23 #embed when the compiler supports it (Clang 19+); otherwise a checked-in byte array so
// older Clang/GCC can still build the wgpu renderer.
#if defined(__clang__) && __clang_major__ >= 19
static const char ui_shaders_wgsl[] = {
#embed "shaders.wgsl.inc" suffix(,)
    0
};
#else
static const char ui_shaders_wgsl[] = {
#include "shaders_wgsl_fallback.inc"
};
#endif
