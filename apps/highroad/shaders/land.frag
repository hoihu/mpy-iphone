#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D macro;     // colour every 1.5 m, a: rock
layout(set = 1, binding = 1) uniform sampler2D light;     // sqrt(sun), sky
layout(set = 1, binding = 2) uniform sampler2D detail;    // structure of: r grass, g rock, b gravel
layout(set = 1, binding = 3) uniform sampler2D relief;    // slopes of: rg grass, ba rock
layout(location = 0) in vec3 w;
layout(location = 1) in vec3 nn;
layout(location = 2) in vec4 hz;
layout(location = 3) in vec3 kk;
layout(location = 4) in vec3 rk;
layout(location = 0) out vec4 o;
void main() {
    float d = kk.x;
    vec2 m = w.xy * (1.0 / 3072.0);
    vec4 g = texture(macro, m);
    vec4 L = texture(light, m);
    vec3 n = normalize(nn);
    float near = exp(-d * 0.012);
    // grass lies flat; rock is wrapped round the slope
    vec2 rock = (abs(n.x) > abs(n.y) ? w.yz : w.xz) * 0.115;
    rock = mix(rock, w.xy * 0.115, step(0.80, n.z));
    rock = mix(rock, rk.xy, rk.z);
    float r = clamp(g.a * 1.5 - 0.2, 0.0, 1.0);
    vec4 a = texture(detail, w.xy * 0.31), b = texture(detail, rock);
    vec4 c = texture(detail, w.yx * 0.083), e2 = texture(detail, w.xy * 0.019);
    float s = mix(a.r, b.g, r);
    float mid = mix(c.r, c.g * 0.6 + c.r * 0.4, r), big = mix(e2.g * 0.5 + e2.r * 0.5, e2.g, r);
    // no two scales repeat together; far away the coarse ones are all there is
    float k = (s * s * 4.0) * (0.15 + mid * mid * 3.4) * (0.30 + big * big * 2.8);
    k = mix(k, 1.0, 0.12);
    s = mix(0.5, s, 0.25 + 0.75 * near);
    vec3 alb = g.rgb * g.rgb * k;
    // hollows between the blades are greener and darker, the tips dry
    alb *= mix(vec3(1.0), mix(vec3(0.72, 0.98, 0.62), vec3(1.14, 1.0, 0.80), clamp(k * 0.75, 0.0, 1.0)), 1.0 - r);
    alb *= mix(vec3(0.74, 1.36, 0.42), vec3(1.22, 1.06, 0.90), r);      // a summer's day as one remembers it
    vec2 e = mix(texture(relief, w.xy * 0.31).rg, texture(relief, rock).ba, r) * 2.0 - 1.0;
    float bump = clamp(1.0 + dot(e, F.sun.xy) * 2.4 * near, 0.0, 2.6);
    float snow = F.fogs.w * smoothstep(0.62, 0.86, n.z - 0.10 * s);
    alb = mix(alb, vec3(0.72, 0.76, 0.82), snow);
    alb *= 1.0 - 0.45 * F.sunc.w * (1.0 - snow);
    float sun = L.r * L.r * bump * (1.0 - F.skyc.w);
    float thru = kk.z * (1.0 - r);         // low sun shines through the grass when you look towards it
    vec3 col = alb * (F.sunc.rgb * sun * (1.0 + thru) + F.skyc.rgb * L.g * (0.75 + 0.5 * s));
    col += alb * vec3(1.0, 0.93, 0.78) * kk.y * 1.6;
    o = finish(col * hz.a + hz.rgb);
}
