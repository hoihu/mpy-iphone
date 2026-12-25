#version 450
#extension GL_GOOGLE_include_directive : require
#define FRAG
#include "common.glsl"
// The station: baked light in four parts, mixed as the lamps burn; mirrors
// from the hall's own picture; and the lights that move.
layout(push_constant) uniform Pc {
    vec4 a, b, s, r;     // colours of lamps A, lamps B, star, emergency lamps; w: gloss, -, star in the mirrors, mirrors
    vec4 mid, hf, at;    // the hall's box, where its picture was taken
} P;
layout(set = 0, binding = 1) uniform sampler2D t_col;      // colour, roughness
layout(set = 0, binding = 2) uniform sampler2D t_nor;      // slope xy, hollows, metal
layout(set = 0, binding = 3) uniform sampler2D t_lm;
layout(set = 0, binding = 4) uniform sampler2D t_env;
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec3 i_w;
layout(location = 2) in vec3 i_n;
layout(location = 3) in vec3 i_t;
layout(location = 4) in vec4 i_c;
layout(location = 5) in vec4 i_l;
layout(location = 6) in vec3 i_b;
layout(location = 0) out vec4 o;
void main() {
    vec4 c = texture(t_col, i_uv.xy), m = texture(t_nor, i_uv.xy), l = texture(t_lm, i_uv.zw);
    // (walls and floors are flat: their axes need no straightening here; every step counts, the A8 does this for each pixel)
    vec2 xy = m.xy * 2.0 - 1.0;
    vec3 dn = i_t * xy.x + i_b * xy.y - i_n * (0.55 * dot(xy, xy)), n = i_n + dn;
    vec3 alb = c.rgb * c.rgb * i_c.rgb;
    float metal = m.a, ao = m.b, rough = clamp(c.a * P.a.w, 0.08, 1.0);
    l *= l;
    // the maps know how much light falls here; from where: mostly from the middle of the roof
    float turn = clamp(1.0 + dot(dn, i_l.xyz) * 1.15, 0.25, 1.9);
    vec3 e = (P.a.rgb * l.r + P.b.rgb * l.g + P.s.rgb * l.b + P.r.rgb * l.a) * turn;
    vec3 v = normalize(F.eye.xyz - i_w);
    float nv = max(dot(n, v), 0.0);
    vec4 q = mirror(t_env, onbox(i_w, reflect(-v, n), P.mid.xyz, P.hf.xyz, P.at.xyz), rough);
    // in a dark corner the mirror is dark too
    vec3 env = (q.rgb * P.r.w + P.s.rgb * (q.a * P.s.w)) * clamp(0.35 + 4.5 * dot(e, vec3(0.3, 0.55, 0.15)), 0.42, 1.2);
    vec3 f0 = mix(vec3(0.04), alb, metal);
    float f5 = 1.0 - nv; f5 = f5 * f5 * f5 * f5 * f5;
    vec3 fr = f0 + max(0.9 - rough, 0.0) * f5;
    vec3 ds = vec3(0.0), sp = vec3(0.0);
    lights(i_w, n, v, rough, ds, sp);
    vec3 x = alb * (1.0 - metal * 0.82) * (e * ao + ds) + (env * ao + sp) * fr;
    o = vec4(film(mix(F.fog.rgb, x, i_l.w)), 1.0);
}
