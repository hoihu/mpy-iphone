#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
#include "stone.glsl"
void main() {
    vec4 c = texture(t_col, i_uv.xy), m = texture(t_nor, i_uv.xy);
    vec4 d = texture(t_det, i_uv.xy * 3.3), g = texture(t_det, i_uv.yx * 8.1);
    // sand fills what lies low, and drifts against the walls
    float s = clamp((i_c.a * 1.25 - 0.12 - m.a * 0.95 + (d.a - 0.5) * 0.55) * 4.5 + 0.5, 0.0, 1.0);
    vec3 alb = c.rgb * c.rgb * (0.70 + 0.60 * d.b);
    vec3 sand = vec3(0.50, 0.325, 0.165) * (0.55 + 0.55 * d.a + 0.35 * g.b);
    vec2 xs = m.xy * 2.0 - 1.0 + (d.xy * 2.0 - 1.0) * 0.22;
    vec2 xg = (g.xy * 2.0 - 1.0) * 0.55 + (d.yx * 2.0 - 1.0) * 0.28;
    vec2 xy = mix(xs, xg, s);
    vec3 n = normalize(vec3(xy, sqrt(max(1.0 - dot(xy, xy), 0.15))));
    float ao = mix(m.b, 0.88 + 0.24 * (d.a - 0.5), s) ;
    o = vec4(film(lit(mix(alb, sand, s), n, mix(c.a * 0.86, 0.95, s), ao)), 1.0);
}
