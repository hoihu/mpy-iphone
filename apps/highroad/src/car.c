#include "car.h"

#include <math.h>
#include <string.h>

#define G 9.81f
#define STEP (1.0f / 600)

// The car's body. How it drives is made up for fun (drive()); its weight on
// the springs and what it does when it hits something are real.
#define MASS 1420.0f
#define YAW_I 2050.0f
#define PITCH_I 1750.0f
#define ROLL_I 520.0f
#define CG_H 0.44f
#define FRONT 1.56f            // axles from the centre of mass
#define REAR 1.235f
#define TRACK 0.98f
#define RADIUS 0.383f
#define SPRING_F 48000.0f
#define SPRING_R 58000.0f
#define DAMP 4600.0f
#define BAR_F 26000.0f         // anti-roll bars
#define BAR_R 15000.0f
#define DOWN 0.10f             // newton of downforce per (m/s)^2: little, so that it flies over a crest

#define TOP 80.0f              // m/s, and with the turbo
#define TOP_TURBO 98.0f
#define PULL 16.5f             // m/s^2 at full throttle from rest
#define STOP 25.0f             // and of braking
#define BEND 30.0f             // m/s^2 to the side: how tight a bend it takes
#define DRIFT 1.42f            // times that in a drift
// He drives as he always has. She is faster, and it slides more.
#define HER_TOP 1.06f
#define HER_PULL 1.15f
#define HER_BEND 0.93f
#define IDLE 950.0f
#define REDLINE 7900.0f

const Kind KIND[KINDS] = {
    //            half: long  wide  high   kg     m/s  wheel  axles         track tail
    [COUPE] = {"coupe", 2.12f, 1.03f, 1.15f, 1420, 31, 0.383f, 1.40f, -1.40f, 0.98f, 0},
    [HATCH] = {"hatch", 2.02f, 0.89f, 1.47f, 1200, 26, 0.315f, 1.27f, -1.27f, 0.77f, 0},
    [WAGON] = {"wagon", 2.36f, 0.92f, 1.48f, 1600, 28, 0.335f, 1.42f, -1.42f, 0.80f, 0},
    [SUV] = {"suv", 2.36f, 0.97f, 1.74f, 2100, 27, 0.375f, 1.42f, -1.42f, 0.83f, 0},
    [VAN] = {"van", 2.85f, 1.01f, 2.45f, 2600, 24, 0.350f, 1.85f, -1.75f, 0.87f, 0},
    [PICKUP] = {"pickup", 2.70f, 0.96f, 1.80f, 2200, 26, 0.390f, 1.72f, -1.62f, 0.82f, 0},
    [TRUCK] = {"truck", 4.30f, 1.25f, 3.55f, 9500, 21, 0.480f, 2.95f, -2.05f, 1.02f, 0},
    [COACH] = {"coach", 5.80f, 1.27f, 3.50f, 14000, 22.5f, 0.500f, 3.10f, -2.90f, 1.05f, 0},
    [TRACTOR] = {"tractor", 2.95f, 1.25f, 3.60f, 8000, 21, 0.500f, 1.60f, -1.85f, 1.02f, -1.75f},
    [TRAILER] = {"trailer", 6.30f, 1.27f, 3.95f, 16000, 0, 0.500f, 0, -2.70f, 1.02f, 0},
    [CABRIO] = {"cabrio", 2.12f, 1.03f, 1.05f, 1420, 31, 0.383f, 1.40f, -1.40f, 0.98f, 0},
};

static float rnd(Car *c) {
    c->seed = c->seed * 1664525u + 1013904223u;
    return (c->seed >> 8) * (1.0f / 16777216);
}

// How tight it turns here and in this weather, m/s^2. Rain and snow are to be
// seen and heard, more than to be afraid of.
static float hold(const Car *c) {
    return BEND * (c->she ? HER_BEND : 1) * (1 - 0.10f * c->wet) * (1 - 0.18f * c->snow);
}

// The ground is never flat: small waves in the tar, tussocks in the grass.
static float rough(float x, float y, int surface) {
    float a = sinf(x * 1.9f + 1.3f * sinf(y * 0.7f)) * sinf(y * 2.3f + 0.8f * sinf(x * 0.9f));
    float b = sinf(x * 0.61f + y * 0.37f) + sinf(x * 0.23f - y * 0.71f);
    if (surface == ASPHALT) return 0.0022f * a + 0.0045f * b;
    if (surface == SHOULDER) return 0.010f * a + 0.008f * b;
    return 0.016f * a + 0.018f * b;
}

static void clear_around(Car *c, const World *w);

void car_place(Car *c, const World *w, int i) {
    const Track *t = &w->t[(i % w->n + w->n) % w->n];
    float wet = c->wet, snow = c->snow, aid = c->aid, heat = c->heat;
    unsigned seed = c->seed;
    int she = c->she;
    double time = c->time;
    Other keep[N_TRAFFIC];
    memcpy(keep, c->other, sizeof keep);
    memset(c, 0, sizeof *c);
    memcpy(c->other, keep, sizeof keep);
    c->seed = seed ? seed : 12345;
    c->wet = wet; c->snow = snow; c->aid = aid; c->heat = heat; c->time = time; c->she = she;
    float o = -w->half * 0.5f;
    c->x = t->x - sinf(t->head) * o;
    c->y = t->y + cosf(t->head) * o;
    c->head = t->head;
    c->gear = 1;
    c->rpm = IDLE;
    c->gate = -1;
    ground_at(w, c->x, c->y, i, &c->g);
    c->z = c->g.z;
    c->pitch = c->g.nx * cosf(c->head) + c->g.ny * sinf(c->head);
    c->roll = -c->g.nx * sinf(c->head) + c->g.ny * cosf(c->head);
    for (int k = 0; k < 4; k++) {
        c->w[k].x = k < 2 ? FRONT : -REAR;
        c->w[k].y = k % 2 ? -TRACK : TRACK;
        c->w[k].load = MASS * G / 4;
        c->w[k].ground = c->z + c->w[k].x * c->pitch + c->w[k].y * c->roll;
    }
    clear_around(c, w);
}

