#version 450
// The last pass: turned for the phone held sideways, edges smoothed, glow,
// waves of pressure that bend the picture, a rim, blood, slowed time.
layout(push_constant) uniform Pc {
    vec4 k;       // xy: a texel of the picture; z: quarter turns (0, 1, 3); w: time
    vec4 fx;      // hurt, flash, fade to black, glow
    vec4 part;    // xy: the part of the picture in use; zw: half a texel
    vec4 w0, w1;  // waves: middle, radius, strength
    vec4 more;    // slowed time, picture torn, magnet, -
} P;
layout(set = 0, binding = 1) uniform sampler2D t;
layout(set = 0, binding = 2) uniform sampler2D t_glow;
layout(location = 0) in vec2 i_uv;
layout(location = 0) out vec4 o;
float lum(vec3 c) { return dot(c, vec3(0.3, 0.59, 0.11)); }
vec2 wave(vec2 uv, vec4 w) {
    vec2 d = (uv - w.xy) * vec2(1.7787, 1.0);
    float l = length(d) + 1e-4, x = (l - w.z) / (0.035 + w.z * 0.16);
    return d / l * (exp(-x * x) * x * w.w);
}
void main() {
    vec2 uv = P.k.z == 1.0 ? vec2(i_uv.y, 1.0 - i_uv.x) : P.k.z == 3.0 ? vec2(1.0 - i_uv.y, i_uv.x) : i_uv;
#ifdef WAVES
    vec2 u = uv + wave(uv, P.w0) + wave(uv, P.w1);
    float row = floor(u.y * 40.0 + P.k.w * 7.0);
    u.x += (fract(sin(row * 91.7 + floor(P.k.w * 24.0)) * 437.5) - 0.5) * P.more.y * 0.05;
    u = clamp(u, vec2(0.001), vec2(0.999));
#else
    vec2 u = uv;
#endif
    vec2 r = u - 0.5;
    float v = dot(r, r);
    // two reads, half a texel apart: edges softened, and the colours parted a little at the rim.
    // (Each read over the whole screen costs the A8 a millisecond.)
    vec2 at = min(u * P.part.xy, P.part.xy - P.part.zw * 2.0), d = P.k.xy * vec2(0.36, 0.30) + r * P.part.xy * (v * (0.004 + P.more.x * 0.012 + P.fx.x * 0.02));
    vec3 a = texture(t, at + d).rgb, b = texture(t, at - d).rgb;
    vec3 x = vec3(a.r * 0.75 + b.r * 0.25, (a.g + b.g) * 0.5, a.b * 0.25 + b.b * 0.75);
    vec3 y = x * x + texture(t_glow, u).rgb;
#ifdef WAVES
    y *= 1.0 - v * (0.62 + P.more.x * 0.7);
    y = mix(y, vec3(lum(y)) * vec3(0.72, 0.95, 1.25), P.more.x * 0.55);
    y = mix(y, y * vec3(1.0, 0.25, 0.18) + vec3(0.18, 0.0, 0.0), clamp(P.fx.x * (0.06 + v * 1.9), 0.0, 0.85));
    y += vec3(0.80, 0.92, 1.0) * P.fx.y * (0.6 + 0.4 * (1.0 - v * 2.0));
    y *= 1.0 - P.fx.z;
#else
    y *= 1.0 - v * 0.62;                                          // nothing is up: the lean kind
#endif
    float n = fract(sin(dot(i_uv, vec2(91.7, 37.3)) + P.k.w) * 4373.5);
    o = vec4(sqrt(max(y, 0.0)) + (n - 0.5) * 0.016, 1.0);
}
