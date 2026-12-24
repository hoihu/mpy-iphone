#version 450
layout(set = 0, binding = 1) uniform sampler2D t;
layout(location = 0) in vec2 i_uv;
layout(location = 1) in vec4 i_c;
layout(location = 0) out vec4 o;
void main() { vec4 c = texture(t, i_uv) * i_c; o = vec4(c.rgb * c.a, c.a); }
