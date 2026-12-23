#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D light;
layout(set = 1, binding = 1) uniform sampler2D env;
layout(set = 1, binding = 2) uniform sampler2D detail;
layout(location = 0) in vec3 w;
layout(location = 1) in vec3 nn;
layout(location = 2) in vec4 col;
layout(location = 3) in vec4 hz;
layout(location = 4) in float lamp;
layout(location = 0) out vec4 o;
void main() {
    vec3 to = w - F.eye.xyz;
    vec3 v = normalize(to), n = normalize(nn);
    vec4 L = texture(light, w.xy * (1.0 / 3072.0));
    float sunv = min(L.r * L.r * 2.79, 1.0) * (1.0 - F.skyc.w);
    // concrete: pores, and stains that ran down
    float pore = texture(detail, (w.xy + w.zz) * 0.71).b, stain = texture(detail, vec2(w.x + w.y, w.z * 0.13) * 0.09).r;
    vec3 alb = col.rgb * col.rgb * mix((0.80 + pore * pore * 0.8) * (0.55 + stain * stain * 1.8), 1.0, min(col.a * 4.0, 1.0));
    vec3 c = alb * (F.sunc.rgb * sunv * max(dot(n, F.sun.xyz), 0.0) + F.skyc.rgb * (L.g * (0.62 + 0.38 * n.z)));
    c += alb * F.sunc.rgb * 0.10 * sunv * (1.0 - n.z);       // light thrown back by the ground
    vec3 r = reflect(v, n);
    float f = 1.0 - max(dot(-v, n), 0.0); f = f * f * f * f;
    c += bright(texture(env, octa(r))) * F.fog.w * col.a * (0.10 + 0.6 * f) * L.g;
    c += alb * lamp * (1.0 + 6.0 * col.a);
    o = finish(c * hz.a + hz.rgb);
}
