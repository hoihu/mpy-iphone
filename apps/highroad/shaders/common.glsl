// Shared by all shaders: the frame's constants, light, haze and film curve.
// The A8's compiler takes four textures a shader, and no vertex textures.
layout(set = 0, binding = 0, std140) uniform Frame {
    mat4 vp;
    vec4 eye;        // xyz, time
    vec4 sun;        // direction, haze per metre
    vec4 sunc;       // sunlight / pi, exposed; w: wetness of the road
    vec4 skyc;       // skylight / pi, exposed; w: overcast 0..1
    vec4 fog;        // haze away from the sun (exposed); w: exposure
    vec4 fogs;       // haze towards the sun; w: snow on the ground
    vec4 car;        // the player's car: xyz, sun it stands in
    vec4 lamp;       // its forward direction xy, headlights 0..1, brake light 0..1
} F;

#define PI 3.14159265

// what the camera makes of light: a filmic shoulder, then the screen's gamma
vec3 film(vec3 x) {
    x = max(x, vec3(0.0));
    x = (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14);
    return sqrt(clamp(x, 0.0, 1.0));      // close to gamma 2.2, and cheap
}

// Haze between the eye and a point: thicker low down, bright towards the sun.
// It changes slowly, so the vertices work it out: a pixel's light is
// c * air.a + air.rgb.
vec4 air(vec3 to) {
    float d = length(to);
    float s = max(dot(to / d, F.sun.xyz), 0.0);
    s *= s; s *= s;
    vec3 f = mix(F.fog.rgb, F.fogs.rgb, s * 0.85);
    float low = exp(-max(F.eye.z + to.z * 0.5, 0.0) * 0.0028);
    float k = 1.0 - exp(-d * F.sun.w * low);
    return vec4(f * k, 1.0 - k);
}

// a: how much this pixel should glow (bloom), from the light before the film
vec4 finish(vec3 c) {
    float m = max(c.r, max(c.g, c.b));
    return vec4(film(c), clamp((m - 1.4) * 0.20, 0.0, 1.0));
}

// octahedral picture of all directions (up in the middle)
vec2 octa(vec3 d) {
    vec2 p = d.xy / (abs(d.x) + abs(d.y) + abs(d.z));
    vec2 q = (1.0 - abs(p.yx)) * vec2(p.x >= 0.0 ? 1.0 : -1.0, p.y >= 0.0 ? 1.0 : -1.0);
    return (d.z >= 0.0 ? p : q) * 0.5 + 0.5;
}

vec3 bright(vec4 t) {                      // textures of light hold its square root
    return t.rgb * t.rgb * 6.0;
}

// the player's headlights on a point of the ground or a thing (for vertices too)
float beam(vec3 p) {
    vec2 to = p.xy - F.car.xy;
    float f = dot(to, F.lamp.xy), l = dot(to, vec2(-F.lamp.y, F.lamp.x));
    if (f < 1.0) return 0.0;
    float w = l / (0.8 + f * 0.36);
    return F.lamp.z * exp(-w * w * 2.2) * min(f * 0.25, 1.0) * 26.0 / (26.0 + f * f * 0.12);
}