// The car is struck at (px, py) along (nx, ny), which points away from the
// thing: an impulse stops the approach, friction along the surface turns it.
static float strike(Car *c, float px, float py, float nx, float ny, float bounce, float mu, float other_v) {
    float ch = cosf(c->head), sh = sinf(c->head);
    float rx = px - c->x, ry = py - c->y;
    float vx = c->vx * ch - c->vy * sh - c->r * ry, vy = c->vx * sh + c->vy * ch + c->r * rx;
    float vn = vx * nx + vy * ny - other_v;
    if (vn >= 0) return 0;
    float rn = rx * ny - ry * nx, tx = -ny, ty = nx, vt = vx * tx + vy * ty, rt = rx * ty - ry * tx;
    float j = -(1 + bounce) * vn / (1 / MASS + rn * rn / YAW_I);
    float jt = -vt / (1 / MASS + rt * rt / YAW_I);
    jt = clampf(jt, -mu * j, mu * j);
    float ix = (nx * j + tx * jt) / MASS, iy = (ny * j + ty * jt) / MASS;
    c->vx += ix * ch + iy * sh;
    c->vy += -ix * sh + iy * ch;
    c->r = clampf(c->r + (rn * j + rt * jt) / YAW_I, -6, 6);
    return -vn;
}

// A big crash: up it goes, over and over, and lands on its wheels on the road.
static void tumble(Car *c, float v, float px, float py) {
    float side = -(px - c->x) * sinf(c->head) + (py - c->y) * cosf(c->head);
    c->vz = clampf(5.0f + v * 0.20f, 6.5f, 10.0f);
    c->fly = c->fly_all = 2 * c->vz / G;
    c->flips = (v > 20 ? 2 : 1) * (side > 0 ? 1 : -1);
    c->nods = v > 14 ? 1 : 0;
    c->keep = clampf(c->before * 0.32f, 9, 22);
    c->crashed = 1;
    c->drift = 0; c->charge = 0; c->turbo = 0;
}

static void hurt(Car *c, float v, int what, float px, float py, float most) {       // most: from here on it is a big crash
    if (c->fly > 0) return;
    if (v > c->hit) {
        c->hit = v; c->hit_what = what;
        c->hit_x = px; c->hit_y = py; c->hit_z = c->z + 0.5f;
    }
    if (v > 1.5f) c->daze = fmaxf(c->daze, clampf(v / 12, 0, 1)), c->drift = 0;
    if (v > 3) c->damage = fminf(1, c->damage + v * 0.05f);
    if (v > most) tumble(c, v, px, py);
}

static const float CORNER[4][2] = {{2.27f, 1.03f}, {2.27f, -1.03f}, {-1.98f, 1.03f}, {-1.98f, -1.03f}};

static void corner(const Car *c, int k, float *x, float *y) {
    float ch = cosf(c->head), sh = sinf(c->head);
    *x = c->x + CORNER[k][0] * ch - CORNER[k][1] * sh;
    *y = c->y + CORNER[k][0] * sh + CORNER[k][1] * ch;
}

static void walls(Car *c, const World *w) {
    if (fabsf(c->g.o) < 1.5f || fabsf(c->g.o) > w->half + 6) return;
    for (int k = 0; k < 4; k++) {
        float x, y;
        corner(c, k, &x, &y);
        Ground g;
        ground_at(w, x, y, c->g.i, &g);
        const Track *t = &w->t[g.i];
        int side = g.o > 0 ? 1 : -1;
        int in = (g.i - w->gallery + w->n) % w->n;
        int gal = w->gallery_n && in <= w->gallery_n;
        float at = w->half + 0.86f;
        if (gal) at = side == w->gallery_side ? w->half + 1.33f : w->half + 1.25f;
        else if ((side > 0 ? t->rail_l : t->rail_r) < 0.5f) continue;
        float deep = fabsf(g.o) - at;
        if (deep <= 0 || deep > 1.6f) continue;
        if (!gal && c->z > g.z + 0.9f) continue;                 // over it
        float nx = sinf(t->head) * side, ny = -cosf(t->head) * side;
        c->x += nx * deep; c->y += ny * deep;
        float v = strike(c, x, y, nx, ny, 0.12f, 0.22f, 0);
        if (v > 0) {
            float along = fabsf(c->vx);
            hurt(c, v, gal ? HIT_WALL : HIT_RAIL, x, y, gal ? 1e9f : 17);
            if (along > 3) c->scrape = fmaxf(c->scrape, clampf(along / 30, 0, 1));
        }
    }
}

static void trees(Car *c, const World *w) {
    if (fabsf(c->g.o) < w->half + 2) return;
    int ci = (int)(c->y / 96), cj = (int)(c->x / 96);
    float ch = cosf(c->head), sh = sinf(c->head);
    for (int i = ci - 1; i <= ci + 1; i++)
        for (int j = cj - 1; j <= cj + 1; j++) {
            if (i < 0 || j < 0 || i > 31 || j > 31) continue;
            for (int k = w->plant_first[i * 32 + j]; k < w->plant_first[i * 32 + j + 1]; k++) {
                const Plant *p = &w->plants[k];
                float dx = p->x - c->x, dy = p->y - c->y;
                if (dx * dx + dy * dy > 9) continue;
                float f = dx * ch + dy * sh, l = -dx * sh + dy * ch;
                int sp = (int)p->species;
                if (sp >= 7) {
                    if (fabsf(l) < 1.1f && f > -2 && f < 2.3f && c->hit < 1) {
                        c->hit = fmaxf(c->hit, 0.5f);
                        if (c->hit_what == HIT_NONE) c->hit_what = HIT_BUSH, c->hit_x = p->x, c->hit_y = p->y, c->hit_z = p->z + 0.6f;
                        c->vx *= 1 - 0.4f * STEP * 20;
                    }
                    continue;
                }
                float r = (sp < 3 ? 0.19f : sp == 3 ? 0.07f : sp == 6 ? 0.17f : 0.075f) * p->scale + 0.03f;
                float qf = clampf(f, CORNER[2][0], CORNER[0][0]), ql = clampf(l, -1.03f, 1.03f);
                float ef = f - qf, el = l - ql, e = sqrtf(ef * ef + el * el);
                float nf, nl, deep;
                if (e > r) continue;
                if (e > 1e-4f) nf = -ef / e, nl = -el / e, deep = r - e;
                else if (2.27f - fabsf(f) < 1.03f - fabsf(l)) nf = f > 0 ? -1 : 1, nl = 0, deep = 2.27f - fabsf(f) + r;
                else nf = 0, nl = l > 0 ? -1 : 1, deep = 1.03f - fabsf(l) + r;
                float nx = nf * ch - nl * sh, ny = nf * sh + nl * ch;
                c->x += nx * deep; c->y += ny * deep;
                float px = c->x + qf * ch - ql * sh, py = c->y + qf * sh + ql * ch;
                float v = strike(c, px, py, nx, ny, 0.18f, 0.35f, 0);
                if (v > 0) hurt(c, v, HIT_TREE, px, py, 8);
            }
        }
}

