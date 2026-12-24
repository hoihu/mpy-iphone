#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 q;
layout(location = 1) in vec2 t;            // metres across (left positive), along
layout(location = 0) out vec3 w;
layout(location = 1) out vec2 uv;
layout(location = 2) out vec4 hz;
layout(location = 3) out float lamp;
void main() {
    w = q;
    uv = t;
    hz = air(w - F.eye.xyz);
    lamp = beam(w);
    gl_Position = F.vp * vec4(w, 1.0);
}
