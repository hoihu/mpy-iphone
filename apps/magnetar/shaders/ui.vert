#version 450
layout(push_constant) uniform Pc { vec4 k; } P;      // width, height of the turned screen; turns
layout(location = 0) in vec2 p;
layout(location = 1) in vec2 uv;
layout(location = 2) in vec4 c;
layout(location = 0) out vec2 o_uv;
layout(location = 1) out vec4 o_c;
void main() {
    vec2 q = p / P.k.xy * 2.0 - 1.0;
    o_uv = uv; o_c = c;
    gl_Position = vec4(P.k.z == 1.0 ? vec2(-q.y, q.x) : P.k.z == 3.0 ? vec2(q.y, -q.x) : q, 0.0, 1.0);
}
