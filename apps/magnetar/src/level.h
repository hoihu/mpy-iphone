// The station: where one can walk, what is in the way, the light and its
// lamps, doors and windows. The plan is on a grid of 25 cm.
#pragma once
#include "util.h"

enum { MT_WALL, MT_FLOOR, MT_CEIL, MT_TRIM, MT_DARK, MT_HULL, MT_HAZARD, MT_GLOW, MT_N };
typedef struct { v3 p; float hx, hz; int bank; float hp, on, flick; } Lamp;               // on: 0..1 as it shines now
typedef struct { v3 c[4], n, mid; float hp, crack, breach, shut; } Window;                 // breach: seconds since it broke, 0: whole
typedef struct { v3 p, n; } Red;
typedef struct { v3 p; int ground; } Spawn;
typedef struct { float x, z; int alongx, za, zb; float open; int locked, was; } Door;
typedef struct {
    float x0, z0, x1, z1, h; int room;
    v3 at; int nx, ny, nz; float ys[4];
    float tint[4][3];
    int nrect; float rect[4][4];
    int nlamp; Lamp lamp[12];
    int nwin; Window win[6];
    int nred; Red red[16];
    int nspawn; Spawn spawn[16];
    int ncell; float cell[8][2];
    const float *probe;
    float k[4];                             // the four lights as they are now: lamps A, B, star, red
    int bank[2];                            // lamps of each bank to begin with
    float dead;                             // seconds since the last lamp went out, 0: some burn
    uint8_t *walk; int wx, wz;              // 50 cm cells a machine can walk on
    int16_t *flow;                          // steps to the player
} Zone;

#define NZONE 7
#define NDOOR 6
extern Zone Z[NZONE];
extern Door D[NDOOR];
extern v3 CORE, STARD;                      // the reactor's heart; towards the star
extern float CORER;

int level_load(void);
void level_reset(void);                     // lamps whole, windows whole, doors shut
void level_step(float dt, float pulse, v3 player);          // pulse: the star's, 0..1
int zone_at(float x, float z);              // -1: in a wall
float solid(float x, float z);              // how high something stands there, metres; 99: a wall
int inside(v3 p);                           // is p in something solid?
float ray(v3 o, v3 d, float max, v3 *n);    // how far one sees; the normal of what is hit
int clear_(v3 a, v3 b);                     // nothing between?
void push_out(v3 *p, float r, float step);  // off walls and things higher than step
void probe_raw(v3 p, float out[16]);        // the four lights at p: slope x y z, mean
void light_at(v3 p, float rgb[3][4]);       // ... as they are now, in colour
float lum_at(v3 p, int lampsonly);
void flow_to(int zone, v3 p);               // the ways to p
v3 flow_dir(int zone, v3 p);                // the next step on them
int lamp_hit(int zone, int i);              // 1: it went out
int zone_dark(int zone);                    // all lamps out
