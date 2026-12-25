#version 450
// round and soft, in one go
layout(push_constant) uniform Pc { vec4 k; } P;     // xy: a texel
layout(set = 0, binding = 1) uniform sampler2D t;
layout(location = 0) in vec2 uv;
layout(location = 0) out vec4 o;
void main() {
    vec2 e = P.k.xy;
    vec3 x = texture(t, uv).rgb * 0.16;
    x += (texture(t, uv + e * vec2(1.3, 0.5)).rgb + texture(t, uv + e * vec2(-0.5, 1.3)).rgb
        + texture(t, uv + e * vec2(-1.3, -0.5)).rgb + texture(t, uv + e * vec2(0.5, -1.3)).rgb) * 0.115;
    x += (texture(t, uv + e * vec2(2.2, 2.6)).rgb + texture(t, uv + e * vec2(-2.6, 2.2)).rgb
        + texture(t, uv + e * vec2(-2.2, -2.6)).rgb + texture(t, uv + e * vec2(2.6, -2.2)).rgb) * 0.062;
    x += (texture(t, uv + e * vec2(5.4, 0.6)).rgb + texture(t, uv + e * vec2(-0.6, 5.4)).rgb
        + texture(t, uv + e * vec2(-5.4, -0.6)).rgb + texture(t, uv + e * vec2(0.6, -5.4)).rgb) * 0.033;
    o = vec4(x, 1.0);
}
