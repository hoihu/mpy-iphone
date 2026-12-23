#version 450
// The last pass: turned for the phone held sideways, edges smoothed, glow,
// a darker rim, blood when hurt, light when a diamond is found.
layout(push_constant) uniform Pc {
    vec4 k;       // xy: a texel of the picture; z: quarter turns (0, 1, 3); w: time
    vec4 fx;      // hurt, flash, fade to black, glow
    vec4 part;    // xy: the part of the picture in use; zw: half a texel
} P;
layout(set = 0, binding = 1) uniform sampler2D t;
layout(set = 0, binding = 2) uniform sampler2D t_glow;
layout(location = 0) in vec2 i_uv;
layout(location = 0) out vec4 o;
float lum(vec3 c) { return dot(c, vec3(0.3, 0.59, 0.11)); }
void main() {
    vec2 uv = P.k.z == 1.0 ? vec2(i_uv.y, 1.0 - i_uv.x) : P.k.z == 3.0 ? vec2(1.0 - i_uv.y, i_uv.x) : i_uv;
    // edges softened with two reads across them; every read costs the A8 a millisecond
    vec2 at = min(uv * P.part.xy, P.part.xy - P.part.zw * 2.0), d = P.k.xy * vec2(0.55, 0.45);
    vec3 m = texture(t, at).rgb, a = texture(t, at + d).rgb, b = texture(t, at - d).rgb;
    vec3 x = mix(m, (a + b) * 0.5, smoothstep(0.05, 0.25, abs(lum(a) - lum(b))) * 0.75);
    vec3 y = x * x + texture(t_glow, uv).rgb * P.fx.w;
    // rim
    vec2 r = uv - 0.5;
    float v = dot(r, r);
    y *= 1.0 - v * 0.62;
    y = mix(y, y * vec3(1.0, 0.25, 0.18) + vec3(0.16, 0.0, 0.0), clamp(P.fx.x * (0.25 + v * 2.2), 0.0, 1.0));
    y += vec3(0.75, 0.92, 1.0) * P.fx.y * (0.5 + 0.5 * (1.0 - v * 2.0));
    y *= 1.0 - P.fx.z;
    // a little grain, so that dark slopes do not step
    float n = fract(sin(dot(i_uv, vec2(91.7, 37.3)) + P.k.w) * 4373.5);
    o = vec4(sqrt(max(y, 0.0)) + (n - 0.5) * 0.012, 1.0);
}