// ---------------------------------------------------------------- traffic

static float turned(float a) {
    while (a > 3.14159265f) a -= 6.2831853f;
    while (a < -3.14159265f) a += 6.2831853f;
    return a;
}

static void put(Other *o, const World *w) {
    float L = w->n * w->ds;
    o->s = fmodf(o->s + L, L);
    int i = (int)(o->s / w->ds) % w->n;
    const Track *t = &w->t[i], *u = &w->t[(i + 1) % w->n];
    float f = o->s / w->ds - i, h = t->head + turned(u->head - t->head) * f;
    o->i = i;
    o->x = mixf(t->x, u->x, f) - sinf(h) * o->o;
    o->y = mixf(t->y, u->y, f) + cosf(h) * o->o;
    float bank = mixf(t->bank, u->bank, f), grade = (u->z - t->z) / w->ds;
    o->z = mixf(t->z, u->z, f) + o->o * bank;
    o->head = o->v < 0 ? h + 3.14159265f : h;
    o->pitch = o->v < 0 ? -grade : grade;
    o->roll = o->v < 0 ? -bank : bank;
}

void trailer_at(const Other *o, float *x, float *y) {
    float t = KIND[o->kind].tail;
    *x = o->x + cosf(o->head) * t - cosf(o->trailer) * TRAILER_MID;
    *y = o->y + sinf(o->head) * t - sinf(o->trailer) * TRAILER_MID;
}

static int heavy(int kind) { return kind == TRUCK || kind == COACH || kind == TRACTOR; }

static void fresh(Car *c, Other *o, const World *w, float s) {
    // half of what one meets are cars of all sorts; no more than four big ones
    static const unsigned char LOT[] = {COUPE, HATCH, HATCH, HATCH, WAGON, WAGON, WAGON, SUV, SUV, SUV, VAN, VAN, PICKUP, PICKUP,
        TRUCK, TRUCK, COACH, TRACTOR, TRACTOR, TRACTOR};
    int big = 0;
    for (int k = 0; k < N_TRAFFIC; k++) big += &c->other[k] != o && heavy(c->other[k].kind);
    memset(o, 0, sizeof *o);
    int oncoming = rnd(c) < 0.25f + 0.25f * c->heat;                          // most go the same way: something to pass
    do o->kind = LOT[(int)(rnd(c) * sizeof LOT) % sizeof LOT]; while (big >= 4 && heavy(o->kind));
    o->s = s;
    o->aim = o->o = w->half * (oncoming ? 0.5f : -0.5f);
    o->v = KIND[o->kind].pace * (0.88f + 0.24f * rnd(c)) * (oncoming ? -1 : 1);
    o->paint = 1 + (int)(rnd(c) * 11);
    put(o, w);
    o->trailer = o->head;
    o->mark = 1;
}

// Room for a car that is put back on the road.
static void clear_around(Car *c, const World *w) {
    for (int k = 0; k < N_TRAFFIC; k++) {
        float d = c->other[k].s - c->g.s;
        if (c->other[k].mark && (fabsf(d) < 45 || c->other[k].loose > 0)) fresh(c, &c->other[k], w, c->g.s + 330 + 47 * k);
    }
}

void traffic_place(Car *c, const World *w) {
    float L = w->n * w->ds;
    memset(c->other, 0, sizeof c->other);
    for (int k = 0; k < N_TRAFFIC; k++) fresh(c, &c->other[k], w, c->g.s + 190 + (L - 420) * (k + 0.6f * rnd(c)) / N_TRAFFIC);
}

static float ahead(const World *w, float a, float b) {       // metres from a forward to b, -L/2 .. L/2
    float L = w->n * w->ds, d = fmodf(b - a + 1.5f * L, L) - 0.5f * L;
    return d;
}

static float behind(const Other *o) {                        // how far it reaches back from its middle
    const Kind *k = &KIND[o->kind];
    return k->tail < 0 ? -k->tail + TRAILER_MID + KIND[TRAILER].hl : k->hl;
}

