#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
// lamps, screens, lines of light
layout(push_constant) uniform Pc { vec4 k; } P;       // colour, strength
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec3 i_w;
layout(location = 4) in vec4 i_c;
layout(location = 0) out vec4 o;
void main() { o = vec4(film(haze(i_c.rgb * P.k.rgb * (P.k.w / F.look.x), distance(i_w, F.eye.xyz))), 1.0); }
