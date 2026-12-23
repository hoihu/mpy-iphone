#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D foliage;
layout(location = 0) in vec4 uv;
layout(location = 1) in vec2 k;
layout(location = 2) in vec3 m;
layout(location = 3) in vec3 a;
layout(location = 0) out vec4 o;
void main() {
    vec4 c = mix(texture(foliage, uv.xy), texture(foliage, uv.zw), k.x);
    if (c.a < k.y) discard;
    vec3 col = c.rgb * c.rgb * m;
    col = mix(col, vec3(0.75) * F.skyc.rgb, F.fogs.w * 0.45 * smoothstep(0.25, 0.8, c.g + 0.25));
    o = finish(col + a);
}
