#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 p;
layout(location = 1) in vec4 n;
layout(location = 2) in vec4 t;
layout(location = 3) in vec2 uv;
layout(location = 4) in vec2 lm;
layout(location = 5) in vec4 c;
layout(location = 0) out vec4 o_uv;     // zw: brightness, how solid it is (0 light only .. 1)
layout(location = 1) out vec4 o_c;
void main() {
    o_uv = vec4(uv, lm);
    float d = distance(p, F.eye.xyz);
    o_c = vec4(c.rgb * c.rgb, c.a) ;
    gl_Position = F.vp * vec4(p, 1.0);
}