// The car against one body (half `hl` x `hw`, at x, y, head) of something of
// `mass` that moves with o->vx, vy: two rectangles, parted along the axis on
// which they overlap least.
static void touch(Car *c, Other *o, float x, float y, float head, float hl, float hw, float mass) {
    float dx = x - c->x, dy = y - c->y, reach = hl + 3.4f;
    if (dx * dx + dy * dy > reach * reach) return;
    float best = 1e9f, bx = 0, by = 0;
    float hx[2] = {c->head, head};
    for (int a = 0; a < 4; a++) {
        float ang = hx[a / 2] + (a % 2 ? 1.5707963f : 0), ax = cosf(ang), ay = sinf(ang);
        float mine = 2.12f * fabsf(cosf(ang - c->head)) + 1.03f * fabsf(sinf(ang - c->head));
        float its = hl * fabsf(cosf(ang - head)) + hw * fabsf(sinf(ang - head));
        float dist = dx * ax + dy * ay, over = mine + its - fabsf(dist);
        if (over < 0) return;
        if (over < best) best = over, bx = dist > 0 ? -ax : ax, by = dist > 0 ? -ay : ay;
    }
    if (mass < 4000) mass *= 0.35f;                          // cars are skittles, lorries are not
    float give = mass / (mass + MASS);                       // the lighter one moves out of the way
    c->x += bx * best * give; c->y += by * best * give;
    if (o->loose == 0) o->vx = cosf(o->head) * fabsf(o->v), o->vy = sinf(o->head) * fabsf(o->v), o->r = 0;
    o->x -= bx * best * (1 - give); o->y -= by * best * (1 - give);
    // where: the middle of the corners of either that are inside the other
    float px = 0, py = 0; int np = 0;
    for (int a = 0; a < 8; a++) {
        float cx, cy, h, qx, qy, ql, qw;
        if (a < 4) corner(c, a, &cx, &cy), h = head, qx = x, qy = y, ql = hl, qw = hw;
        else {
            float f = a & 1 ? hl : -hl, l = a & 2 ? hw : -hw;
            cx = x + f * cosf(head) - l * sinf(head); cy = y + f * sinf(head) + l * cosf(head);
            h = c->head; qx = c->x; qy = c->y; ql = 2.12f; qw = 1.03f;
        }
        float ex = cx - qx, ey = cy - qy;
        if (fabsf(ex * cosf(h) + ey * sinf(h)) < ql + 0.2f && fabsf(-ex * sinf(h) + ey * cosf(h)) < qw + 0.2f) px += cx, py += cy, np++;
    }
    if (np) px /= np, py /= np;
    else px = c->x - bx, py = c->y - by;
    float ch = cosf(c->head), sh = sinf(c->head);
    float wx = c->vx * ch - c->vy * sh, wy = c->vx * sh + c->vy * ch;
    float vn = (wx - o->vx) * bx + (wy - o->vy) * by;
    if (vn >= 0) return;
    float both = (o->vx * bx + o->vy * by) + vn * (1 - give);     // the speed the two have in common after it
    float v = strike(c, px, py, bx, by, 0.15f, 0.30f, both);
    float ix = c->vx * cosf(c->head) - c->vy * sinf(c->head) - wx, iy = c->vx * sinf(c->head) + c->vy * cosf(c->head) - wy;
    float share = MASS / mass;
    o->vx -= ix * share; o->vy -= iy * share;
    o->r = clampf(o->r - ((px - o->x) * iy - (py - o->y) * ix) * MASS / (mass * (hl * hl + hw * hw) / 3), -4, 4);
    if (-vn > 2 || o->loose > 0) o->loose = 0.01f;                 // a brush past does not stop it
    if (-vn > 9 && mass < 2000 && o->up <= 0) o->vz = clampf(-vn * 0.26f, 3.0f, 8.0f), o->hop = 2 * o->vz / G, o->flips = o->r > 0 ? 1 : -1;
    if (v > 0) hurt(c, -vn, HIT_CAR, px, py, mass > 2000 ? 24 : o->v < 0 ? 32 : 44);
}

