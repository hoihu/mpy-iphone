#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 p;
layout(location = 1) in vec4 n;
layout(location = 2) in vec4 t;
layout(location = 3) in vec2 uv;
layout(location = 4) in vec2 lm;
layout(location = 5) in vec4 c;
layout(location = 0) out vec4 o_uv;
layout(location = 1) out vec3 o_w;
layout(location = 2) out vec3 o_n;
layout(location = 3) out vec3 o_t;
layout(location = 4) out vec4 o_c;
layout(location = 6) out vec3 o_b;
layout(location = 5) out vec4 o_l;       // where light comes from: the middle of the roof; how thick the haze is
layout(push_constant) uniform Pc { vec4 a, b, s, r, mid, hf, at; } P;
void main() {
    o_uv = vec4(uv, lm); o_w = p; o_n = normalize(n.xyz); o_t = normalize(t.xyz); o_b = cross(o_n, o_t); o_c = vec4(c.rgb * c.rgb, c.a);
    o_l = vec4(normalize(P.mid.xyz + vec3(0.0, P.hf.y * 1.2, 0.0) - p), exp(-distance(p, F.eye.xyz) * F.look.y));
    gl_Position = F.vp * vec4(p, 1.0);
}
