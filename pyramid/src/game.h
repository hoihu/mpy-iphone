// The game: you, the dangers, the diamonds, the map.
#pragma once
#include "scene.h"

#define SW 1334.f            // the screen held sideways
#define SH 750.f

typedef struct { int id; float x, y; } Finger;
typedef struct {
    Finger f[8]; int n;      // fingers now on the glass, sideways coordinates
    // a computer's keys, for playing without a phone
    float kx, ky, mx, my; int jump, duck, map, esc, enter;
} Input;

enum { ST_TITLE, ST_LOAD, ST_PLAY, ST_FALL, ST_WON, ST_DEAD, ST_PAUSE };

typedef struct { v3 p; float yaw, t, scale; int state, cell; v3 v, goal; float gait, pitch, squash; int alive, dir; float seen, moving; } Spider;
typedef struct { v3 p, d; float life; int trap, stuck; } Arrow;

typedef struct {
    Level *l;
    World *w;
    int state;
    float st;                               // seconds in this state
    // you
    v3 p, v; float yaw, pitch, eye;         // p: the feet
    float vy; int ground, duck; float ducked, duckt, slide, step, hurtt, coyote, jumpq;
    int hearts, score, base_score, gems, coins, streak; float streakt;
    v3 safe; float shake, land, hurt, flash, dip;
    float lookidle, time, bobph;
    // everything else
    Spider sp[48]; int nsp;
    Arrow ar[24]; int nar;
    struct { v3 p; float yaw; int foot; } print[700]; int nprint, printn;
    struct { v3 p, v; float life, max, size; int kind; float rgb[3]; } part[260];
    struct { float x, y; } pin[24]; int npin;
    int map; float mapt, revealt;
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

void game_new(int number, uint32_t seed, int hearts, int score);     // G.l and G.w are ready
void game_step(float dt, const Input *in);
void game_draw(void);                       // actors and hud
void game_say(const char *s, int kind, float secs);
void hurt(int n, v3 from);
v3 boulder_pos(const Trap *t);
float drop_y(float t);                      // how high the spider on its thread hangs

// actors.c
void actors_load(void);
void actors_draw(void);

// ui.c
void ui_load(void);
void ui_map_make(const Level *l);           // paints the plan of a new pyramid
void ui_text(float x, float y, const char *s, int big, float size, const float col[4], int align);     // align 0 left, 1 middle
float ui_width(const char *s, int big, float size);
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
