#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 q;
layout(location = 1) in vec4 n;
layout(location = 0) out vec3 w;
layout(location = 1) out vec4 nn;          // normal, light of the sun
layout(location = 2) out vec2 uv;
layout(location = 3) out vec4 hz;
void main() {
    w = q;
    nn = vec4(n.xyz, max(dot(n.xyz, F.sun.xyz), 0.0));
    hz = air(w - F.eye.xyz);
    uv = (q.xy - vec2(-6144.0)) / 15360.0;
    gl_Position = F.vp * vec4(w, 1.0);
}
