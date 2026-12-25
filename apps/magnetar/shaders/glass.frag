#version 450
#extension GL_GOOGLE_include_directive : require
#define FRAG
#include "common.glsl"
// A window: the sky behind it, the hall mirrored in it, cracks, and the
// shutter that falls when it breaks.
layout(push_constant) uniform Pc { vec4 k, n; } P;     // cracks, shutter 0..1, glass there 0..1, brightness; the pane's normal
layout(set = 0, binding = 1) uniform sampler2D t_sky;
layout(set = 0, binding = 2) uniform sampler2D t_spr;
layout(set = 0, binding = 4) uniform sampler2D t_env;
layout(location = 0) in vec4 i_uv;       // zw: place on the pane, 0..1
layout(location = 1) in vec3 i_w;
layout(location = 0) out vec4 o;
void main() {
    vec3 d = normalize(i_w - F.eye.xyz);
    vec2 q = octa(d) * 0.992 + 0.004;
    vec3 s = texture(t_sky, q).rgb;
    s = s * s * 4.0 * P.k.w;
    float cr = texture(t_spr, vec2(0.25 + 0.25 * clamp(i_uv.z, 0.02, 0.98), 0.75 + 0.25 * clamp(i_uv.w, 0.02, 0.98))).a * P.k.x;
    float c = abs(dot(d, P.n.xyz)), f = 1.0 - c;
    f = (0.05 + 0.95 * f * f * f * f * f) * P.k.z;
    vec4 e = mirror(t_env, onbox(i_w, reflect(d, P.n.xyz), F.box.xyz, F.half_.xyz, F.at.xyz), 0.1);
    vec3 x = s * (1.0 - f) + e.rgb * f + vec3(0.35, 0.45, 0.6) * cr * (0.15 + F.look.z * 0.5);
    // slats of steel
    float y = i_uv.w, sl = fract(i_uv.w * 9.0), shut = step(1.0 - P.k.y, 1.0 - y);
    vec3 steel = vec3(0.028, 0.031, 0.037) * (0.35 + 0.9 * smoothstep(0.0, 0.25, sl) * (1.0 - smoothstep(0.85, 1.0, sl)));
    x = mix(x, steel, shut);
    o = vec4(film(x), 1.0);
}
