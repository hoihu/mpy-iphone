#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(push_constant) uniform Pc {
    vec4 m0, m1, m2;     // where it stands: three rows
    vec4 lr, lg, lb;     // the light round it: xyz the slope, w the mean, per colour
    vec4 k;              // gloss factor, metal, glow, uv scale
    vec4 tint;           // w: how much of the vertex colour
} P;
layout(location = 0) in vec3 p;
layout(location = 1) in vec4 n;
layout(location = 2) in vec4 t;
layout(location = 3) in vec2 uv;
layout(location = 4) in vec2 lm;
layout(location = 5) in vec4 c;
layout(location = 0) out vec4 o_uv;        // zw: vertex cavity, metal
layout(location = 1) out vec3 o_w;
layout(location = 2) out vec3 o_n;
layout(location = 3) out vec3 o_t;
layout(location = 4) out vec4 o_c;
void main() {
    vec3 w = vec3(dot(P.m0, vec4(p, 1.0)), dot(P.m1, vec4(p, 1.0)), dot(P.m2, vec4(p, 1.0)));
    o_n = normalize(vec3(dot(P.m0.xyz, n.xyz), dot(P.m1.xyz, n.xyz), dot(P.m2.xyz, n.xyz)));
    o_t = normalize(vec3(dot(P.m0.xyz, t.xyz), dot(P.m1.xyz, t.xyz), dot(P.m2.xyz, t.xyz)) + vec3(1e-4, 0.0, 0.0));
    o_w = w;
    o_uv = vec4(uv * P.k.w, lm);
    o_c = vec4(mix(vec3(1.0), c.rgb * c.rgb, P.tint.w) * P.tint.rgb, c.a);
    gl_Position = F.vp * vec4(w, 1.0);
}
