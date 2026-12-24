#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D shadows;
layout(set = 1, binding = 1) uniform sampler2D light;
layout(location = 0) in vec4 uv;
layout(location = 1) in vec4 k;
layout(location = 2) in vec3 w;
layout(location = 0) out vec4 o;           // multiplies what is there
void main() {
    vec4 s = mix(texture(shadows, uv.xy), texture(shadows, uv.zw), k.x);
    vec4 L = texture(light, w.xy * (1.0 / 3072.0));
    float sun = min(L.r * L.r, 0.6) * (1.0 - F.skyc.w) * F.sunc.g, sky = F.skyc.g * L.g;
    float left = (sun * (1.0 - s.r * k.y) + sky * (1.0 - 0.92 * sqrt(s.g) * k.y)) / (sun + sky + 0.0001);
    o = vec4(vec3(sqrt(clamp(left, 0.0, 1.0))), 1.0);
}
