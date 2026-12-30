#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D sky;
layout(location = 0) in vec2 uv;
layout(location = 1) in vec3 dir;
layout(location = 2) in vec4 hz;
layout(location = 3) in vec3 grey;
layout(location = 0) out vec4 o;
void main() {
    vec3 c = bright(texture(sky, uv)) * F.fog.w;
    float g = c.g;
    c = c * 0.62 / (1.0 + 0.10 * max(c.r, c.g));     // film for the sky: clouds near the sun keep their shape
    c = mix(c, grey * (0.70 + 0.45 * min(g, 1.5)), F.skyc.w * 0.95);
    c = mix(c, vec3(0.045, 0.200, 0.470) * F.fog.w, 0.34 * (1.0 - F.skyc.w));      // bluer than it was
    vec3 e = dir * inversesqrt(dot(dir, dir)) - F.sun.xyz;
    float a = dot(e, e);                               // the angle to the sun, squared
    c += F.sunc.rgb * (30.0 * clamp(1.6 - a * 6500.0, 0.0, 1.0) + 1.6 / (1.0 + a * 1500.0 + a * a * 800000.0)) * (1.0 - F.skyc.w);
    o = vec4(film(c * hz.a + hz.rgb), 0.02 + 0.98 * step(a, 0.0005));
}