static void traffic(Car *c, const World *w, float dt) {
    for (int k = 0; k < N_TRAFFIC; k++) {
        Other *o = &c->other[k];
        const Kind *kd = &KIND[o->kind];
        if (o->loose > 0) {
            // hit: it slides to a stop on its tyres
            o->loose += dt;
            float v = hypotf(o->vx, o->vy), f = fmaxf(0, v - 6.5f * dt) / (v + 1e-6f);
            o->vx *= f; o->vy *= f;
            o->r *= expf(-dt * 1.6f);
            o->x += o->vx * dt; o->y += o->vy * dt;
            o->head += o->r * dt;
            Ground g;
            ground_at(w, o->x, o->y, o->i, &g);
            o->up += o->vz * dt; o->vz -= G * dt;
            if (o->up <= 0) o->up = o->vz = 0;
            o->i = g.i; o->z = g.z + o->up; o->s = g.s; o->o = g.o;
            o->pitch = g.nx * cosf(o->head) + g.ny * sinf(o->head);
            o->roll = -g.nx * sinf(o->head) + g.ny * cosf(o->head);
            o->brake = 1;
            if (o->loose > 1.5f && v < 1 && fabsf(g.o) < w->half + 30) {
                // it still runs: it straightens up and pulls over, out of the way
                const Track *t = &w->t[g.i];
                float to = t->head + (o->v < 0 ? 3.14159265f : 0), e = turned(to - o->head), side = o->v < 0 ? 1 : -1;
                o->head += clampf(e, -0.9f * dt, 0.9f * dt);
                float room = w->half + kd->hw + 0.4f, off = side * room - g.o;
                if (fabsf(e) < 0.5f && fabsf(off) > 0.3f) {
                    o->x -= sinf(t->head) * clampf(off, -1.3f * dt, 1.3f * dt) - cosf(o->head) * 1.6f * dt;
                    o->y += cosf(t->head) * clampf(off, -1.3f * dt, 1.3f * dt) + sinf(o->head) * 1.6f * dt;
                }
            }
        } else {
            int dir = o->v < 0 ? -1 : 1, big = heavy(o->kind);
            float v = fabsf(o->v);
            // no faster than the bends ahead allow, nor than whoever is in front; big ones crawl uphill
            float up = (w->t[(o->i + 4) % w->n].z - w->t[(o->i + w->n - 4) % w->n].z) / (8 * w->ds) * dir;
            float want = kd->pace * (0.86f + 0.024f * o->paint);
            if (big) want *= 1 - clampf(up * 5.5f, -0.05f, 0.42f);
            for (int q = 0; q < 40; q += 4) {
                float cv = fabsf(w->t[(o->i + dir * q + w->n) % w->n].curv);
                want = fminf(want, sqrtf((big ? 2.6f : 4.2f) / (cv + 1e-4f)) + q * 0.10f);
            }
            for (int q = 0; q < N_TRAFFIC; q++) {
                const Other *p = &c->other[q];
                float d = ahead(w, o->s, p->s) * dir;
                if (q == k || d <= 0 || fabsf(p->o - o->o) >= 2.0f) continue;
                d -= kd->hl + ((p->v < 0) == (o->v < 0) ? behind(p) : KIND[p->kind].hl);
                if (d < 26) want = fminf(want, fmaxf(0, fabsf(p->v) * (p->loose > 0 ? 0 : 1) + (d - 6) * 0.5f));
            }
            float me = ahead(w, o->s, c->g.s) * dir;
            if (me > 0 && me < 40 + kd->hl && fabsf(c->g.o - o->o) < 2.1f) {
                float mine = c->vx * cosf(c->head - o->head);
                want = fminf(want, fmaxf(0, mine + (me - kd->hl - 7) * 0.55f));
            }
            // it moves over for someone coming at it, and keeps off the middle in bends if it is long
            float dodge = 0, side = o->aim > 0 ? 1 : -1, room = w->half - kd->hw - 0.35f;
            if (me > 0 && me < 70 && fabsf(c->g.o - o->o) < 1.03f + kd->hw + 0.8f && c->vx * cosf(c->head - o->head) < 0) dodge = 2.0f;
            if (big) dodge = fmaxf(dodge, 0.5f);
            o->o += clampf(side * fminf(fabsf(o->aim) + dodge, room) - o->o, -1.8f * dt, 1.8f * dt);
            float a = clampf((want - v) * 1.2f, big ? -5 : -7, big ? 0.9f : 2.2f);
            o->brake += ((a < -0.8f) - o->brake) * fminf(1, dt * 12);
            v = fmaxf(0, v + a * dt);
            o->v = v * dir + (v == 0 ? 1e-3f * dir : 0);
            o->s += o->v * dt;
            put(o, w);
        }
        if (kd->tail < 0) {
            // a trailer goes where its wheels roll: it turns after the pin it hangs on
            float v = o->loose > 0 ? o->vx * cosf(o->head) + o->vy * sinf(o->head) : fabsf(o->v);
            o->trailer += v * dt / TRAILER_AXLE * sinf(turned(o->head - o->trailer));
            float bend = turned(o->trailer - o->head);
            if (fabsf(bend) > 1.0f) o->trailer = o->head + (bend > 0 ? 1.0f : -1.0f);
        }
        float d = ahead(w, c->g.s, o->s);
        // far behind, or far ahead and gone out of sight: it turns up again further on, as something else
        if (d < -170 || d > 1500 || (o->loose > 9 && fabsf(d) > 90)) {
            float s = c->g.s + 540 + (620 - 300 * c->heat) * rnd(c);
            int ok = 1;
            for (int q = 0; q < N_TRAFFIC; q++)
                if (q != k && fabsf(ahead(w, s, c->other[q].s)) < 60 - 25 * c->heat) ok = 0;
            if (ok) fresh(c, o, w, s), kd = &KIND[o->kind];
        }
        // passing, and passing close
        float gone = (o->v > 0 ? kd->hl : behind(o)) + 1;
        if (!o->passed && d < -gone && d > -gone - 12 && c->vx > 8) {
            o->passed = 1;
            if (o->loose == 0) {
                float gap = fabsf(o->o - c->g.o) - 1.03f - kd->hw;
                if (gap < 0.75f && c->vx - o->v > 9) c->near++, c->turbo = fmaxf(c->turbo, 0.9f);
                else if (o->v > 0) c->over++;
            }
        }
        if (d > 5) o->passed = 0;
        if (c->fly > 0 || fabsf(o->z - c->z) > 1.4f) continue;
        touch(c, o, o->x, o->y, o->head, kd->hl, kd->hw, kd->mass);
        if (kd->tail < 0) {
            float tx, ty;
            trailer_at(o, &tx, &ty);
            touch(c, o, tx, ty, o->trailer, KIND[TRAILER].hl, KIND[TRAILER].hw, KIND[TRAILER].mass);
        }
    }
}

// ---------------------------------------------------------------- the car

// In the air after a crash: along the road and to the right side of it,
// turning over a whole number of times.
static void flying(Car *c, const World *w, float dt, float *fx, float *fy) {
    const Track *t = &w->t[c->g.i];
    c->fly = fmaxf(0, c->fly - dt);
    float f = 1 - c->fly / c->fly_all, left = fmaxf(c->fly, 0.25f);
    f = f * f * (3 - 2 * f) * 0.5f + f * 0.5f;
    c->flip = 6.2831853f * c->flips * f; c->flop = 6.2831853f * c->nods * f;
    float side = clampf((-w->half * 0.5f - c->g.o) / left, -16, 16), wx = cosf(t->head) * c->keep - sinf(t->head) * side, wy = sinf(t->head) * c->keep + cosf(t->head) * side;
    float ch = cosf(c->head), sh = sinf(c->head);
    c->vx = wx * ch + wy * sh; c->vy = -wx * sh + wy * ch;
    c->r = clampf(turned(t->head - c->head) / left, -9, 9);
    c->steer *= 1 - 5 * dt; c->throttle = 0; c->brake = 0;
    *fx = *fy = 0;
    if (c->fly == 0) {
        c->flip = c->flop = 0;
        c->r = 0; c->daze = 0.25f; c->gear = 2;
        c->vx = c->keep; c->vy = 0;
        c->land = fmaxf(c->land, 4);
    }
}

