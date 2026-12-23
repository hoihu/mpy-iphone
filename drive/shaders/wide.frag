#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(set = 1, binding = 0) uniform sampler2D colour;
layout(set = 1, binding = 1) uniform sampler2D detail;
layout(location = 0) in vec3 w;
layout(location = 1) in vec4 nn;
layout(location = 2) in vec2 uv;
layout(location = 3) in vec4 hz;
layout(location = 0) out vec4 o;
void main() {
    vec4 g = texture(colour, uv);
    vec4 a = texture(detail, w.xy * 0.0021), b = texture(detail, vec2(w.x + w.y, w.z * 1.6) * 0.006);
    float k = (0.35 + a.r * a.r * 2.6) * (0.5 + b.g * b.g * 2.0);
    vec3 alb = g.rgb * g.rgb * k;
    alb = mix(alb, vec3(0.72, 0.76, 0.82), F.fogs.w * smoothstep(0.7, 0.9, nn.z));
    vec3 col = alb * (F.sunc.rgb * nn.w * (0.7 + 0.6 * b.g) * (1.0 - F.skyc.w) + F.skyc.rgb * (0.55 + 0.45 * nn.z));
    o = finish(col * hz.a + hz.rgb);
}
