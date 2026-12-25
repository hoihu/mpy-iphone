// Shared by all: the frame's constants, light and film. The A8's compiler
// takes four textures a shader, none in the vertex stage, and no flat varyings.
layout(set = 0, binding = 0, std140) uniform Frame {
    mat4 vp;
    vec4 eye;        // xyz, time
    vec4 look;       // exposure, haze per metre, the star's pulse, -
    vec4 fog;        // the haze's colour
    vec4 box;        // the hall one is in, for its mirror pictures: middle
    vec4 half_;      // ... half its size
    vec4 at;         // ... where its picture was taken
    vec4 lp[3];      // lights that move: xyz, 1 / reach squared
    vec4 lc[3];      // ... their colour
} F;

#ifndef NL
#define NL 2
#endif
vec3 film(vec3 x) {                    // a filmic shoulder on the brightest colour, the others follow, then gamma
    x *= F.look.x;
    float m = max(max(x.r, x.g), max(x.b, 1e-4));
    float k = (2.51 * m + 0.03) / (m * (2.43 * m + 0.59) + 0.14), y = min(m * k, 1.0);
    x *= k * (0.65 + y * (1.05 - 0.70 * y));                    // ... and a little contrast
    x = mix(x, vec3(y), clamp(m * 0.09 - 0.07, 0.0, 0.5));       // very bright: towards white
    return sqrt(clamp(x, 0.0, 1.0));
}
vec3 haze(vec3 c, float d) { return mix(F.fog.rgb, c, exp(-d * F.look.y)); }

// all directions in one square (up in the middle)
vec2 octa(vec3 d) {
    vec2 p = d.xz / (abs(d.x) + abs(d.y) + abs(d.z));
    vec2 q = (1.0 - abs(p.yx)) * vec2(p.x >= 0.0 ? 1.0 : -1.0, p.y >= 0.0 ? 1.0 : -1.0);
    return (d.y >= 0.0 ? p : q) * 0.5 + 0.5;
}
// where a mirrored ray ends on the walls of the hall, seen from where the picture was taken
vec3 onbox(vec3 w, vec3 r, vec3 mid, vec3 hf, vec3 at) {
    vec3 s = vec3(r.x >= 0.0 ? 1.0 : -1.0, r.y >= 0.0 ? 1.0 : -1.0, r.z >= 0.0 ? 1.0 : -1.0);
    vec3 k = (s * hf - (w - mid)) / (r + s * 1e-4);
    return w + r * max(min(min(k.x, k.y), k.z), 0.05) - at;
}
// Five pictures beside each other, each blurred more than the last; alpha: the
// star's part, for its pulse. The A8 takes no level of its own choosing, so the
// level is picked by hand, and between two of them by chance, pixel by pixel.
#ifdef FRAG
vec4 mirror(sampler2D t, vec3 d, float rough) {
    vec2 q = octa(d) * 0.96 + 0.02;
    float k = floor(clamp(rough * 8.8 - 0.8, 0.0, 4.0) + fract(dot(floor(gl_FragCoord.xy), vec2(0.7548777, 0.5698403)))) - 1.0, r = floor(k * 0.5);
    vec4 e = texture(t, k < 0.0 ? vec2(q.x * 0.5, q.y) : vec2(0.5 + 0.25 * (k - 2.0 * r) + q.x * 0.25, 0.5 * r + q.y * 0.5));
    return e * e * 14.0;
}
#endif
float ggx(float nh, float a) { float a2 = a * a, k = nh * nh * (a2 - 1.0) + 1.0; return a2 / (3.1416 * k * k); }

// the lights that move: muzzle, fire, magnet. d: what a dull surface gets, s: what shines
void lights(vec3 w, vec3 n, vec3 v, float rough, inout vec3 d, inout vec3 s) {
    float a = rough * rough + 0.004;
    for (int i = 0; i < NL; i++) {
        vec3 l = F.lp[i].xyz - w;
        float l2 = dot(l, l), f = max(1.0 - l2 * F.lp[i].w, 0.0);
        l *= inversesqrt(l2 + 1e-4);
        float nl = max(dot(n, l), 0.0), g = f * f / (l2 + 0.35) * nl;
        d += F.lc[i].rgb * g;
        s += F.lc[i].rgb * (g * min(ggx(max(dot(n, normalize(l + v)), 0.0), a), 24.0) * 0.8);
    }
}
