#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
// The cat's skin, and the layers of her coat above it: each point goes out
// along its hair, which leans over more the further out it gets.
layout(push_constant) uniform Pc {
    vec4 m0, m1, m2;     // (the points are in the world already) m0.x: how high this layer is, 0..1; m0.y: her size; m1: where she is, how high the waves go; m2: which way she looks, where the waves are
    vec4 lr, lg, lb;     // the light round it: xyz the slope, w the mean, per colour
    vec4 k, tint;
} P;
layout(location = 0) in vec3 p;
layout(location = 1) in vec4 n;
layout(location = 2) in vec4 t;        // which way the hair lies
layout(location = 3) in vec2 uv;
layout(location = 4) in vec2 lm;       // how long it is; bare skin
layout(location = 5) in vec4 c;        // rgb: where the hairs' ends swing, in hair lengths; a: hollows
layout(location = 0) out vec4 o_uv;    // z: hollows, w: bare skin, or nearly
layout(location = 1) out vec3 o_w;
layout(location = 2) out vec3 o_n;
layout(location = 3) out vec3 o_t;
void main() {
    float h = P.m0.x, l = lm.x * P.m0.y;
    vec3 s = (c.rgb * 255.0 - 128.0) / 127.0;
    float r = P.m1.w * sin(P.m2.w + 26.0 * dot(p - P.m1.xyz, P.m2.xyz) + 9.0 * (p.y - P.m1.y));
    s += n.xyz * (0.40 * r - 0.75 * min(dot(s, n.xyz), 0.0)) + t.xyz * (0.45 * r);      // (never into the skin)
    vec3 w = p + n.xyz * (l * h * (1.0 - 0.30 * h)) + t.xyz * (l * h * h * 0.95) + s * (l * h * h * 1.15);
    o_n = n.xyz;
    o_t = normalize(t.xyz + n.xyz * (1.1 - 0.9 * h) + s * (0.7 * h) + vec3(1e-4, 0.0, 0.0));
    o_w = w;
    o_uv = vec4(uv, c.a, max(lm.y, 1.0 - lm.x / 0.0068));    // (between short hairs it is not dark)
    gl_Position = F.vp * vec4(w, 1.0);
}
