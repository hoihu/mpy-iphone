#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 q;
layout(location = 1) in vec4 t;            // the same place in the two nearest pictures
layout(location = 2) in vec4 c;            // sun, sky, which picture, how solid
layout(location = 0) out vec4 uv;
layout(location = 1) out vec2 k;           // which picture; the alpha that counts as solid
layout(location = 2) out vec3 m;           // what the picture's light is multiplied by
layout(location = 3) out vec3 a;           // and what is added: haze, snow
void main() {
    uv = t;
    vec3 to = q - F.eye.xyz;
    float s = max(dot(normalize(to), F.sun.xyz), 0.0);
    // the pictures were taken in full sun; in the shade only the sky lights them
    vec3 shade = vec3(0.27, 0.33, 0.44) * (1.0 + 0.5 * F.skyc.w);
    vec3 l = mix(shade, vec3(1.0 + s * s * s * 1.6 * c.x), c.x * (1.0 - F.skyc.w)) * (0.40 + 0.60 * c.y);   // leaves glow against the light
    vec4 hz = air(to);
    m = (l + 0.8 * beam(q)) * 1.2 * F.fog.w * hz.a;
    a = hz.rgb;
    k = vec2(c.z, 1.0 - c.w * 0.55);
    gl_Position = F.vp * vec4(q, 1.0);
}
