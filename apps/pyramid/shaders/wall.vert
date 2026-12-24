#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 p;
layout(location = 1) in vec4 n;
layout(location = 2) in vec4 t;
layout(location = 3) in vec2 uv;
layout(location = 4) in vec2 lm;
layout(location = 5) in vec4 c;
layout(location = 0) out vec4 o_uv;
layout(location = 1) out vec4 o_view;      // to the eye, in the surface's own frame; w: flicker
layout(location = 2) out vec3 o_hand;
layout(location = 3) out vec3 o_gem;
layout(location = 4) out vec4 o_c;
void main() {
    vec3 N = normalize(n.xyz), T = normalize(t.xyz), B = cross(N, T);
    vec3 v = F.eye.xyz - p, h = F.hand.xyz - p, g = F.gem.xyz - p;
    o_uv = vec4(uv, lm);
    float f = sin(p.x * 0.83 + p.z * 1.37) * 0.5 + 0.5;
    o_view = vec4(dot(v, T), dot(v, B), dot(v, N), mix(F.flick.x, F.flick.y, f));
    o_hand = vec3(dot(h, T), dot(h, B), dot(h, N));
    o_gem = vec3(dot(g, T), dot(g, B), dot(g, N));
    o_c = c;
    gl_Position = F.vp * vec4(p, 1.0);
}
