#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
// the reactor's heart: plasma that boils
layout(push_constant) uniform Pc { vec4 m0, m1, m2, lr, lg, lb, k, tint; } P;
layout(set = 0, binding = 1) uniform sampler2D t_spr;
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec3 i_w;
layout(location = 2) in vec3 i_n;
layout(location = 0) out vec4 o;
void main() {
    vec3 n = normalize(i_n), v = normalize(F.eye.xyz - i_w);
    float t = F.eye.w, nv = max(dot(n, v), 0.0);
    vec3 p = n * 3.0 + vec3(0.0, t * 0.5, 0.0);
    p += 0.7 * sin(p.yzx * 1.7 + t * 1.1); p += 0.45 * sin(p.zxy * 3.1 - t * 1.7);
    float a = 0.5 + 0.5 * sin(p.x * 2.0 + p.y) * sin(p.y * 2.3 - p.z) , b = 0.5 + 0.5 * sin(p.z * 5.0 + p.x * 4.0 + t * 3.0);
    float h = a * 0.7 + b * 0.3;
    vec3 x = mix(P.tint.rgb * 0.5, vec3(1.0), smoothstep(0.45, 0.95, h)) * (0.6 + 1.9 * h * h) + P.tint.rgb * pow(1.0 - nv, 2.0) * 2.0;
    o = vec4(film(x * P.k.z / F.look.x), 1.0);
}
