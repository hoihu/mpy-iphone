#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D puff;       // r light, g density
layout(location = 0) in vec2 uv;
layout(location = 1) in vec4 k;
layout(location = 0) out vec4 o;
void main() {
    vec4 p = texture(puff, uv);
    o = vec4(film(k.rgb * k.rgb * 4.0 * (0.45 + 0.75 * p.r)), k.a * p.g);
}
