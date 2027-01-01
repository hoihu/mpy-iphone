// The game: you, the cat, the guardians, the gold, the map.
#pragma once
#include "scene.h"

#define SW 1334.f            // the screen held sideways
#define SH 750.f

typedef struct { int id; float x, y; } Finger;
typedef struct {
    Finger f[8]; int n;      // fingers now on the glass, sideways coordinates
    // a computer's keys, for playing without a phone
    float kx, ky, mx, my; int jump, duck, map, esc, enter, act, cat, pet;
} Input;

enum { ST_TITLE, ST_LOAD, ST_PLAY, ST_FALL, ST_WON, ST_PAUSE };

// A golden scarab: it runs from you, tires, and is yours if you are quick.
typedef struct { v3 p, goal; float yaw, scare, rest, speed; int dir, got; } Bug;
// How the cat holds itself: 0..1 each (lids: 1 is shut), but turn, nod, tilt and pitch (radians), gait (steps) and t (seconds)
typedef struct { float sit, gait, move, turn, nod, tilt, tail, wag, leap, low, paw, pitch, lids, bend, lean, t; } CatPose;
enum { CAT_WAIT, CAT_JUMP, CAT_FOLLOW, CAT_LEAD, CAT_SHOW, CAT_PET };
enum { GO_GATE, GO_SECRET, GO_CHEST, GO_GOLD, GO_EXIT };     // where one could go next
typedef struct { int state, with, go; v3 p, from, to; int wait, task; float yaw, speed, t, still, meow, stuck, gone, lost, purr, lids, yawv; CatPose pose; } Cat;
typedef struct { v3 a, b; float t; } Fly;                    // a coin on its way into a bowl
enum { A_NONE, A_GIVE, A_OPEN, A_CHEST };             // what a tap does, here and now
typedef struct { v3 p, d; float life; int trap, stuck; } Arrow;

typedef struct {
    Level *l;
    World *w;
    int state;
    float st;                               // seconds in this state
    // you
    v3 p, v; float yaw, pitch, eye;         // p: the feet
    float vy; int ground, duck; float ducked, duckt, slide, step, hurtt, coyote, jumpq;
    int gold, found, bugs, jars, streak; float streakt;         // gold: in the purse; found: all there was so far
    v3 safe; float shake, land, hurt, flash, dip;
    float lookidle, time, bobph;
    // everything else
    Bug bug[16]; int nbug;
    Cat cat;
    Fly fly[24];
    int act, gate, giving; float actt, givet, callt;       // gate: the one you stand before, -1; callt: the cat wants to show something
    int16_t away[CELLS]; int awayof, awayn;               // steps from you to every cell, as far as the ways are open
    Arrow ar[24]; int nar;
    struct { v3 p; float yaw; int foot; } print[700]; int nprint, printn;
    struct { v3 p, v; float life, max, size; int kind; float rgb[3]; } part[260];
    struct { v3 p, v, n; float a, w, life; } shard[48];
    struct { float x, y; } pin[24]; int npin;
    int map; float mapt;
    char msg[48]; float msgt; int msgk;     // a word on the screen: 0 plain, 1 duck, 2 jump
    int hints[T_KINDS];
    float mute;
    // control
    struct { int id, role; float x0, y0, x, y, t, mvx, mvy; struct { float x, y, t; } h[12]; int nh; } touch[8];
    float stickx, sticky, sx0, sy0, walkt; int stick; float gestt;       // stick: a thumb is down on the left
} Game;

extern Game G;

// the swinging blade: where it hangs, how long it is, how far it swings (radians)
#define BL_TOP (HC - 0.08f)
#define BL_LEN 3.44f
#define BL_AMP 0.40f

void game_new(int number, uint32_t seed);    // G.l and G.w are ready
void game_step(float dt, const Input *in);
void game_draw(void);                       // actors and hud
void game_say(const char *s, int kind, float secs);
void hurt(int n, v3 from);                  // it costs a few coins; they lie about and can be had again
v3 boulder_pos(const Trap *t);
void fxat(const char *n, v3 p, float range, float loud, float pitch);
void puff(v3 p, v3 v, float size, float life, int kind, float r, float g, float b);
void burst(v3 p, int n, float sp, float size, float life, int kind, float r, float g, float b);
void collide(v3 *p, float r, float feet, int props);        // out of the walls and the things that stand about
extern Rng g_rng;

// things.c: what there is to find, and who stands in the way
#define SLAB .32f                           // how thick the secret door is
void things_new(void);
void things_step(float dt);
void things_act(void);                      // the tap
void things_collide(v3 *p, float r, float feet);
void things_draw(void);
void things_load(void);
void spill(v3 from, int n);
int shut(int cell);                         // does a guardian or the slab stand there?
v3 slab_pos(void);                          // the middle of the secret door's face, at the floor
v3 gate_pos(const Gate *g);                 // ... and of a guardian, wherever he has got to
int gate_next(void);                        // the next one still shut, -1
int go_next(v3 *to);                        // where one could go next: GO_*
void steps(int from, int16_t *d);           // how far every cell is from there, -1: no way
int way(int from, int to);                  // the next cell on the way, -1: there is none

// cat.c
void cat_new(void);
void cat_step(float dt);
void cat_call(void);                        // her button
void cat_pet(void);                         // the heart's: wherever she is, she comes
// catbody.c
#define CATS 1.42f                          // how large she is against life
void cat_load(void);
void cat_draw(const CatPose *p, v3 at, float yaw, float scale);
float cat_rate(float move, float speed, float scale);       // steps a second

// actors.c
void actors_load(void);
void actors_draw(void);
void vtx_put(Vtx *o, const Vtx *v, const m4 *m);
void draw_flat(int set, v3 lightat, float glow, int ib, uint32_t first, int n, int voff);    // this frame's vertices, already in the world
void light_flat(v3 p, Push *q);             // ... and the light there
void ground(v3 p, float yaw, float w, float l, int field, const float rgb[3], float bright, float al, float solid);

// ui.c
void ui_load(void);
void ui_map_make(const Level *l);           // paints the plan of a new pyramid
void ui_text(float x, float y, const char *s, int big, float size, const float col[4], int align);     // align 0 left, 1 middle
float ui_width(const char *s, int big, float size);
void ui_sign(int k, float cx, float cy, float h, const float col[4]);           // SG_*: the signs on the buttons
enum { SG_HAND, SG_CAT, SG_COIN, SG_PAW, SG_HEART, SG_N };
#define CATBX (SW - 104)                    // the cat's button, and above it the hand's
#define CATBY (SH - 100)
#define PETBX (SW - 262)                    // beside it: pet her
#define HANDBY (SH - 262)
void ui_icon(const char *name, float cx, float cy, float h, const float col[4], float rot);
void ui_rect(float x, float y, float w, float h, const float col[4]);
void ui_pic(int set, float x, float y, float w, float h, float u0, float v0, float u1, float v1, const float col[4]);
void ui_hud(void);
void ui_volume(int percent);                 // shown for a moment; -1: no more
int ui_map_hit(float x, float y, float *u, float *v);        // on the open map? then where, in cells

// the outside: plat_*.c
void plat_fx(const char *name, float loud, float pitch);
void plat_loop(int slot, const char *name, float loud, float pitch);
void plat_buzz(int ms, float strength);
