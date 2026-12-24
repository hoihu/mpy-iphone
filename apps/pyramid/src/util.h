// Vectors, matrices, chance: what every file here needs.
#pragma once
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { float x, y, z; } v3;
typedef struct { float m[16]; } m4;       // column major, as Vulkan wants it

static inline v3 V(float x, float y, float z) { v3 r = {x, y, z}; return r; }
static inline v3 add(v3 a, v3 b) { return V(a.x + b.x, a.y + b.y, a.z + b.z); }
static inline v3 sub(v3 a, v3 b) { return V(a.x - b.x, a.y - b.y, a.z - b.z); }
static inline v3 mul(v3 a, float k) { return V(a.x * k, a.y * k, a.z * k); }
static inline v3 mad(v3 a, v3 b, float k) { return V(a.x + b.x * k, a.y + b.y * k, a.z + b.z * k); }
static inline float dot(v3 a, v3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline v3 cross(v3 a, v3 b) { return V(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x); }
static inline float len(v3 a) { return sqrtf(dot(a, a)); }
static inline v3 norm(v3 a) { float l = len(a); return l > 1e-9f ? mul(a, 1.0f / l) : V(0, 1, 0); }
static inline float clampf(float x, float a, float b) { return x < a ? a : x > b ? b : x; }
static inline float lerpf(float a, float b, float t) { return a + (b - a) * t; }
static inline v3 lerp3(v3 a, v3 b, float t) { return mad(a, sub(b, a), t); }
static inline float smooth(float a, float b, float x) { float t = clampf((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
static inline float maxf(float a, float b) { return a > b ? a : b; }
static inline float minf(float a, float b) { return a < b ? a : b; }
static inline int mini(int a, int b) { return a < b ? a : b; }
static inline int maxi(int a, int b) { return a > b ? a : b; }
static inline float wrapa(float a) { while (a > 3.14159265f) a -= 6.2831853f; while (a < -3.14159265f) a += 6.2831853f; return a; }

typedef struct { uint32_t s; } Rng;
static inline uint32_t rnd32(Rng *r) { uint32_t x = r->s ? r->s : 0x9E3779B9u; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return r->s = x; }
static inline float rndf(Rng *r) { return (rnd32(r) >> 8) * (1.0f / 16777216.0f); }
static inline float rndr(Rng *r, float a, float b) { return a + (b - a) * rndf(r); }
static inline int rndi(Rng *r, int n) { return (int)(((uint64_t)rnd32(r) * (uint32_t)n) >> 32); }
static inline uint32_t hash32(uint32_t x) { x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu; x ^= x >> 16; return x; }

static inline m4 m4id(void) { m4 r; memset(&r, 0, sizeof r); r.m[0] = r.m[5] = r.m[10] = r.m[15] = 1; return r; }
static inline m4 m4mul(m4 a, m4 b) {
    m4 r;
    for (int c = 0; c < 4; c++) for (int i = 0; i < 4; i++) {
        float s = 0;
        for (int k = 0; k < 4; k++) s += a.m[k * 4 + i] * b.m[c * 4 + k];
        r.m[c * 4 + i] = s;
    }
    return r;
}
static inline m4 m4basis(v3 x, v3 y, v3 z, v3 t) {
    m4 r = {{x.x, x.y, x.z, 0, y.x, y.y, y.z, 0, z.x, z.y, z.z, 0, t.x, t.y, t.z, 1}};
    return r;
}
static inline m4 m4trans(v3 t) { return m4basis(V(1, 0, 0), V(0, 1, 0), V(0, 0, 1), t); }
static inline m4 m4scale(float s) { return m4basis(V(s, 0, 0), V(0, s, 0), V(0, 0, s), V(0, 0, 0)); }
static inline m4 m4scale3(float x, float y, float z) { return m4basis(V(x, 0, 0), V(0, y, 0), V(0, 0, z), V(0, 0, 0)); }
static inline m4 m4roty(float a) { float c = cosf(a), s = sinf(a); return m4basis(V(c, 0, -s), V(0, 1, 0), V(s, 0, c), V(0, 0, 0)); }
static inline m4 m4rotx(float a) { float c = cosf(a), s = sinf(a); return m4basis(V(1, 0, 0), V(0, c, s), V(0, -s, c), V(0, 0, 0)); }
static inline m4 m4rotz(float a) { float c = cosf(a), s = sinf(a); return m4basis(V(c, s, 0), V(-s, c, 0), V(0, 0, 1), V(0, 0, 0)); }
static inline v3 m4p(const m4 *a, v3 p) {
    const float *m = a->m;
    return V(m[0] * p.x + m[4] * p.y + m[8] * p.z + m[12], m[1] * p.x + m[5] * p.y + m[9] * p.z + m[13],
             m[2] * p.x + m[6] * p.y + m[10] * p.z + m[14]);
}
static inline v3 m4d(const m4 *a, v3 p) {
    const float *m = a->m;
    return V(m[0] * p.x + m[4] * p.y + m[8] * p.z, m[1] * p.x + m[5] * p.y + m[9] * p.z, m[2] * p.x + m[6] * p.y + m[10] * p.z);
}
// the direction a yaw looks: yaw 0 is -z (north on the map), growing to the right (east, +x)
static inline v3 yawdir(float yaw) { return V(sinf(yaw), 0, -cosf(yaw)); }
