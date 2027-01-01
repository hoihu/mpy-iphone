// What the eye sees: the pyramid, the things in it, fire, sun and dust.
#pragma once
#include "render.h"

typedef struct {
    v3 p; float yaw, pitch, roll;          // the eye
    float fovy;                            // up and down, radians
    float t;                               // seconds
    float hand;                            // power of the torch you carry
    float bob, bobside, sway, crouch;      // for the torch in the hand
    v3 vel;
} Cam;

int scene_load(void);                      // materials, meshes; 0 if all is there
void scene_level(World *w);                // a new pyramid (the old one goes)
int scene_warm(void);                             // load the next picture; 0: none is left
void scene_begin(const Cam *c);            // the frame's constants, the walls
void scene_static(void);                   // columns, statues, vases ...
void scene_lights(void);                   // last: sunbeams, flames, dust
int mesh_id(const char *name);
int mesh_new(const char *name, const Vtx *v, int nv, const uint32_t *ix, int ni, int set);     // made here, not in the pack
void mesh_set(int mesh, int set);
int scene_project(v3 p, float *x, float *y);
// a mesh lit by the air where it stands; tex -1: its own
void draw_mesh(int mesh, const m4 *m, v3 lightat, const float tint[4], float gloss, float metal, float glow, int pipe);
void sprite(v3 p, float w, float h, int field, const float rgb[3], float bright, float alpha, float solid, float rot);
void sprite_quad(const v3 c[4], const float uv[4], int set, const float rgb[3], float bright, float alpha, float solid);
void sprites_flush(void);
int cell_seen(int cell);
extern World *g_world;
extern Cam g_cam;
extern v3 g_right, g_up, g_fwd;
extern float g_flick, g_exposure;
extern int set_sprites, set_fire, set_ui;
extern int g_gem_near;                     // index of the nearest diamond not yet found, -1
extern const float GEMCOL[5][3];
