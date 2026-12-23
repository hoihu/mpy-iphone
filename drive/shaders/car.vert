#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(push_constant) uniform P {
    vec4 r0, r1, r2;                       // the part's place in the world (rows)
    vec4 base;                             // colour, metal
    vec4 surf;                             // rough, coat, glow, sun it stands in
    vec4 more;                             // sky it sees, flakes, dirt, -
} p;
layout(location = 0) in vec3 q;
layout(location = 1) in vec4 n;
layout(location = 2) in vec4 c;
layout(location = 0) out vec3 w;
layout(location = 1) out vec3 nn;
layout(location = 2) out vec4 l;           // occlusion, place on the car
layout(location = 3) out vec4 hz;
void main() {
    vec4 a = vec4(q, 1.0);
    w = vec3(dot(p.r0, a), dot(p.r1, a), dot(p.r2, a));
    nn = vec3(dot(p.r0.xyz, n.xyz), dot(p.r1.xyz, n.xyz), dot(p.r2.xyz, n.xyz));
    l = vec4(c.x, q);
    hz = air(w - F.eye.xyz);
    gl_Position = F.vp * vec4(w, 1.0);
}
