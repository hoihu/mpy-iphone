#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(push_constant) uniform Pc { vec4 m0, m1, m2, lr, lg, lb, k, tint; } P;
layout(set = 0, binding = 1) uniform sampler2D t_col;      // colour, how high the hair stands here
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec3 i_w;
layout(location = 2) in vec3 i_n;
layout(location = 3) in vec3 i_t;
layout(location = 0) out vec4 o;
void main() {
    vec4 c = texture(t_col, i_uv.xy);
    float h = P.m0.x, al = clamp((c.a - h) * 3.2 + 0.25 + P.m0.z, 0.0, 1.0);
    vec3 N = normalize(i_n), T = normalize(i_t), to = F.eye.xyz - i_w;
    float dist = length(to);
    vec3 v = to / dist, n = normalize(N + (c.a - 0.5) * 0.35 * T);
    float nv = clamp(dot(N, v), 0.0, 1.0);
    // light comes in between the hairs: dark at the roots, and softer round the edge than on a stone
    float deep = mix(0.42 + 0.34 * c.a, 1.0, max(h, i_uv.w)) * i_uv.z;
    vec3 alb = c.rgb * c.rgb;
    vec3 e = max(vec3(dot(P.lr.xyz, n) + P.lr.w, dot(P.lg.xyz, n) + P.lg.w, dot(P.lb.xyz, n) + P.lb.w), vec3(0.0));
    vec3 mean = vec3(P.lr.w, P.lg.w, P.lb.w);
    vec3 q = F.hand.xyz - i_w;
    float h2 = dot(q, q), hl = F.hand.w / (h2 + 0.90);
    q *= inversesqrt(h2);
    e += TORCH * (hl * max((dot(n, q) + 0.25) / 1.25, 0.0));
    // the sheen across the hair
    float a = dot(T, normalize(q + v)), b = dot(T, normalize(vec3(0.0, 1.0, 0.0) + v));
    a = 1.0 - a * a; b = 1.0 - b * b;
    a *= a * a; a *= a; b *= b * b; b *= b;
    vec3 sheen = (TORCH * (hl * a * max(dot(N, q) + 0.1, 0.0)) * 0.10 + mean * b * 0.10) * (0.35 + 0.65 * sqrt(alb));
    float rim = (1.0 - nv) * (1.0 - nv);
    vec3 x = (alb * e * (1.0 + 0.5 * rim) + sheen * (1.0 - i_uv.w * 0.5)) * deep;
    o = vec4(film(dust(x, dist)) * al, al);
}
