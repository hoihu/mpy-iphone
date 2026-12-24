// The pyramid as geometry: faces with light maps, and the mesh drawn of them.
#pragma once
#include "maze.h"

typedef struct { float p[3]; int8_t n[4], t[4]; float uv[2], lm[2]; uint8_t c[4]; } Vtx;    // 40 bytes

enum { M_ASHLAR, M_LIME, M_OLD, M_SEA, M_RED, M_WEATHER, M_ROCK, M_GRANITE,        // plain walls, 2.4 x 2.4 m a tile
       M_PLASTER, M_TEXT0, M_TEXT1, M_GODS0, M_GODS1, M_GODS2, M_MURAL0, M_MURAL1, M_MURAL2, M_MURAL3, M_GRAN0, M_GRAN1, M_REL0, M_REL1,   // panels, 2.4 x 3
       M_FLOOR, M_FCHECK, M_FRED, M_FOLD, M_FMUD, M_CEIL, M_STARS, M_STONE, M_COUNT };
#define IS_FLOOR(m) ((m) >= M_FLOOR && (m) <= M_FMUD)
extern const char *mat_names[M_COUNT];

typedef struct {
    v3 o, u, v, n;                          // lower left corner, the two edges (unit), normal
    float w, h;                             // metres
    int cell, mat, dir;                     // dir: the wall's side; -1 floor, -2 ceiling
    uint16_t lx, ly, lw, lh;                // its place in the light map
    uint8_t cw, ch;                         // coarse grid for the bounced light
    int c0;                                 // ... its first point
    uint8_t up;                             // the part above a corridor's height
} Face;

#define LMW 1024
#define PIT0 0.40f                          // a pit's ledges
#define PITD 2.6f

typedef struct {
    Level *l;
    Face *f; int nf;
    int (*fi)[10];                          // cell -> faces: floor, ceiling, 4 walls, 4 above
    int lmh;                                // height of one half of the light map
    uint8_t *lm;                            // LMW x 2*lmh RGBA: torch, sun, gems, bounced sun; then the two directions
    float (*probe)[3][16];                  // light in the air of every cell, at three heights
    Vtx *vtx; int nv, capv;
    uint32_t *idx; int ni, capi;
    struct { int first, count; } (*range)[M_COUNT];        // [cell]
    uint8_t *vis;                           // visible cells: bits [cell * stride]
    int visstride;
} World;

extern const v3 SUN;                        // the way to the sun
extern float g_relief[8][256];              // how far the plain walls stand out: 16 x 16 heights over a tile

void world_faces(World *w, Level *l);
void world_bake(World *w, int threads, volatile float *progress);
void world_mesh(World *w);
void world_visible(World *w, int threads);
void world_free(World *w);
void probe_at(const World *w, v3 p, float out[16]);        // SH L1 of the four lights at a point
