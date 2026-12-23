#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(push_constant) uniform Pc { vec4 m0, m1, m2, lr, lg, lb, k, tint; } P;
layout(set = 0, binding = 1) uniform sampler2D t_col;      // colour, roughness
layout(set = 0, binding = 2) uniform sampler2D t_nor;      // normal xy, cavity, metal
layout(set = 0, binding = 3) uniform sampler2D t_env;      // what shines: left sharp, right soft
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
    vec3 n = normalize(T * xy.x + B * xy.y + N * sqrt(max(1.0 - dot(xy, xy), 0.05)));
    vec3 alb = c.rgb * c.rgb * i_c.rgb;
    float metal = clamp(m.a * step(0.0, P.k.y) + abs(P.k.y) * i_uv.w, 0.0, 1.0), ao = m.b * i_c.a;
    float rough = clamp(c.a * P.k.x * i_uv.z, 0.12, 1.0);
    vec3 e = max(vec3(dot(P.lr.xyz, n) + P.lr.w, dot(P.lg.xyz, n) + P.lg.w, dot(P.lb.xyz, n) + P.lb.w), vec3(0.0));
    vec3 to = F.eye.xyz - i_w;
    float dist = length(to);
    vec3 v = to / dist;
    float nv = max(dot(n, v), 0.0);
    // reflections, as bright as it is where the thing stands
    vec3 r = reflect(-v, n);
    vec2 q = octa(r) * 0.96 + 0.02;
    vec3 env = mix(texture(t_env, vec2(q.x * 0.5, q.y)).rgb, texture(t_env, vec2(q.x * 0.5 + 0.5, q.y)).rgb, smoothstep(0.15, 0.6, rough));
    env *= env * 12.0;
    vec3 mean = vec3(P.lr.w, P.lg.w, P.lb.w);
    vec3 f0 = mix(vec3(0.04), alb, metal);
    vec3 fr = f0 + (max(vec3(1.0 - rough), f0) - f0) * pow(1.0 - nv, 5.0);
    vec3 spec = env * (mean * 2.4 + 0.04) * fr * ao;
    // the torch in the hand, the diamond
    vec3 h = F.hand.xyz - i_w;
    float h2 = dot(h, h);
    h *= inversesqrt(h2);
    float hl = F.hand.w / (h2 + 0.90), a = rough * rough;
    e += TORCH * (hl * max(dot(n, h), 0.0));
    spec += TORCH * (hl * min(ggx(max(dot(n, normalize(h + v)), 0.0), a), 30.0) * 0.3 * step(0.0, dot(n, h))) * fr;
    vec3 g = F.gem.xyz - i_w;
    float g2 = dot(g, g);
    e += F.gemc.rgb * (F.gem.w / (g2 + 0.2) * max(dot(n, g * inversesqrt(g2)), 0.0));
    vec3 x = alb * (1.0 - metal) * e * ao + spec + alb * P.k.z;
    o = vec4(film(dust(x, dist)), 1.0);
}
