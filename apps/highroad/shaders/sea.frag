#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D waves;     // slopes, b: height
layout(set = 1, binding = 1) uniform sampler2D env;
layout(set = 1, binding = 2) uniform sampler2D macro;     // a: depth of the water, off the shore
layout(location = 0) in vec3 w;
layout(location = 0) out vec4 o;
void main() {
    vec3 to = w - F.eye.xyz;
    float d = length(to), t = F.eye.w;
    vec3 v = to / d;
    vec4 a = texture(waves, w.xy * 0.021 + vec2(0.012, 0.007) * t);
    vec4 b = texture(waves, w.yx * 0.0057 + vec2(-0.004, 0.006) * t);
    vec4 c = texture(waves, w.xy * 0.093 + vec2(0.03, -0.024) * t);
    float far = 1.0 / (1.0 + d * 0.0016);
    vec2 e = ((a.rg - 0.5) * 0.34 + (b.gr - 0.5) * 0.26 + (c.rg - 0.5) * 0.24 * far) * (0.55 + 0.45 * far);
    vec3 n = normalize(vec3(-e, 1.0));
    float nv = max(dot(n, -v), 0.0);
    float f = 1.0 - nv; f = f * f * f * f * f; f = 0.02 + 0.98 * f / (1.0 + d * 0.0004);
    vec3 r = reflect(v, n);
    r.z = abs(r.z) + 0.03;
    vec3 sky = bright(texture(env, octa(normalize(r)))) * F.fog.w;
    sky = mix(sky, F.fog.rgb * 0.8, F.skyc.w * 0.9);
    vec2 m = w.xy * (1.0 / 3072.0);
    float in_map = step(abs(m.x - 0.5), 0.499) * step(abs(m.y - 0.5), 0.499);
    float deep = mix(1.0, texture(macro, m).a, in_map);
    vec3 up = F.sunc.rgb * 0.36 * (1.0 - F.skyc.w) + F.skyc.rgb;
    vec3 body = mix(vec3(0.060, 0.150, 0.130), vec3(0.006, 0.030, 0.042), smoothstep(0.0, 0.75, deep)) * up;
    body += vec3(0.02, 0.10, 0.085) * max(b.b - 0.5, 0.0) * up;
    vec3 col = mix(body, sky, clamp(f, 0.0, 1.0));
    float g = max(dot(normalize(r), F.sun.xyz), 0.0);
    float glint = pow(g, 260.0) * 9.0 + pow(g, 28.0) * 0.14;
    col += F.sunc.rgb * glint * (1.0 - F.skyc.w);
    // surf: lines of foam that run up the shore
    float run = sin(deep * 34.0 + t * 0.9 + b.b * 7.0) * 0.5 + 0.5;
    float foam = (1.0 - smoothstep(0.02, 0.26, deep)) * smoothstep(0.45, 0.95, run * 0.75 + a.b * 0.5);
    foam = max(foam, 1.0 - smoothstep(0.0, 0.05, deep + (a.b - 0.5) * 0.05)) * in_map;
    col = mix(col, vec3(0.75) * up, foam * 0.8);
    vec4 hz = air(to);
    o = finish(col * hz.a + hz.rgb);
}