// How it drives: not the tyres of a real car but what a driver wants. The
// velocity turns as the thumb says, the nose follows the velocity, or hangs
// out by an angle of its own: a drift. Both pedals start one (so does the
// brake alone in a bend); it goes on by itself while the thumb holds it, and
// pays with a turbo when it ends.
static void drive(Car *c, const World *w, const Input *in, float dt, int down, float *fx, float *fy) {
    Wheel *W = c->w;
    float v = hypotf(c->vx, c->vy), gas = in->gas, brake = in->brake, off_road = 0;
    for (int k = 0; k < 4; k++) off_road += W[k].surface == GRASS ? 0.25f : 0;
    int both = gas > 0.5f && brake > 0.5f, back = c->gear == 0;
    c->daze = fmaxf(0, c->daze - dt * 1.5f);
    c->damage = fmaxf(0, c->damage - dt * 0.30f);              // it smokes a little, that is all
    c->turbo = fmaxf(0, c->turbo - dt);
    float own = (1 - c->daze) * (down >= 2 ? 1 : 0.55f);
    c->hand += (clampf(in->steer, -1, 1) - c->hand) * fminf(1, dt * 15);
    float hand = c->hand, beta = v > 3 && !back ? atan2f(c->vy, c->vx) : 0;
    float most = fminf(hold(c) / (v * v + 4), 0.17f), k = hand * most, angle = 0;

    // --- drifts
    if (!c->drift && v > 14 && own > 0.6f && fabsf(hand) > 0.22f && (both || brake > 0.5f)) c->drift = hand > 0 ? 1 : -1, c->charge = c->rest = 0;
    float into = hand * c->drift;                              // the thumb with the bend, or against it
    if (c->drift) {
        c->rest = into < -0.6f ? c->rest + 3 * dt : into < 0.10f || (gas < 0.5f && !both) ? c->rest + dt : 0;
        c->charge += dt * (0.7f + 0.5f * fmaxf(into, 0));
        if (c->rest > 0.38f || v < 11 || own < 0.5f) {
            if (c->charge > 0.75f && v > 11 && own >= 0.5f) c->turbo = clampf(0.5f + c->charge * 0.75f, 1, 2.6f), c->kick = 1;
            c->drift = 0; c->charge = 0;
        }
    }

    // --- the road helps: the car goes round a bend by itself, more or less,
    // lines itself up when the thumb rests, and shies from the edge
    float road = 0, on = 0;
    if (v > 2 && !back) {
        const Track *t = &w->t[c->g.i];
        float off = turned(c->head + beta - t->head);
        on = c->aid * smooth(3, 9, v) * smooth(1.1f, 0.6f, fabsf(off)) * smooth(w->half + 9, w->half + 3, fabsf(c->g.o));
        for (int q = 0; q < 4; q++) road += 0.25f * w->t[(c->g.i + (int)(v * (0.04f + 0.07f * q) / w->ds)) % w->n].curv;
        float o = c->g.o + sinf(off) * v * 0.40f, over = fabsf(o) - (w->half - 1.6f);
        float edge = over > 0 ? fminf(over, 3.0f) * 2.2f / fmaxf(v * v * 0.40f, 30) * (o > 0 ? -1 : 1) : 0;
        float line = -off / (fmaxf(v, 8) * 0.50f) * (1 - 0.6f * fabsf(hand));
        k += on * (road * 0.95f + line + edge * (1 - 0.4f * fabsf(hand)));
        if (c->drift) {
            most *= DRIFT;
            k = on * (road * 0.95f + edge) + (1 - on) * c->drift * most * 0.60f + c->drift * most * (into - 0.40f) * 0.42f;
            angle = c->drift * (0.40f + 0.24f * into + 0.10f * smooth(0, 0.3f, c->charge));
        }
        // a car it would just clip: the wheel gives a little, away from it.
        // What was to be a crash becomes a close call
        for (int q = 0; q < N_TRAFFIC; q++) {
            const Other *o = &c->other[q];
            float d = ahead(w, c->g.s, o->s), vo = o->loose > 0 ? 0 : o->v, close = v - vo;
            if (!o->mark || d < -behind(o) || d > 95 || close < 4) continue;
            float t_ = clampf((d - 2.2f - KIND[o->kind].hl) / close, 0.18f, 1.1f);
            if (t_ >= 1.1f) continue;
            float side = c->g.o + sinf(off) * v * t_ + 0.5f * hand * most * v * v * t_ * t_ - o->o, room = 1.03f + KIND[o->kind].hw + 0.45f;
            float way = fabsf(hand) > 0.25f ? (hand > 0 ? 1 : -1) : side > 0 ? 1 : -1;
            if (way * (c->g.o - o->o) < -0.8f) way = -way;              // not across its bows
            if (o->o + way * room > w->half + 0.8f || o->o + way * room < -w->half - 0.8f) way = -way;
            float miss = room - way * side;
            if (miss > 0 && miss < 2 * room) k += way * c->aid * 0.75f * fminf(2 * miss / (v * v * t_ * t_), 0.45f * most);
        }
        if (c->aid > 0.75f) {
            // EASY: it lifts for the bend that comes, and brakes for what stands in the way
            float limit = 1e9f, a = hold(c) * (c->drift ? DRIFT : 1);
            for (int q = 0; q < 60; q += 2) limit = fminf(limit, a * 0.92f / (fabsf(w->t[(c->g.i + q) % w->n].curv) + 1e-4f) + 2 * STOP * 0.5f * q * w->ds);
            float fast = v - sqrtf(limit);
            if (fast > 0) gas *= 1 - smooth(0, 3, fast), brake = fmaxf(brake, clampf(fast * 0.15f, 0, 0.6f));
            for (int q = 0; q < N_TRAFFIC; q++) {
                const Other *o = &c->other[q];
                float d = ahead(w, c->g.s, o->s), vo = o->loose > 0 ? 0 : o->v, gap = d - 2.2f - (vo < 0 ? KIND[o->kind].hl : behind(o)), close = v - vo;
                if (!o->mark || gap > 130 || gap < -1 || close < 3) continue;
                float in_t = fminf(gap / close, 1.0f), side = c->g.o + sinf(off) * v * in_t + 0.5f * hand * most * v * v * in_t * in_t;
                if (fabsf(o->o - side) < 0.9f + KIND[o->kind].hw && fabsf(o->o - c->g.o) < 3.2f && close * close / (2 * fmaxf(gap - 2, 0.5f)) > 0.8f * STOP) gas = 0, brake = 1;
            }
        }
    }
    k = clampf(k, -most, most);

    // --- faster and slower
    float top = c->turbo > 0 ? TOP_TURBO : TOP, a, slope = c->g.nx * cosf(c->head) + c->g.ny * sinf(c->head);
    for (int q = 0; q < N_TRAFFIC; q++) {                      // in the slipstream
        const Other *o = &c->other[q];
        float d = ahead(w, c->g.s, o->s);
        if (o->mark && o->v > 0 && d > 4 && d < 34 && fabsf(o->o - c->g.o) < 1.5f) top += 6;
    }
    if (c->she) top *= HER_TOP;
    top *= 1 - 0.06f * c->snow - 0.05f * (c->drift != 0);
    if (off_road > 0) top = mixf(top, 40, off_road);
    if (c->drift) brake = 0;                                   // the brake has done its work
    if (c->gear > 0 && brake > 0.3f && gas < 0.1f && v < 0.8f) c->gear = 0, back = 1;
    if (back && (gas > 0.1f || brake < 0.1f)) c->gear = 1, back = 0;
    if (back) a = c->vx > -9 ? -8 : 0;
    else {
        a = gas * (PULL * (c->she ? HER_PULL : 1) * (1 - powf(fminf(v / top, 1), 1.7f)) + 0.4f) + (c->turbo > 0 ? 13 * (1 - smooth(top * 0.9f, top, v)) : 0);
        a -= (1 - gas) * (1.5f + 0.055f * v) * (c->turbo <= 0) + brake * STOP * smooth(0, 1.5f, v);
        if (v > top) a -= (v - top) * (off_road > 0 ? 1.1f : 0.7f);
        a -= slope * 4.0f;
        if (v < 1 && gas < 0.05f) a = 0;                       // it stands, on a hill too
    }
    if (down < 2) a *= 0.3f;
    c->throttle += clampf((c->turbo > 0 ? 1 : gas) - c->throttle, -9 * dt, 6 * dt);
    c->brake += clampf(brake - c->brake, -14 * dt, 9 * dt);

    // --- it turns
    float turn = 0;
    if (back || v < 1.2f) {
        c->vx += a * dt; c->vy *= 1 - fminf(1, 8 * dt);
        if (!back && gas < 0.05f) c->vx *= 1 - 3 * dt;
        c->r += (hand * 0.17f * c->vx - c->r) * fminf(1, dt * 10);
    } else {
        turn = k * v * own;
        float r = turn + clampf(beta + angle, -1.6f, 1.6f) * (c->drift ? 5.5f : 6.5f);
        c->r += (r - c->r) * fminf(1, dt * 16 * fmaxf(own, 0.12f));
        float s = fmaxf(v + a * dt, 0);
        beta += (turn - c->r) * dt;
        c->vx = s * cosf(beta); c->vy = s * sinf(beta);
    }
    c->ax += (a - c->ax) * fminf(1, dt * 12);
    c->ay += (turn * v - c->ay) * fminf(1, dt * 12);
    *fx = MASS * clampf(a, -14, 9) * 0.8f;
    *fy = MASS * turn * v * 0.42f;
    float point = c->drift ? clampf(-beta * 0.9f, -0.55f, 0.55f) * -1 : clampf(k * (FRONT + REAR) * 1.7f + hand * 0.05f, -0.5f, 0.5f);
    c->steer += clampf(point - c->steer, -5 * dt, 5 * dt);

    // --- the engine, for the ear; the wheels, for the eye
    static const float UP[7] = {0, 15, 28, 42, 56, 71, 200};
    float f = fabsf(c->vx);
    if (c->shift > 0) c->shift -= dt;
    else if (c->gear > 0 && down > 1) {
        if (c->gear < 6 && f > UP[c->gear]) c->gear++, c->shift = 0.14f, c->shifted = 1;
        else if (c->gear > 1 && f < UP[c->gear - 1] * 0.84f) c->gear--, c->shift = 0.10f, c->shifted = -1;
    }
    float rev = back ? 1500 + f * 300 : 2300 + 5400 * f / (c->gear < 6 ? UP[c->gear] : 98) + (c->drift ? 900 : 0);
    if (gas < 0.1f && f < 6) rev = IDLE + f * 220;
    if (down == 0) rev += 1500 * gas;
    c->rpm += (fminf(rev, REDLINE) - c->rpm) * fminf(1, dt * 14);
    int spin = gas > 0.5f && f < 13 && !back;
    for (int q = 0; q < 4; q++) {
        int rear = q > 1;
        W[q].w = (rear && spin ? fmaxf(f, 22) : c->vx) / RADIUS;
        W[q].turn = fmodf(W[q].turn + W[q].w * dt, 6.2831853f);
        W[q].slip = rear ? (c->drift ? 1.75f : spin ? 1.9f : 0) : 0;
        W[q].slip = fmaxf(W[q].slip, fmaxf(brake > 0.8f ? 1.3f : 0, fmaxf(c->daze * 2.2f, 0.75f * fabsf(turn * v) / hold(c))));
        W[q].sx = W[q].sy = W[q].slip * 0.7f;
    }
}

