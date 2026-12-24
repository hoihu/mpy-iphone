#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(push_constant) uniform Pc { vec4 m0, m1, m2, lr, lg, lb, k, tint; } P;
layout(set = 0, binding = 1) uniform sampler2D t_col;
layout(set = 0, binding = 2) uniform sampler2D t_nor;
layout(set = 0, binding = 3) uniform sampler2D t_env;
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec3 i_w;
layout(location = 0) out vec4 o;
void main() {
    float t = F.eye.w;
    vec2 a = texture(t_nor, i_w.xz * 0.55 + vec2(t * 0.021, t * 0.013)).xy + texture(t_nor, i_w.zx * 0.83 - vec2(t * 0.017, -t * 0.024)).xy - 1.0;
    a += 0.05 * vec2(sin(i_w.x * 9.0 + t * 1.7), cos(i_w.z * 8.0 + t * 1.3));
    vec3 n = normalize(vec3(a.x * 0.35, 1.0, a.y * 0.35));
    vec3 to = F.eye.xyz - i_w;
    float dist = length(to);
    vec3 v = to / dist;
    float fr = 0.03 + 0.97 * pow(1.0 - max(dot(n, v), 0.0), 5.0);
    vec2 q = octa(reflect(-v, n)) * 0.96 + 0.02;
    vec3 e = texture(t_env, vec2(q.x * 0.5, q.y)).rgb;
    e *= e * 12.0;
    vec3 mean = vec3(P.lr.w, P.lg.w, P.lb.w);
    // the floor of the pool, bent and tinted
    vec2 fl = i_w.xz / 2.4 - v.xz / max(v.y, 0.2) * 0.2 + a * 0.05;
    vec4 f = texture(t_col, fl);
    float ca = pow(1.0 - abs(texture(t_nor, i_w.xz * 0.9 + t * 0.03).x + texture(t_nor, i_w.zx * 1.1 - t * 0.026).y - 1.0), 14.0);
    vec3 x = f.rgb * f.rgb * vec3(0.16, 0.62, 0.62) * mean * (0.9 + 1.4 * ca) + vec3(0.01, 0.05, 0.05);
    x *= P.tint.rgb;                         // deep down there is little of that
    o = vec4(film(dust(x * (1.0 - fr) + e * (mean * 2.0 + 0.05) * fr, dist)), 1.0);
}
