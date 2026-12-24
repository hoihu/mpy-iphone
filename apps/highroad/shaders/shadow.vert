#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 q;
layout(location = 1) in vec4 t;            // in the two nearest shadows of the 32
layout(location = 2) in vec4 c;            // which, strength
layout(location = 0) out vec4 uv;
layout(location = 1) out vec4 k;
layout(location = 2) out vec3 w;
void main() {
    uv = t; k = c; w = q;
    vec4 p = F.vp * vec4(q, 1.0);
    p.z += 0.00035 * p.w * 0.1;
    gl_Position = p;
}
