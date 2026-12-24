#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
// A sunbeam: how long the line of sight runs through the slanted column of
// lit dust, worked out exactly.
layout(set = 0, binding = 1) uniform sampler2D t_col;
layout(location = 0) in vec3 i_w;
layout(location = 1) in vec4 i_k;
layout(location = 2) in vec2 i_h;
layout(location = 0) out vec4 o;
const vec2 SL = vec2(0.40, -0.32) / 0.86;          // the sun's slant (SUN in bake.c)
void main() {
    vec3 a = F.eye.xyz, d = i_w - F.eye.xyz;
    float l = length(d);
    d /= l;
    // unslant: the column stands upright
    vec2 a2 = a.xz - i_k.xy - SL * a.y, d2 = d.xz - SL * d.y;
    vec3 o3 = vec3(a2.x, a.y - i_k.z * 0.5, a2.y), d3 = vec3(d2.x, d.y, d2.y);
    d3 += vec3(lessThan(abs(d3), vec3(1e-5))) * 1e-4;
    vec3 inv = 1.0 / d3, h = vec3(i_h.x, i_k.z * 0.5, i_h.x);
    vec3 m = -o3 * inv, k = abs(inv) * h;
    vec3 t0 = m - k, t1 = m + k;
    float n0 = max(max(max(t0.x, t0.y), t0.z), 0.0), n1 = min(min(min(t1.x, t1.y), t1.z), l);
    float q = max(n1 - n0, 0.0);
    vec3 mid = a + d * (n0 + n1) * 0.5;
    float t = F.eye.w * 0.02;
    float s = texture(t_col, vec2(mid.x + mid.z, mid.y * 0.7) * 0.31 + vec2(t, -t * 0.6)).b
            + texture(t_col, vec2(mid.x - mid.z, mid.y * 0.5) * 0.57 + vec2(-t * 1.4, t * 0.4)).b;
    float fw = 0.55 + 0.45 * pow(max(dot(d, normalize(vec3(0.40, 0.86, -0.32))), 0.0), 2.0);
    float b = (1.0 - exp(-q * 0.30)) * (0.25 + 0.80 * s) * fw * i_k.w * (0.6 + 0.4 * mid.y / i_k.z);
    o = vec4(vec3(1.0, 0.90, 0.70) * b, 0.0);
}
