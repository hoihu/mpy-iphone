// MAGNETAR: you, the machines, and everything made of iron between you.
#pragma once
#include "scene.h"

#define SW 1334.f            // the screen held sideways
#define SH 750.f

typedef struct { int id; float x, y; } Finger;
typedef struct {
    Finger f[8]; int n;      // fingers now on the glass, sideways coordinates
    // a computer's keys, for playing without a phone
    float kx, ky, mx, my; int fire, mag, dash, esc, enter;
} Input;

// --- things of iron: wreckage, shells, mines. All of them the magnet can take.
enum { O_SHARD, O_JUNK, O_SLUG, O_MINE, O_PLATE, O_SHIELD, O_CELL, O_BPLATE, O_KINDS };
enum { OS_FREE, OS_SHOT, OS_PULL, OS_HELD, OS_THROWN, OS_FIXED };      // SHOT: on its way to you; FIXED: stands where it was put
typedef struct {
    int used, kind, st, mesh, from; v3 p, v, w; m4 r; float rad, heat, life, t, dmg, rest, smoke, slot, hp;
} Obj;
#define NOBJ 110
extern Obj ob[NOBJ];

// --- machines
enum { F_WASP, F_STRIDER, F_WARDEN, F_BOSS, F_KINDS };
typedef struct {
    int used, kind, zone; v3 p, v, goal, last; float yaw, pitch, hp, max, t, cool, stun, flash, born, dying, seed, windup, bank, lost;
    int burst, aware, shield, plates; float rip, ripside;
    v3 foot[4], ff[4]; float ft[4]; int fup[4];      // a strider's feet: where they stand, where from, how far
    float plate[6], spin, beam, beamt; v3 beamp; int phase;
    float gyaw, gpitch;
} Foe;
#define NFOE 14
extern Foe foe[NFOE];

enum { ST_TITLE, ST_PLAY, ST_DEAD, ST_WON, ST_PAUSE };

typedef struct {
    int state; float st;                    // seconds in this state
    float time, real;                       // the game's seconds, and the clock's
    int zone, room, wave, loop, best;       // the hall that counts, how many waves are over, times round
    float wavet; int cleared, left;         // machines still to come or alive
    int queue[24]; int nqueue; float queuet;
    // you
    v3 p, v; float yaw, pitch, eye, bob, recoil, kick, shake, hull, hurt, hurtt, flash, dash, dashcool, hurtyaw, hurtshow, sway, swayp, roll;
    v3 dashv;
    float shotcool, spread, muzzle; int shots;
    // the magnet
    int mag; float magt, energy, open, magflash; int held, ripfoe; float ringa, perfect; int caught;
    // the star
    float surge, surget, warned, pulse;     // surge: seconds left of one; surget: seconds to the next
    float slow, slowt, dark, noise;         // slow: how slow time is 0..1; dark: you are hidden 0..1; noise: you can be heard
    int score, base, combo; float combot, multshow;
    int target, ttype; float tdist, lockt; v3 aim;                 // under the cross: 1 machine, 2 mine, 3 cell, 4 lamp, 5 window
    char msg[96]; float msgt; int msgk; char big[48]; float bigt; char pop[40]; float popt;
    int hints; float coreheat, end; int kills, returned, maxcombo;
    // fingers
    struct { int id, role; float x0, y0, x, y, t, mx, my; } touch[8];
    float stickx, sticky, sx0, sy0; int stick;
    Rng r;
} Game;
extern Game G;

// game.c
void game_load(void);
void game_new(int loop, int score);
void game_room(int room);                   // start again in this hall
void game_step(float dt, const Input *in);  // dt: the clock's
void game_draw(void);
void game_say(const char *s, int kind, float secs);      // 0 radio, 1 warning
void game_big(const char *s);
void hurt(float n, v3 from);
void score(int n, const char *why, v3 at);
v3 muzzle(void);

