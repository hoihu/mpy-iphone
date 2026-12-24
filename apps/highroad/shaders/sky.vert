#version 450
#extension GL_GOOGLE_include_directive : require
#include "common.glsl"
layout(location = 0) in vec3 q;            // a dome round the eye
layout(location = 1) in vec2 t;
layout(location = 0) out vec2 uv;
layout(location = 1) out vec3 dir;
layout(location = 2) out vec4 hz;          // the horizon drowns in the same haze as the land
layout(location = 3) out vec3 grey;        // rain clouds
void main() {
    uv = t;
    dir = q;
    float s = max(dot(q, F.sun.xyz), 0.0);
    float k = exp(-max(q.z, 0.0) * 26.0) * 0.92;
    hz = vec4(mix(F.fog.rgb, F.fogs.rgb, s * s * s * s * 0.85) * k, 1.0 - k);
    grey = F.fog.rgb * (0.75 + 0.35 * q.z);
    vec4 p = F.vp * vec4(F.eye.xyz + q * 100.0, 1.0);
    gl_Position = vec4(p.xy, 0.0, p.w);    // at infinity (the depth runs backwards)
}
