#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
// the land from 130 m on: the same colours without the blades and pebbles
layout(set = 1, binding = 0) uniform sampler2D macro;
layout(set = 1, binding = 1) uniform sampler2D light;
layout(set = 1, binding = 2) uniform sampler2D detail;
layout(set = 1, binding = 3) uniform sampler2D relief;
layout(location = 0) in vec3 w;
layout(location = 1) in vec3 nn;
layout(location = 2) in vec4 hz;
layout(location = 3) in vec3 kk;
layout(location = 0) out vec4 o;
void main() {
    vec2 m = w.xy * (1.0 / 3072.0);
    vec4 g = texture(macro, m);
    vec4 L = texture(light, m);
    float r = clamp(g.a * 1.5 - 0.2, 0.0, 1.0);
    vec4 c = texture(detail, w.yx * 0.083), e = texture(detail, w.xy * 0.019);
    float mid = mix(c.r, c.g * 0.6 + c.r * 0.4, r), big = mix(e.g * 0.5 + e.r * 0.5, e.g, r);
    float k = (0.15 + mid * mid * 3.4) * (0.30 + big * big * 2.8);
    k = mix(k, 1.0, 0.12);
    vec3 alb = g.rgb * g.rgb * k;
    alb *= mix(vec3(1.0), mix(vec3(0.72, 0.98, 0.62), vec3(1.14, 1.0, 0.80), clamp(k * 0.75, 0.0, 1.0)), 1.0 - r);
    alb *= mix(vec3(0.74, 1.36, 0.42), vec3(1.22, 1.06, 0.90), r);      // a summer's day as one remembers it
    float snow = F.fogs.w * smoothstep(0.62, 0.86, nn.z - 0.05);
    alb = mix(alb, vec3(0.72, 0.76, 0.82), snow);
    alb *= 1.0 - 0.45 * F.sunc.w * (1.0 - snow);
    float thru = kk.z * (1.0 - r);
    vec3 col = alb * (F.sunc.rgb * L.r * L.r * (1.0 - F.skyc.w) * (1.0 + thru) + F.skyc.rgb * L.g);
    o = finish(col * hz.a + hz.rgb);
}
