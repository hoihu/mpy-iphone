// A small Vulkan renderer, cut to what the A8's driver can do: no window, one
// picture pass, glow, and a last pass into a picture the CPU can read.
#pragma once
#include "util.h"

typedef struct { float p[3]; int8_t n[4], t[4]; float uv[2], lm[2]; uint8_t c[4]; } Vtx;     // 40 bytes

typedef struct {
    m4 vp;
    float eye[4], look[4], fog[4], box[4], half[4], at[4], lp[3][4], lc[3][4];
} Frame;

typedef struct { float m[12], lr[4], lg[4], lb[4], k[4], tint[4]; } Push;     // 128 bytes
typedef struct { float hurt, flash, fade, glow, time, wave[2][4], more[4]; } Post;
typedef struct { float p[2], uv[2]; uint8_t c[4]; } UiVtx;

enum { P_WORLD, P_WORLD1, P_WORLD2, P_PROP, P_PROP1, P_PROP2, P_GLOW, P_GLASS, P_CORE, P_SPRITE, P_DOWN, P_BLUR, P_POST, P_POSTW, P_UI, P_N };

int r_init(int out_w, int out_h, int turns, float scale);  // the output, how it is turned, and the picture's size against it
void r_turn(int turns);                                     // the other way round (1 or 3)
const char *r_device(void);
int r_tex(const char *name);                                // from the pack; -1 if it is not there
int r_tex_new(int w, int h, int levels, const void *rgba, int repeat);
void r_tex_free(int t);
int r_set(int a, int b, int c, int d);                      // textures 1..4 of a shader (-1: none)
void r_set_free(int s);
int r_vbuf(const void *data, size_t size);                  // vertices or indices that stay
void r_vbuf_free(int b);

// one frame: begin, draw, ui, end. Pointers from r_dyn* live for this frame.
void r_begin(const Frame *f);
void r_pipe(int p);
void r_bind(int set);
void r_push(const Push *p);
void r_pushn(const void *p, int bytes);
void r_draw(int vbuf, int ibuf, uint32_t first, uint32_t count, int voff);     // ibuf -1: this frame's indices
Vtx *r_dynv(int n, int *first);                             // draw with vbuf -1
uint32_t *r_dyni(int n, uint32_t *first);
UiVtx *r_ui(int quads, int set);                            // 4 corners each, in the order drawn
void r_end(const Post *p);
const uint8_t *r_pixels(int *stride);                       // the newest finished picture (BGRA), or NULL
void r_finish(void);                                        // wait for the GPU
void r_target(float ms);                                    // draw fewer pixels when a frame takes longer (0: always all)
float r_scale(void);
extern int r_tris, r_calls;                                 // the A8's tiler has room for some 70 000 triangles a frame
#define TRI_FULL 56000                                      // from here on things that can be spared are left out
#define TRI_HARD 63000                                      // and from here on everything but the torch in the hand

// the pack
int pak_open(const char *path);
const void *pak_find(const char *name, int *a, int *b, int *c, size_t *size);
