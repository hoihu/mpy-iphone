// Shared by all: the frame's constants, light and film. The A8's compiler
// takes four textures a shader, none in the vertex stage, and no flat varyings.
layout(set = 0, binding = 0, std140) uniform Frame {
    mat4 vp;
    vec4 eye;        // xyz, time
    vec4 hand;       // the torch you carry: xyz, power
    vec4 gem;        // the nearest diamond: xyz, power
    vec4 gemc;       // its colour; w: exposure
    vec4 fog;        // dust in the air: colour, per metre
    vec4 flick;      // torches' flicker: two of them; z, w: the eye's right (x, z)
} F;

const vec3 TORCH = vec3(1.00, 0.66, 0.37);
const vec3 SUNL = vec3(0.99, 0.98, 0.97);
const vec3 WARM = vec3(1.00, 0.86, 0.68);

float shoulder(float x) { return x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14); }
vec3 film(vec3 x) {                    // a filmic shoulder, then gamma; bright things keep most of their colour
    x = max(x * F.gemc.w, vec3(0.0));
    float m = max(max(x.r, x.g), max(x.b, 1e-4));
    vec3 a = x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14);
    return sqrt(clamp(mix(a, x * (shoulder(m) / m), 0.55), 0.0, 1.0));
}
vec3 dust(vec3 c, float d) { return mix(F.fog.rgb, c, exp(-d * F.fog.w)); }

// all directions in one square (up in the middle)
vec2 octa(vec3 d) {
    vec2 p = d.xz / (abs(d.x) + abs(d.y) + abs(d.z));
    vec2 q = (1.0 - abs(p.yx)) * vec2(p.x >= 0.0 ? 1.0 : -1.0, p.y >= 0.0 ? 1.0 : -1.0);
    return (d.y >= 0.0 ? p : q) * 0.5 + 0.5;
}
float ggx(float nh, float a) { float a2 = a * a, k = nh * nh * (a2 - 1.0) + 1.0; return a2 / (3.1416 * k * k); }
