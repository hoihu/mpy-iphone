#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 q;
layout(location = 1) in vec2 t;
layout(location = 2) in vec4 c;            // colour, how thick
layout(location = 0) out vec2 uv;
layout(location = 1) out vec4 k;
void main() {
    uv = t; k = c;
    gl_Position = F.vp * vec4(q, 1.0);
}
