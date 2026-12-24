#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 q;            // rings round the eye
layout(location = 0) out vec3 w;
void main() {
    w = vec3(F.eye.xy + q.xy, 0.0);
    gl_Position = F.vp * vec4(w, 1.0);
}
