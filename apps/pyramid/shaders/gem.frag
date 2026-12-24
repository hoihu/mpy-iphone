#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
// A cut diamond: light goes in, is thrown about by the facets, and comes out
// split into colours.
layout(push_constant) uniform Pc { vec4 m0, m1, m2, lr, lg, lb, k, tint; } P;
layout(set = 0, binding = 3) uniform sampler2D t_env;
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec3 i_w;
layout(location = 2) in vec3 i_n;
layout(location = 3) in vec3 i_t;
layout(location = 4) in vec4 i_c;
layout(location = 0) out vec4 o;
vec3 env(vec3 d) { vec2 q = octa(d) * 0.96 + 0.02; vec3 e = texture(t_env, vec2(q.x * 0.5, q.y)).rgb; return e * e * 12.0; }
void main() {
    vec3 n = normalize(i_n), v = normalize(i_w - F.eye.xyz);
    float nv = max(dot(n, -v), 0.0);
    vec3 r = reflect(v, n);
    // inside: against a facet at the back, made up from the angle of this one
    vec3 q = refract(v, n, 0.42);
    vec3 fa = floor(n.zxy * 3.0 + q.yzx * 4.0 + 0.5);
    vec3 bn = normalize(fa * 0.31 + vec3(0.13, 0.62, 0.21) - n * 0.5);
    vec3 b = reflect(q, bn);
    vec3 b2 = reflect(b, normalize(bn.yzx - 0.4 * n));
    vec3 c = vec3(env(normalize(b + n * 0.03)).r, env(b).g, env(normalize(b - n * 0.05)).b);
    c += 0.8 * vec3(env(normalize(b2 - n * 0.05)).r, env(b2).g, env(normalize(b2 + n * 0.06)).b);
    float fr = 0.17 + 0.83 * pow(1.0 - nv, 5.0);
    float tw = pow(max(fract(dot(b2, vec3(3.1, 5.3, 2.7)) + F.eye.w * 0.35), 0.0), 30.0);
    c = c * c / (c + 0.9);                       // dark facets beside blazing ones
    vec3 x = c * P.tint.rgb * 0.42 + env(r) * fr * 0.45 + P.tint.rgb * P.tint.rgb * (0.05 + 0.16 * (1.0 - nv) + P.k.z) + (0.4 + 0.6 * P.tint.rgb) * (tw * 2.4);
    o = vec4(film(x), 1.0);
}
