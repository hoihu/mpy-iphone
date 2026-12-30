// Three numbers at a time.
#pragma once
#include <math.h>

typedef struct { float x, y, z; } V3;
static inline V3 v3(float x, float y, float z) { return (V3){x, y, z}; }
static inline V3 add(V3 a, V3 b) { return v3(a.x + b.x, a.y + b.y, a.z + b.z); }
static inline V3 sub(V3 a, V3 b) { return v3(a.x - b.x, a.y - b.y, a.z - b.z); }
static inline V3 mul(V3 a, float k) { return v3(a.x * k, a.y * k, a.z * k); }
static inline float dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline V3 cross(V3 a, V3 b) { return v3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x); }
static inline V3 norm(V3 a) { return mul(a, 1 / sqrtf(dot(a, a) + 1e-20f)); }

typedef struct { V3 x, y, z; } Turn;                 // where the axes of a thing point
static inline V3 turn(const Turn *m, V3 v) { return add(add(mul(m->x, v.x), mul(m->y, v.y)), mul(m->z, v.z)); }
static inline V3 unturn(const Turn *m, V3 v) { return v3(dot(m->x, v), dot(m->y, v), dot(m->z, v)); }
static inline Turn turns(const Turn *a, const Turn *b) { return (Turn){turn(a, b->x), turn(a, b->y), turn(a, b->z)}; }
static inline Turn about_x(float a) { float c = cosf(a), s = sinf(a); return (Turn){{1, 0, 0}, {0, c, s}, {0, -s, c}}; }
static inline Turn about_y(float a) { float c = cosf(a), s = sinf(a); return (Turn){{c, 0, -s}, {0, 1, 0}, {s, 0, c}}; }
static inline Turn about_z(float a) { float c = cosf(a), s = sinf(a); return (Turn){{c, s, 0}, {-s, c, 0}, {0, 0, 1}}; }
