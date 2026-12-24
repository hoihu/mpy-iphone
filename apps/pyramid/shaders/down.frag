#version 450
// what is bright enough to glow, an eighth as large
layout(push_constant) uniform Pc { vec4 k; } P;     // xy: a texel of the source; zw: the part of it in use
layout(set = 0, binding = 1) uniform sampler2D t;
layout(location = 0) in vec2 i_uv;
layout(location = 0) out vec4 o;
void main() {
    vec2 uv = i_uv * P.k.zw, d = P.k.xy * 2.0;
    vec3 x = (texture(t, uv + vec2(-d.x, -d.y)).rgb + texture(t, uv + vec2(d.x, -d.y)).rgb
            + texture(t, uv + vec2(-d.x, d.y)).rgb + texture(t, uv + d).rgb) * 0.25;
    float m = max(x.r, max(x.g, x.b));
    o = vec4(x * x * smoothstep(0.90, 1.0, m), 1.0);
}
