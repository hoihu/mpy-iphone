#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 p;
layout(location = 1) in vec4 n;
layout(location = 2) in vec4 t;
layout(location = 3) in vec2 uv;         // the beam's middle on the floor
layout(location = 4) in vec2 lm;         // height of the ceiling, brightness
layout(location = 5) in vec4 c;
layout(location = 0) out vec3 o_w;
layout(location = 1) out vec4 o_k;
layout(location = 2) out vec2 o_h;       // half the well's width
void main() { o_w = p; o_k = vec4(uv, lm); o_h = vec2(c.r * 1.275); gl_Position = F.vp * vec4(p, 1.0); }
