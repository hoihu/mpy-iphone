#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(push_constant) uniform P { vec4 org; vec4 scale; } p;
layout(location = 0) in vec4 q;            // x, y, z in 16 bits
layout(location = 1) in vec4 n;
layout(location = 0) out vec3 w;
layout(location = 1) out vec3 nn;
layout(location = 2) out vec4 hz;
layout(location = 4) out vec3 rock;
layout(location = 3) out vec3 k;             // distance, headlights, light through the grass
void main() {
    w = p.org.xyz + q.xyz * p.scale.xyz;
    nn = n.xyz;
    rock = vec3(0.0);
    vec3 to = w - F.eye.xyz;
    float d = length(to), t = max(dot(to / d, F.sun.xyz), 0.0);
    hz = air(to);
    k = vec3(d, beam(w), t * t * t * 1.3);
    gl_Position = F.vp * vec4(w, 1.0);
}