static void substep(Car *c, const World *w, const Input *in, float dt) {
    float ch = cosf(c->head), sh = sinf(c->head);
    float speed = hypotf(c->vx, c->vy);
    Wheel *W = c->w;

    // --- the wheels on the ground
    float load = 0;
    float press[4];
    for (int k = 0; k < 4; k++) {
        Wheel *q = &W[k];
        q->px = c->x + q->x * ch - q->y * sh;
        q->py = c->y + q->x * sh + q->y * ch;
        Ground g;
        ground_at(w, q->px, q->py, c->g.i, &g);
        q->surface = g.surface;
        float z = g.z + rough(q->px, q->py, g.surface);
        float dz = clampf((z - q->ground) / dt, -6, 6);
        q->ground = z;
        float body = c->z + q->x * c->pitch + q->y * c->roll;
        float dbody = c->vz + q->x * c->dpitch + q->y * c->droll;
        press[k] = z - body;
        float rest = MASS * G * (k < 2 ? REAR : FRONT) / (FRONT + REAR) / 2;
        float s = k < 2 ? SPRING_F : SPRING_R;
        float f = rest + s * press[k] + DAMP * (dz - dbody);
        if (press[k] > 0.085f) f += (press[k] - 0.085f) * 260000;     // the bump stops
        q->sink = press[k];
        q->load = f;
    }
    float bar = (press[0] - press[1]) * BAR_F;
    W[0].load += bar; W[1].load -= bar;
    bar = (press[2] - press[3]) * BAR_R;
    W[2].load += bar; W[3].load -= bar;
    int down = 0;
    for (int k = 0; k < 4; k++) {
        W[k].load = clampf(W[k].load, 0, 26000);
        if (W[k].load > 0) down++;
        load += W[k].load;
    }

    float fx, fy;
    if (c->fly > 0) flying(c, w, dt, &fx, &fy);
    else drive(c, w, in, dt, down, &fx, &fy);
    ch = cosf(c->head); sh = sinf(c->head);
    c->x += dt * (c->vx * ch - c->vy * sh);
    c->y += dt * (c->vx * sh + c->vy * ch);
    c->head = turned(c->head + dt * c->r);

    // --- and its body on the springs
    float mp = fx * CG_H * (down > 0), mr = fy * CG_H * (down > 0);
    for (int k = 0; k < 4; k++) mp += W[k].load * W[k].x, mr += W[k].load * W[k].y;
    float vz0 = c->vz;
    c->vz += dt * ((load - DOWN * speed * speed) / MASS - (down || c->fly > 0 ? G : 1.6f * G));     // jumps are short and sharp
    c->dpitch += dt * (mp / PITCH_I - c->dpitch * 0.8f);
    c->droll += dt * (mr / ROLL_I - c->droll * 0.8f);
    c->z += dt * c->vz;
    c->pitch = clampf(c->pitch + dt * c->dpitch, -0.6f, 0.6f);
    c->roll = clampf(c->roll + dt * c->droll, -0.6f, 0.6f);
    // the floor of the car on the ground
    float low = c->g.z - 0.13f;
    if (c->z < low) {
        if (c->vz < -1.2f) c->land = fmaxf(c->land, -c->vz);
        c->z = low;
        c->vz = fmaxf(c->vz, 0);
    }
    if (c->fly > 0) c->air = 0;
    else if (down == 0) c->air += dt;
    else {
        if (c->air > 0.12f) c->land = fmaxf(c->land, -vz0);
        if (c->air > 0 && down >= 2) c->air = 0;
    }
}

