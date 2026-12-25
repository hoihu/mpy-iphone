#version 450
#extension GL_GOOGLE_include_directive : require
#define FRAG
#include "common.glsl"
layout(push_constant) uniform Pc { vec4 m0, m1, m2, lr, lg, lb, k, tint; } P;
layout(set = 0, binding = 1) uniform sampler2D t_col;
layout(set = 0, binding = 2) uniform sampler2D t_nor;
layout(set = 0, binding = 4) uniform sampler2D t_env;
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec3 i_w;
layout(location = 2) in vec3 i_n;
layout(location = 3) in vec3 i_t;
layout(location = 4) in vec4 i_c;
layout(location = 0) out vec4 o;
void main() {
    vec4 c = texture(t_col, i_uv.xy), m = texture(t_nor, i_uv.xy);
    vec3 N = normalize(i_n), T = normalize(i_t - N * dot(i_t, N)), B = cross(N, T);
    vec2 xy = m.xy * 2.0 - 1.0;
    vec3 n = N + T * xy.x + B * xy.y - N * (0.55 * dot(xy, xy));
    // where the paint is off there is steel, whatever the colour was
    float bare = m.a, metal = clamp(max(i_uv.w, bare) + P.k.y, 0.0, 1.0), ao = m.b * i_c.a;
    vec3 alb = c.rgb * c.rgb * mix(i_c.rgb, vec3(0.62), bare * (1.0 - i_uv.w));
    float glow = max(i_uv.z - 1.5, 0.0), rough = clamp(c.a * min(i_uv.z, 1.4) * P.k.x, 0.09, 1.0);
    vec3 e = max(vec3(dot(P.lr.xyz, n) + P.lr.w, dot(P.lg.xyz, n) + P.lg.w, dot(P.lb.xyz, n) + P.lb.w), vec3(0.0));
    vec3 to = F.eye.xyz - i_w;
    float dist = length(to);
    vec3 v = to / dist;
    float nv = max(dot(n, v), 0.0);
    vec4 q = mirror(t_env, onbox(i_w, reflect(-v, n), F.box.xyz, F.half_.xyz, F.at.xyz), rough);
    vec3 mean = vec3(P.lr.w, P.lg.w, P.lb.w);
    vec3 env = (q.rgb + F.fog.w * q.a * vec3(0.6, 0.75, 1.0)) * clamp(0.4 + dot(mean, vec3(1.3)), 0.49, 1.36);
    vec3 f0 = mix(vec3(0.045), alb, metal);
    float f5 = 1.0 - nv; f5 = f5 * f5 * f5 * f5 * f5;
    vec3 fr = f0 + max(0.95 - rough, 0.0) * f5;
    vec3 ds = vec3(0.0), sp = vec3(0.0);
    lights(i_w, n, v, rough, ds, sp);
    vec3 x = alb * (1.0 - metal * 0.9) * (e * ao + ds) + (env * ao + sp) * fr;
    float h = P.k.w;                          // red hot, from the rims inwards
    x += vec3(2.6, 0.55, 0.10) * (h * h * (0.05 + f5 * 1.6 + (1.0 - ao) * 1.5 + bare) * 0.42);
    x = mix(x, i_c.rgb * (glow * P.k.z / F.look.x), step(0.001, glow));
    o = vec4(film(haze(x, dist)), 1.0);
}
