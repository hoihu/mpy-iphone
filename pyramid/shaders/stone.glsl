// Light on stone: the baked light with its directions, the torch in your
// hand, the diamond near by. All in the surface's own frame.
layout(set = 0, binding = 1) uniform sampler2D t_col;      // colour, roughness
layout(set = 0, binding = 2) uniform sampler2D t_nor;      // normal xy, cavity, mask or height
layout(set = 0, binding = 3) uniform sampler2D t_det;      // close up: normal xy, colour, sand
layout(set = 0, binding = 4) uniform sampler2D t_lm;       // above: four lights; below: directions
layout(location = 0) in vec4 i_uv;
layout(location = 1) in vec4 i_view;
layout(location = 2) in vec3 i_hand;
layout(location = 3) in vec3 i_gem;
layout(location = 4) in vec4 i_c;
layout(location = 0) out vec4 o;

vec3 lit(vec3 alb, vec3 n, float rough, float ao) {
    vec4 e = texture(t_lm, i_uv.zw), d = texture(t_lm, i_uv.zw + vec2(0.0, 0.5)) * 2.0 - 1.0;
    e *= e;
    e *= vec4(6.0 * i_view.w, 9.0, 3.0, 2.5);
    vec3 Lt = vec3(d.xy, sqrt(max(1.0 - dot(d.xy, d.xy), 0.06)));
    vec3 Ls = vec3(d.zw, sqrt(max(1.0 - dot(d.zw, d.zw), 0.06)));
    float ft = clamp(dot(n, Lt) / Lt.z, 0.08, 2.0), fs = clamp(dot(n, Ls) / Ls.z, 0.08, 2.0);
    float dist = length(i_view.xyz);
    vec3 v = i_view.xyz / dist;
    float a = rough * rough, nv = max(dot(n, v), 0.0);
    vec3 sum = SUNL * (e.g * fs) + WARM * (e.a * mix(1.0, fs, 0.5) * ao) + F.gemc.rgb * (e.b * ao);
    // the glint of each
    float fr = 0.035 + 0.35 * pow(1.0 - nv, 5.0) * (1.0 - rough);
    vec3 sp = TORCH * (e.r * ggx(max(dot(n, normalize(Lt + v)), 0.0), a)) + SUNL * (e.g * ggx(max(dot(n, normalize(Ls + v)), 0.0), a));
    // the torch in the hand
    float h2 = dot(i_hand, i_hand);
    vec3 h = i_hand * inversesqrt(h2);
    float hl = F.hand.w / (h2 + 0.90) * clamp(dot(n, h) * 0.92 + 0.08, 0.0, 1.0);
    sp += TORCH * (hl * ggx(max(dot(n, normalize(h + v)), 0.0), a));
    // firelight, held where the film still shows a wall's colours: right by a
    // fire they would burn out to white
    float tl = (e.r * ft + hl) * ao, q = tl * F.gemc.w * 0.85, soft = inversesqrt(1.0 + q * q);
    sum += TORCH * (tl * soft);
    sp *= soft;
    // a diamond's own light
    float g2 = dot(i_gem, i_gem);
    sum += F.gemc.rgb * (F.gem.w / (g2 + 0.2) * max(dot(n, i_gem * inversesqrt(g2)), 0.0) * ao);
    return dust(alb * sum + sp * (fr * 0.8 * ao), dist);
}
