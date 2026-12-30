#version 450
// the last step: smooth edges, blur of speed, glow, the lens and the film.
// Every pixel of the screen passes here: few samples, each doing two jobs.
layout(set = 1, binding = 0) uniform sampler2D scene;
layout(set = 1, binding = 1) uniform sampler2D glow;
layout(push_constant) uniform P { vec4 a, b, c, d, e, f; } p;
// a: texel, speed blur, time; b: sun on the screen, strength, flash; c: fade rgb, how much;
// d: middle of the blur, the part of `scene` that is drawn; e: the film's dye, how colourful; f: added to the shadows
layout(location = 0) in vec2 uv;
layout(location = 0) out vec4 o;
void main() {
    vec2 t = p.a.xy * 0.6, u = uv * p.d.zw;
    // things fly past: the picture smears outwards, not where the road and the car are
    vec2 q = uv - p.d.xy;
    float far = clamp(dot(q, q) * 3.4 - 0.22, 0.0, 1.0) * p.a.z * smoothstep(0.30, 0.52, uv.y);
    vec2 r = q * p.d.zw * far * 0.011;
    vec3 m = texture(scene, u).rgb;
    vec3 a = texture(scene, u + vec2(-t.x, t.y * 0.5) - r * 1.3).rgb;
    vec3 b = texture(scene, u + vec2(t.x * 0.5, t.y) - r * 2.6).rgb;
    vec3 c = texture(scene, u + vec2(t.x * 0.5, -t.y * 1.5) - r * 3.9).rgb;
    vec3 mean = (a + b + c) * 0.3333;
    float edge = clamp((max(max(a.g, b.g), c.g) - min(min(a.g, b.g), c.g)) * 5.0 - 0.35, 0.0, 0.8);
    edge = max(edge, clamp(far * 4.0, 0.0, 1.0));
    vec3 col = mix(m + (m - mean) * 0.35, mean, edge);

    vec3 g = texture(glow, uv).rgb;
    col += g * (1.0 - col * 0.7) * 1.2;
    // the sun in the lens
    vec2 s = (uv - p.b.xy) * vec2(0.5622, 1.0);
    vec2 e = (uv + p.b.xy * 0.75 - 0.875) * vec2(0.5622, 1.0);
    col += (vec3(0.13, 0.108, 0.08) / (1.0 + dot(s, s) * 90.0) + vec3(0.035, 0.022, 0.014) * smoothstep(0.0081, 0.0068, dot(e, e))) * p.b.z;
    vec2 z = (uv - 0.5) * vec2(0.80, 1.0);
    col *= 1.0 - dot(z, z) * 0.40;
    col = mix(vec3(dot(col, vec3(0.30, 0.55, 0.15))), col, p.e.w) * p.e.rgb;
    col += p.f.rgb * (1.0 - col);
    float gr = fract(dot(fract(uv * vec2(431.7, 617.3) + p.a.w), vec2(37.1, 17.7)));
    col += (gr - 0.5) * 0.018;
    o = vec4(mix(col, p.c.rgb, p.c.a) + p.b.w, 1.0);
}
