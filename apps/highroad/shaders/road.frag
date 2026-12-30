#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D asphalt;   // structure, a: roughness
layout(set = 1, binding = 1) uniform sampler2D relief;    // slopes, b: height
layout(set = 1, binding = 2) uniform sampler2D light;
layout(set = 1, binding = 3) uniform sampler2D env;       // the sky as a mirror sees it
layout(location = 0) in vec3 w;
layout(location = 1) in vec2 uv;
layout(location = 2) in vec4 hz;
layout(location = 3) in float lamp;
layout(location = 0) out vec4 o;

float band(float x, float c, float h, float px) {         // a painted line, its edges one pixel soft
    return clamp((h - abs(x - c)) / px + 0.5, 0.0, 1.0);
}

void main() {
    vec3 to = w - F.eye.xyz;
    float d = length(to);
    vec3 v = to / d;
    float near = exp(-d * 0.02);
    vec4 L = texture(light, w.xy * (1.0 / 3072.0));
    vec4 a = texture(asphalt, w.xy * 0.27);
    vec4 r = texture(relief, w.xy * 0.27);
    float big = texture(asphalt, w.yx * 0.031).r;          // patches, wear
    float px = max(d * d * 0.00060 / max(-to.z, 0.4) * 0.25, d * 0.0011) + 0.004;

    float x = abs(uv.x);
    float s2 = mix(0.5, a.r, 0.35 + 0.65 * near);
    vec3 alb = vec3(0.104, 0.103, 0.112) * (s2 * s2 * 4.0) * (0.55 + big * big * 1.9);
    // where the wheels run the tar is darker and polished
    float lane = abs(x - 3.0);
    float rut = exp(-(lane - 0.80) * (lane - 0.80) * 7.0);
    alb *= 1.0 - 0.22 * rut;
    float rough = clamp(a.a * 0.62 + 0.20 - 0.14 * rut, 0.12, 1.0);
    // paint: worn where the tar shows through
    float wear = smoothstep(0.20, 0.42, a.r + 0.25 * big + 0.10);
    float solid = step(0.5, fract(uv.y * (1.0 / 512.0)));
    float dash = step(fract(uv.y * (1.0 / 9.0)), 0.36);
    float mid = band(uv.x, 0.0, 0.06, px) * dash;
    float paint = mid * wear * (0.10 + 0.90 * min(1.0, 0.07 / px));
    alb = mix(alb, vec3(0.52, 0.51, 0.47), paint);
    // kerbs, red and white, as on a race track; far away their stripes run into one
    float stripe = mix(0.5, step(0.5, fract(uv.y * 0.3125)), clamp(0.055 / px, 0.0, 1.0));
    float kerb = band(x, 5.76, 0.27, px);
    alb = mix(alb, mix(vec3(0.50, 0.016, 0.014), vec3(0.62, 0.61, 0.58), stripe) * (0.65 + 0.7 * s2), kerb);
    // the shoulder: gravel and dust creeping over the edge
    float dust = smoothstep(6.0, 6.4, x + 0.5 * (big - 0.5) + 0.35 * (r.b - 0.5));
    alb = mix(alb, vec3(0.230, 0.200, 0.158) * (0.25 + a.r * a.r * 3.4), dust);
    rough = mix(rough, 1.0, dust);

    float snow = F.fogs.w * (1.0 - 0.75 * rut * step(x, 5.9)) * smoothstep(0.25, 0.6, big + 0.35);
    alb = mix(alb, vec3(0.62, 0.66, 0.72), snow);

    // water: a film everywhere, standing in the hollows
    float wet = F.sunc.w * (1.0 - snow);
    float pool = wet * smoothstep(0.62, 0.40, big + 0.55 * (r.b - 0.5) + 0.10 - 0.18 * rut) * (1.0 - 0.7 * dust);
    alb *= 1.0 - 0.55 * wet;
    rough = mix(rough, 0.20, wet * 0.75);

    vec2 e = (r.rg * 2.0 - 1.0) * near * (1.0 - pool);
    vec3 n = normalize(vec3(e * 0.55, 1.0));
    float sunv = min(L.r * L.r * 2.79, 1.0) * (1.0 - F.skyc.w);        // 2.79 = 1 / sin(sun's height)
    float nl = max(dot(n, F.sun.xyz), 0.0);
    vec3 col = alb * (F.sunc.rgb * sunv * nl + F.skyc.rgb * L.g);
    col += alb * vec3(1.0, 0.93, 0.78) * lamp * 2.0;

    // the low sun glancing off the tar (GGX)
    vec3 h = normalize(F.sun.xyz - v);
    float nv = max(dot(n, -v), 0.02), nh = max(dot(n, h), 0.0), vh = max(dot(-v, h), 0.0);
    float a2 = rough * rough; a2 *= a2;
    float q = nh * nh * (a2 - 1.0) + 1.0;
    float f5 = 1.0 - vh; f5 = f5 * f5 * f5 * f5 * f5;
    float spec = a2 / (q * q) * (0.04 + 0.96 * f5) / (4.0 * mix(nl, 1.0, rough * 0.5) * mix(nv, 1.0, rough * 0.5) + 0.05);
    col += F.sunc.rgb * sunv * nl * min(spec, 24.0) * (1.0 - 0.8 * dust);
    // and the sky in it: hardly on dry tar, like a mirror in a puddle
    float fr = 1.0 - max(-v.z, 0.0); fr = fr * fr; fr = fr * fr * fr;
    vec3 rd = reflect(v, normalize(vec3(e * (0.30 - 0.26 * pool), 1.0)));
    rd.z = abs(rd.z) + 0.02;
    vec3 sky = bright(texture(env, octa(normalize(rd)))) * F.fog.w;
    sky = mix(sky, F.fog.rgb * (0.80 + 0.12 * min(sky.g, 2.0)), F.skyc.w) * (0.35 + 0.65 * L.g);
    float refl = mix(0.05 * (1.0 - rough) + 0.10 * fr, 0.30 + 0.70 * fr, wet * 0.35 + 0.60 * pool);
    col = mix(col, sky, clamp(refl * (0.02 / 0.05 + fr) * (1.0 - dust * 0.9), 0.0, 0.85));
    o = finish(col * hz.a + hz.rgb);
}
