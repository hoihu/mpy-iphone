#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 q;
layout(location = 1) in vec4 n;
layout(location = 2) in vec2 t;            // metres along the road, and up the slope
layout(location = 0) out vec3 w;
layout(location = 1) out vec3 nn;
layout(location = 2) out vec4 hz;
layout(location = 4) out vec3 rock;          // where rock is in its picture; 1: use this
layout(location = 3) out vec3 k;             // distance, headlights, light through the grass
void main() {
    w = q;
    nn = n.xyz;
    rock = vec3(t * 0.115, 1.0);
    vec3 to = w - F.eye.xyz;
    float d = length(to), t = max(dot(to / d, F.sun.xyz), 0.0);
    hz = air(to);
    k = vec3(d, beam(w), t * t * t * 1.3);
    gl_Position = F.vp * vec4(w, 1.0);
}
