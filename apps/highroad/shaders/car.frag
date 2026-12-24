#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(push_constant) uniform P { vec4 r0, r1, r2, base, surf, more; } p;
layout(set = 1, binding = 0) uniform sampler2D env;
layout(set = 1, binding = 1) uniform sampler2D soft;      // the same, blurred: for rough things
layout(set = 1, binding = 2) uniform sampler2D light;
layout(location = 0) in vec3 w;
layout(location = 1) in vec3 nn;
layout(location = 2) in vec4 l;
layout(location = 3) in vec4 hz;
layout(location = 0) out vec4 o;
void main() {
    vec3 to = w - F.eye.xyz;
    float d = length(to);
    vec3 v = to / d, n = normalize(nn);
    if (dot(n, v) > 0.0) n = normalize(n - v * (dot(n, v) + 0.02));
    vec3 r = reflect(v, n);
    float nv = max(dot(-v, n), 0.0);
    float ao = l.x * l.x;
    float sunv = p.surf.w * (1.0 - F.skyc.w);
    float nl = max(dot(n, F.sun.xyz), 0.0) * smoothstep(0.10, 0.45, l.x);

    // the mirror picture is one place's; here trees and slopes near the car
    // stand before its sky: look up what the ground over there sees of it
    vec2 at = (w.xy + r.xy * (5.0 / (abs(r.z) + 0.22))) * (1.0 / 3072.0);
    vec4 T = texture(light, at);
    float block = mix(1.0, smoothstep(0.35, 0.95, T.g), 0.80 * (1.0 - smoothstep(0.35, 0.9, r.z)) * step(0.0, r.z));
    float ground = 0.35 + 0.65 * T.r * (1.0 - 0.7 * F.skyc.w);
    float up = smoothstep(-0.06, 0.06, r.z);
    vec3 sharp = bright(texture(env, octa(r)));
    vec3 blur = bright(texture(soft, octa(r)));
    vec3 grey = vec3(dot(blur, vec3(0.33)));
    sharp = mix(sharp, grey * 0.8, F.skyc.w * 0.8);
    vec3 e = mix(sharp, blur, smoothstep(0.05, 0.5, p.surf.x)) * F.fog.w * mix(ground, block, up) * p.more.x;

    float f5 = 1.0 - nv; f5 = f5 * f5 * f5 * f5 * f5;
    vec3 sky = bright(texture(soft, octa(n))) * F.fog.w * p.more.x;
    vec3 base = p.base.rgb;
    // road dirt climbs up the sills
    float dirt = p.more.z * (1.0 - smoothstep(0.10, 0.55, l.w)) ;
    base = mix(base, vec3(0.10, 0.085, 0.065), dirt);
    vec3 col = base * (1.0 - p.base.a * 0.75) * (F.sunc.rgb * sunv * nl + sky * ao * 0.95);
    // metal under lacquer: a wide sheen round the sun, and sparkle in it
    vec3 h = normalize(F.sun.xyz - v);
    float nh = max(dot(n, h), 0.0);
    float a2 = max(p.surf.x * p.surf.x, 0.0009); a2 *= a2;
    float q = nh * nh * (a2 - 1.0) + 1.0;
    float D = a2 / (q * q);
    vec3 F0 = mix(vec3(0.04), base, p.base.a);
    vec3 spec = (F0 + (max(vec3(1.0 - p.surf.x), F0) - F0) * f5) * (e * ao * l.x + F.sunc.rgb * sunv * nl * min(D, 60.0) * 0.25);
    vec3 fl = fract(l.yzw * vec3(310.0, 270.0, 290.0));
    float flake = step(0.86, fract(fl.x * 7.13 + fl.y * 3.71 + fl.z * 5.37)) * p.more.y / (1.0 + d * d * 0.30);
    spec += base * flake * F.sunc.rgb * sunv * nl * pow(nh, 14.0) * 6.0;
    // the coat of lacquer on top: sharp reflections, stronger at the edges
    float fc = (0.04 + 0.96 * f5) * p.surf.y * (1.0 - dirt);
    float qc = nh * nh * (0.000004 - 1.0) + 1.0;
    vec3 coat = sharp * F.fog.w * mix(ground, block, up) * p.more.x * (0.25 + 0.75 * ao)
        + F.sunc.rgb * sunv * step(0.0, nl - 0.001) * min(0.0006 / (qc * qc), 40.0);
    col = (col + spec) * (1.0 - fc) + coat * fc;
    col += p.base.rgb * p.surf.z;
    o = finish(col * hz.a + hz.rgb);
}