// foes.c
void foes_load(void);
void foes_clear(void);
Foe *foe_new(int kind, v3 p);
void foes_step(float dt);
void foes_draw(void);
void foe_hit(Foe *f, float dmg, v3 at, v3 dir, int how);      // how: 0 a shot, 1 something thrown, 2 a blast
float foe_ray(Foe *f, v3 o, v3 d, float max, float grow, int *part);      // part: 1 armour, 2 a weak spot
v3 foe_mid(const Foe *f);
float foe_size(const Foe *f);
int foe_rippable(const Foe *f, v3 from, v3 *at);              // armour that can be torn off from here
void foe_rip(Foe *f, v3 from);

// fx.c
void fx_load(void);
void fx_clear(void);
void fx_step(float dt, float real);
void fx_draw(void);
void fx_waves(float w[2][4]);
void fx_sparks(v3 p, v3 n, int k, float speed, const float rgb[3]);
void fx_smoke(v3 p, float size, float alpha, float life);
void fx_glint(v3 p, float size, const float rgb[3], float life);
void fx_decal(v3 p, v3 n, float size, int field, float alpha);
void fx_light(v3 p, float r, float g, float b, float reach, float life);
void fx_arc(v3 a, v3 b, float w, const float rgb[3], float life);
void fx_tracer(v3 a, v3 b, const float rgb[3]);
void fx_boom(v3 p, float size, int mine);                     // fire, smoke, wreckage, pressure; and harm
void fx_glass(const Window *w);
Obj *obj_new(int kind, v3 p, v3 v);
void obj_boom(Obj *o);
extern const float C_FIRE[3], C_BLUE[3], C_WHITE[3], C_RED[3], C_WARM[3], C_GREEN[3];

// ui.c
void ui_load(void);
void ui_text(float x, float y, const char *s, int big, float size, const float col[4], int align);     // align 0 left, 1 middle, 2 right
float ui_width(const char *s, int big, float size);
void ui_icon(const char *name, float cx, float cy, float h, const float col[4], float rot);
void ui_rect(float x, float y, float w, float h, const float col[4]);
void ui_slant(float x, float y, float w, float h, float s, const float col[4]);
void ui_arc(float cx, float cy, float r, float w, float a0, float a1, const float col[4]);
void ui_hud(void);
void ui_volume(int percent);

// the outside: plat_*.c
void plat_fx(const char *name, float loud, float pitch);
void plat_loop(int slot, const char *name, float loud, float pitch);
void plat_buzz(int ms, float strength);
void fx_at(const char *name, v3 p, float loud, float pitch);  // quieter from afar

static inline float gr(float a, float b) { return rndr(&G.r, a, b); }
static inline v3 gdir(void) { v3 v; do v = V(gr(-1, 1), gr(-1, 1), gr(-1, 1)); while (dot(v, v) > 1 || dot(v, v) < .01f); return norm(v); }
static inline m4 m4spin(v3 ax, float a) {                     // round an axis
    float c = cosf(a), s = sinf(a), k = 1 - c;
    return m4basis(V(ax.x * ax.x * k + c, ax.y * ax.x * k + ax.z * s, ax.z * ax.x * k - ax.y * s), V(ax.x * ax.y * k - ax.z * s, ax.y * ax.y * k + c, ax.z * ax.y * k + ax.x * s),
                   V(ax.x * ax.z * k + ax.y * s, ax.y * ax.z * k - ax.x * s, ax.z * ax.z * k + c), V(0, 0, 0));
}
static inline m4 m4look(v3 p, v3 f, v3 up) {                  // z along f
    f = norm(f); v3 x = cross(up, f); if (len(x) < .01f) x = cross(V(1, 0, 0), f); x = norm(x);
    return m4basis(x, cross(f, x), f, p);
}
static inline m4 m4at(m4 m, v3 p) { m.m[12] = p.x; m.m[13] = p.y; m.m[14] = p.z; return m; }
