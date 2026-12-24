#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
#include "stone.glsl"
void main() {
    vec4 c = texture(t_col, i_uv.xy), m = texture(t_nor, i_uv.xy), d = texture(t_det, i_uv.xy * 3.0);
    vec3 alb = c.rgb * c.rgb * (0.68 + 0.64 * d.b) * mix(vec3(1.0), i_c.rgb, m.a);
    vec2 xy = m.xy * 2.0 - 1.0 + (d.xy * 2.0 - 1.0) * 0.26;
    vec3 n = normalize(vec3(xy, sqrt(max(1.0 - dot(xy, xy), 0.15))));
    o = vec4(film(lit(alb, n, clamp(c.a + (d.b - 0.5) * 0.2, 0.3, 1.0), m.b * (0.85 + 0.3 * d.b)) * i_c.a), 1.0);
}
