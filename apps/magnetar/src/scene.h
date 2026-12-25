// What the eye sees: the halls, the machines, fire, smoke and light.
#pragma once
#include "level.h"
#include "render.h"

typedef struct { v3 p; float yaw, pitch, roll, fovy, t; } Cam;
int scene_load(void);
void scene_begin(const Cam *c, float pulse);                 // the frame's constants, the halls in sight
void scene_glass(float pulse);                               // windows, lamps
int mesh_id(const char *name);
typedef struct { float gloss, metal, glow, heat, tint[3]; } Look;
extern const Look PLAIN;
void draw_mesh(int mesh, const m4 *m, v3 lightat, const Look *l);
void draw_core(const m4 *m, float bright);
// a light that lasts for this frame; the brightest two are drawn, if they matter
void scene_light(v3 p, float r, float g, float b, float reach);
enum { S_DOT, S_GLOW, S_SMOKE, S_SMOKE2, S_SPARK, S_FLARE, S_RING, S_SCORCH, S_HIT, S_SHADOW, S_ARC, S_FLASH, S_JET, S_CRACK, S_HEX, S_TRAIL };
// facing the eye. bright: as the film sees it (1: white); solid: 0 only light, 1 covers what is behind
void sprite(v3 p, float w, float h, int field, const float rgb[3], float bright, float alpha, float solid, float rot);
void sprite_flat(v3 p, v3 n, float size, int field, const float rgb[3], float bright, float alpha, float solid, float rot);      // on a surface
void sprite_line(v3 a, v3 b, float w, int field, const float rgb[3], float bright, float alpha, float solid);                    // from a to b, turned to the eye
void sprite_boom(v3 p, float size, int which, float frame, float bright, float alpha, int flip);
void sprites_flush(void);                                    // far ones first
int project(v3 p, float *x, float *y);                       // on the screen, 0..1; 0: behind
int zone_seen(int z);
extern Cam g_cam;
extern v3 g_right, g_up, g_fwd;
extern float g_exposure;
extern int set_ui, g_skip;                                   // g_skip: leave out, for measuring: 1 sprites, 2 halls, 4 lights (8: always all), 16 things