void car_step(Car *c, const World *w, const Input *in, float dt) {
    c->hit = c->scrape = c->land = 0;
    c->kick = c->crashed = 0;
    c->before = hypotf(c->vx, c->vy);
    c->hit_what = HIT_NONE;
    c->gate = -1;
    c->near = c->over = c->shifted = 0;
    c->time += dt;
    int n = (int)ceilf(dt / STEP);
    float h = dt / n;
    for (int k = 0; k < n; k++) {
        float s0 = c->g.s;
        ground_at(w, c->x, c->y, c->g.i, &c->g);
        for (int q = 0; q < 8; q++) {
            float at = w->gates[q] * w->ds, a = ahead(w, s0, at), b = ahead(w, c->g.s, at);
            if (a > 0 && a < 20 && b <= 0) c->gate = q;
        }
        substep(c, w, in, h);
        if (k % 4 == 0 && c->fly <= 0) {
            walls(c, w);
            trees(c, w);
        }
    }
    traffic(c, w, dt);
}

// A driver for tests, and for the picture behind the menu.
void car_bot(const Car *c, const World *w, float skill, Input *in) {
    float v = fmaxf(c->vx, 0);
    float mu = hold(c) / G * 0.80f * skill;
    float want = TOP_TURBO;
    for (int q = 0; q < 130; q += 2) {
        const Track *t = &w->t[(c->g.i + q) % w->n];
        float top = sqrtf(mu * G / (fabsf(t->curv) + 1e-4f));
        want = fminf(want, sqrtf(top * top + 2 * mu * G * 0.72f * fmaxf(0, q * w->ds - 4)));
    }
    float lane = -w->half * 0.45f;
    float curv = w->t[(c->g.i + 14) % w->n].curv;
    lane += clampf(curv * 60, -1.6f, 1.6f);
    for (int k = 0; k < N_TRAFFIC; k++) {
        const Other *o = &c->other[k];
        float d = ahead(w, c->g.s, o->s);
        if (d > 0 && d < 45 + behind(o) && fabsf(o->o - lane) < 2.0f) {
            float left = 1;
            for (int j = 0; j < N_TRAFFIC; j++) {
                float e = ahead(w, c->g.s, c->other[j].s);
                if (j != k && e > -5 && e < 150 && c->other[j].o > 0) left = 0;
            }
            if (left && o->v > 0) lane = w->half * 0.5f;
            else want = fminf(want, fmaxf(0, o->v) + (d - 10 - behind(o)) * 0.5f);
        }
    }
    int q = (int)((6 + v * 0.42f) / w->ds);
    const Track *t = &w->t[(c->g.i + q) % w->n];
    float tx = t->x - sinf(t->head) * lane, ty = t->y + cosf(t->head) * lane;
    float dx = tx - c->x, dy = ty - c->y, ch = cosf(c->head), sh = sinf(c->head);
    float f = dx * ch + dy * sh, l = -dx * sh + dy * ch;
    float k = 2 * l / (f * f + l * l);
    in->steer = clampf(k / fminf(hold(c) / (v * v + 4), 0.17f), -1, 1);
    in->gas = clampf((want - v) * 0.35f + 0.15f, 0, 1);
    in->brake = clampf((v - want) * 0.28f - 0.1f, 0, 1);
    if (in->brake > 0.05f) in->gas = 0;
}
