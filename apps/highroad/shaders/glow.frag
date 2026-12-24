#version 450
// what glows, spread out: a disc of taps over the picture, and shafts of
// light away from the sun. An eighth of the screen's size.
layout(set = 1, binding = 0) uniform sampler2D scene;
layout(push_constant) uniform P { vec4 a, b, c, d; } p;   // a: texel; b: the sun on the screen, its strength; d.zw: the part drawn
layout(location = 0) in vec2 uv;
layout(location = 0) out vec4 o;
vec3 tap(vec2 q) {
    vec4 t = texture(scene, clamp(q, vec2(0.002), vec2(0.998)) * p.d.zw);
    return t.rgb * t.a;
}
void main() {
    vec2 t = p.a.xy;
    vec3 s = tap(uv) * 0.16;
    s += (tap(uv + t * vec2(5.0, 2.0)) + tap(uv + t * vec2(-2.0, 5.0)) + tap(uv + t * vec2(-5.0, -2.0)) + tap(uv + t * vec2(2.0, -5.0))) * 0.11;
    s += (tap(uv + t * vec2(15.0, 7.0)) + tap(uv + t * vec2(7.0, 16.0)) + tap(uv + t * vec2(-7.0, 15.0)) + tap(uv + t * vec2(-16.0, 7.0))
        + tap(uv + t * vec2(-15.0, -7.0)) + tap(uv + t * vec2(-7.0, -16.0)) + tap(uv + t * vec2(7.0, -15.0)) + tap(uv + t * vec2(16.0, -7.0))) * 0.05;
    vec2 k = (p.b.xy - uv) * 0.11;
    vec2 q = uv + k * fract(sin(dot(uv, vec2(731.0, 397.0))) * 4375.5);
    vec3 r = tap(q + k) + tap(q + k * 2.0) + tap(q + k * 3.0) + tap(q + k * 4.0) + tap(q + k * 5.0) + tap(q + k * 6.0);
    o = vec4(s + r * p.b.z * 0.045, 1.0);
}
