#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
// brightness is given as the film sees it, whatever the eye has got used to
layout(set = 0, binding = 1) uniform sampler2D t_col;
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec4 i_c;
layout(location = 0) out vec4 o;
void main() {
    vec4 c = texture(t_col, i_uv.xy);
    vec3 x = c.rgb * c.rgb * i_c.rgb * i_uv.z;
    x = mix(x, vec3(dot(x, vec3(0.45, 0.40, 0.15))), smoothstep(1.0, 6.0, max(x.r, max(x.g, x.b))) * 0.45);     // very bright: towards white
    float a = c.a * i_c.a;
    o = vec4(film(x / F.look.x) * a, a * i_uv.w);
}
