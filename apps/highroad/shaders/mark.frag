#version 450
layout(location = 0) in vec2 uv;
layout(location = 1) in vec4 k;
layout(location = 0) out vec4 o;
void main() {                              // rubber left on the road
    float e = 1.0 - uv.x * uv.x;
    o = vec4(k.rgb, k.a * e * (0.75 + 0.25 * sin(uv.x * 14.0)));
}
