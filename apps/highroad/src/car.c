#include "car.h"

#include <math.h>
#include <string.h>

#define G 9.81f
#define STEP (1.0f / 600)

// a mid-engined coupe
#define MASS 1420.0f
#define YAW_I 2050.0f
#define PITCH_I 1750.0f
#define ROLL_I 520.0f
#define CG_H 0.44f
#define FRONT 1.56f            // axles from the centre of mass
#define REAR 1.235f
#define TRACK 0.98f
#define RADIUS 0.383f
#define WHEEL_I 1.5f
#define SPRING_F 48000.0f
#define SPRING_R 58000.0f
#define DAMP 4600.0f
#define BAR_F 26000.0f         // anti-roll bars
#define BAR_R 15000.0f
#define DRAG 0.44f
#define DOWN 0.85f             // newton of downforce per (m/s)^2
#define SLIP_X 0.095f          // where the tyres grip most: share of slip along,
#define SLIP_F 0.118f          // tangent of the slip angle in front
#define SLIP_R 0.112f          // and behind
#define BRAKE 15500.0f         // newton, all four

static const float RATIO[7] = {-3.4f, 3.30f, 2.22f, 1.63f, 1.26f, 1.01f, 0.82f};
#define FINAL 3.75f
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
};

static float rnd(Car *c) {
    c->seed = c->seed * 1664525u + 1013904223u;
    return (c->seed >> 8) * (1.0f / 16777216);
}

static float torque(float rpm) {           // newton metre, at full throttle
    static const float t[] = {300, 390, 455, 510, 548, 560, 545, 500, 420, 250};      // every 1000/min
    float f = clampf(rpm / 1000, 0, 8.99f);
    int i = (int)f;
    return mixf(t[i], t[i + 1], f - i);
}

// How well rubber holds on what it stands on.
static float grip(const Car *c, int surface) {
    if (surface == ASPHALT) return 1.34f * (1 - 0.30f * c->wet) * (1 - 0.53f * c->snow);
    if (surface == SHOULDER) return 0.96f * (1 - 0.12f * c->wet) * (1 - 0.44f * c->snow);
    return 0.76f * (1 - 0.25f * c->wet) * (1 - 0.48f * c->snow);
}

// The ground is never flat: small waves in the tar, tussocks in the grass.
static float rough(float x, float y, int surface) {
    float a = sinf(x * 1.9f + 1.3f * sinf(y * 0.7f)) * sinf(y * 2.3f + 0.8f * sinf(x * 0.9f));
    float b = sinf(x * 0.61f + y * 0.37f) + sinf(x * 0.23f - y * 0.71f);
    if (surface == ASPHALT) return 0.0022f * a + 0.0045f * b;
    if (surface == SHOULDER) return 0.010f * a + 0.008f * b;
    return 0.022f * a + 0.026f * b;
}

static void clear_around(Car *c, const World *w);

void car_place(Car *c, const World *w, int i) {
    const Track *t = &w->t[(i % w->n + w->n) % w->n];
    float dmg = c->damage, wet = c->wet, snow = c->snow, aid = c->aid;
    unsigned seed = c->seed;
    double time = c->time;
    Other keep[N_TRAFFIC];
    memcpy(keep, c->other, sizeof keep);
    memset(c, 0, sizeof *c);
    memcpy(c->other, keep, sizeof keep);
    c->seed = seed ? seed : 12345;
    c->damage = dmg; c->wet = wet; c->snow = snow; c->aid = aid; c->time = time;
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

static void hurt(Car *c, float v, int what, float px, float py) {
    if (v > c->hit) {
        c->hit = v; c->hit_what = what;
        c->hit_x = px; c->hit_y = py; c->hit_z = c->z + 0.5f;
    }
    if (v > 3) c->damage = fminf(1, c->damage + fminf(0.34f, (v - 3) * (v - 3) * 0.0008f + (v - 3) * 0.003f));    // no one blow is the end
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
            hurt(c, v, gal ? HIT_WALL : HIT_RAIL, x, y);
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
                if (v > 0) hurt(c, v, HIT_TREE, px, py);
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
    int oncoming = rnd(c) < 0.5f;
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
    if (v > 0) hurt(c, -vn * (0.35f + 0.45f * give), HIT_CAR, px, py);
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
            o->i = g.i; o->z = g.z; o->s = g.s; o->o = g.o;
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
            float s = c->g.s + 540 + 620 * rnd(c);
            int ok = 1;
            for (int q = 0; q < N_TRAFFIC; q++)
                if (q != k && fabsf(ahead(w, s, c->other[q].s)) < 60) ok = 0;
            if (ok) fresh(c, o, w, s), kd = &KIND[o->kind];
        }
        // passing, and passing close
        float gone = (o->v > 0 ? kd->hl : behind(o)) + 1;
        if (!o->passed && d < -gone && d > -gone - 12 && c->vx > 8) {
            o->passed = 1;
            if (o->loose == 0) {
                float gap = fabsf(o->o - c->g.o) - 1.03f - kd->hw;
                if (gap < 0.55f && c->vx - o->v > 9) c->near++;
                else if (o->v > 0) c->over++;
            }
        }
        if (d > 5) o->passed = 0;
        if (fabsf(o->z - c->z) > 1.4f) continue;
        touch(c, o, o->x, o->y, o->head, kd->hl, kd->hw, kd->mass);
        if (kd->tail < 0) {
            float tx, ty;
            trailer_at(o, &tx, &ty);
            touch(c, o, tx, ty, o->trailer, KIND[TRAILER].hl, KIND[TRAILER].hw, KIND[TRAILER].mass);
        }
    }
}

// ---------------------------------------------------------------- the car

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

    // --- the driver's hands. Both pedals at speed are the handbrake: it locks
    // the back wheels, and the helpers stand back until the slide is over.
    float mu = grip(c, W[0].surface);
    float gas_in = in->gas, brake_in = in->brake, both = fminf(gas_in, brake_in);
    c->hand += clampf((both > 0.5f && speed > 5 ? 1 : 0) - c->hand, -8 * dt, 10 * dt);
    if (both > 0.5f) brake_in = 0, gas_in = speed > 5 ? 0 : gas_in;
    c->loose = c->hand > 0.5f ? 1 : fmaxf(0, c->loose - dt * 0.7f);
    float beta = speed > 4 ? atan2f(c->vy, fmaxf(fabsf(c->vx), 2)) : 0, L = FRONT + REAR;
    // The thumb does not turn the wheels, it asks for a bend: full to one side
    // is the tightest one the tyres can hold at this speed.
    float hand = clampf(in->steer, -1, 1), v = fmaxf(c->vx, 0);
    float most = fminf(mu * G * 1.04f / (speed * speed + 4), 0.21f);
    float k = hand * most;
    // The help: on the road the car follows the road by itself, lines itself
    // up with it when the thumb rests, and shies from the edge. So the thumb
    // only says how far across the car goes, and how fast.
    if (c->aid > 0 && v > 2) {
        const Track *t = &w->t[c->g.i];
        float off = turned(c->head + beta - t->head);
        float on = c->aid * smooth(3, 9, v) * smooth(1.0f, 0.55f, fabsf(off)) * (1 - c->loose) * smooth(w->half + 7, w->half + 2, fabsf(c->g.o));
        if (on > 0) {
            float road = 0;
            for (int q = 0; q < 4; q++) road += 0.25f * w->t[(c->g.i + (int)(v * (0.08f + 0.10f * q) / w->ds)) % w->n].curv;
            float o = c->g.o + sinf(off) * v * 0.45f, over = fabsf(o) - (w->half - 1.75f);
            float back = over > 0 ? fminf(over, 2.5f) * 1.5f / fmaxf(v * v * 0.40f, 30) * (o > 0 ? -1 : 1) : 0;
            float line = -off / (fmaxf(v, 8) * 0.62f) * (1 - 0.55f * fabsf(hand));
            k += on * (road * 0.92f + line + back * (1 - 0.5f * fabsf(hand)));
        }
        // too fast for the bend that comes: it lifts, and brakes a little, late.
        // Who does not brake in time still goes wide.
        float limit = 1e9f, g = mu * G;
        for (int q = 0; q < 70; q += 2) {
            const Track *u = &w->t[(c->g.i + q) % w->n];
            float top2 = g * 0.90f / (fabsf(u->curv) + 1e-4f);
            limit = fminf(limit, top2 + 2 * g * 0.70f * fmaxf(0, q * w->ds - v * 0.10f));
        }
        float fast = v - sqrtf(limit);
        // something in the way that the car will not miss: it brakes, as new
        // cars do, when there is hardly room left to do it
        for (int q = 0; q < N_TRAFFIC; q++) {
            const Other *o = &c->other[q];
            if (!o->mark) continue;
            float d = o->s - c->g.s, vo = o->loose > 0 ? 0 : o->v;
            if (d < 0) d += w->n * w->ds;
            float gap = d - 2.2f - (vo < 0 ? KIND[o->kind].hl : behind(o)), close = v - vo;
            if (gap > 160 || gap < -2 || close < 2) continue;
            float in_t = fminf(gap / close, 1.2f), side = c->g.o + sinf(off) * v * in_t + 0.5f * hand * most * v * v * in_t * in_t;
            if (fabsf(o->o - side) > 1.0f + KIND[o->kind].hw || fabsf(o->o - c->g.o) > 3.4f) continue;
            float need = close * close / (2 * fmaxf(gap - 1.5f, 0.5f));
            if (need > (c->aid > 0.75f ? 0.55f : 0.85f) * g && c->aid > 0.25f) gas_in = 0, brake_in = fmaxf(brake_in, clampf(need / g, 0.5f, c->aid > 0.75f ? 1 : 0.75f));
        }
        if (fast > 0 && c->aid > 0.75f && c->loose < 0.3f && fabsf(c->g.o) < w->half + 3) {
            gas_in *= 1 - smooth(0, 2.0f, fast);
            brake_in = fmaxf(brake_in, clampf((fast - 0.5f) * 0.18f, 0, 0.62f));
        }
    }
    k = clampf(k, -most, most);
    // From the bend asked for to the angle of the wheels: geometry, the slip
    // the tyres need for it, and a correction by how the car really turns.
    float use = clampf(fabsf(k) * speed * speed / (mu * G + 0.1f), 0, 0.985f);
    float slip = tanf(asinf(use) / 1.35f) / 2.32f * (SLIP_F - SLIP_R * 0.80f);
    float want = atanf(k * L) + (k > 0 ? slip : -slip);
    if (v > 4) want += clampf((k * v - c->r) * 0.115f, -0.12f, 0.12f) * (1 - 0.7f * c->loose);
    // a slide is caught by turning the wheels to where the car is going
    if (c->vx > 4) want += clampf(beta * 0.72f - c->r * 0.030f * smooth(0.10f, 0.35f, fabsf(beta)), -0.45f, 0.45f) * smooth(0.05f, 0.16f, fabsf(beta));
    float lock = clampf(atanf(L * mu * G * 1.05f / (speed * speed + 9)) + SLIP_F * 1.0f, 0, 0.56f) + 0.5f * fabsf(beta);
    want = clampf(want, -fminf(lock, 0.62f), fminf(lock, 0.62f));
    c->steer += clampf(want - c->steer, -5.0f * dt, 5.0f * dt);
    c->throttle += clampf(gas_in - c->throttle, -9 * dt, 5.5f * dt);
    c->brake += clampf(brake_in - c->brake, -14 * dt, 7 * dt);

    // --- engine and gears
    float wr = (W[2].w + W[3].w) * 0.5f, gas = c->throttle, stop = c->brake;
    if (c->gear > 0 && in->brake > 0.3f && in->gas < 0.1f && c->vx < 0.6f && speed < 1) c->gear = 0;
    if (c->gear == 0 && (in->gas > 0.1f || in->brake < 0.1f)) c->gear = 1;
    if (c->gear == 0) gas = in->brake * 0.6f, stop = in->gas;
    float ratio = RATIO[c->gear] * FINAL;
    float free = fabsf(wr * ratio) * 9.549f;
    float target = fmaxf(free, IDLE + gas * 2600 * (1 - smooth(1500, 4500, free)));     // the clutch slips when it starts
    c->rpm += (target - c->rpm) * fminf(1, dt * 26);
    if (c->shift > 0) c->shift -= dt;
    else if (c->gear > 0 && down > 2) {
        float slip = fmaxf(W[2].sx, W[3].sx);
        if (c->gear < 6 && free > 7550 && slip < 1.6f && gas > 0.05f) c->gear++, c->shift = 0.13f, c->shifted = 1;
        else if (c->gear < 6 && gas < 0.3f && free > 5200 && stop < 0.1f) c->gear++, c->shift = 0.16f;
        else if (c->gear > 1) {
            float lower = free * RATIO[c->gear - 1] / RATIO[c->gear];
            if (lower < (gas > 0.6f ? 6500 : stop > 0.1f ? 5600 : 3900)) c->gear--, c->shift = 0.10f, c->shifted = -1;
        }
    }
    float power = 1 - 0.35f * c->damage;
    float drive = 0;
    if (c->shift <= 0) {
        drive = gas * 0.90f * torque(c->rpm) * power * ratio * 0.90f;
        if (free > REDLINE) drive = 0;
        drive -= (1 - gas) * (free > 1100 ? 42 + free * 0.010f : 0) * ratio * (c->gear ? 1 : -1) * (c->vx > 0.5f);
    }
    // traction control lets the rear step out a little, not spin up
    float over = fmaxf(fmaxf(W[2].sx, W[3].sx), 0.86f * fminf(W[2].slip, W[3].slip));
    if (drive > 0 && c->gear > 0) drive *= clampf(1.95f + 1.1f * c->loose - over, 0.05f, 1) * (1 - 0.7f * (1 - c->loose) * smooth(0.18f, 0.55f, fabsf(beta)));

    // --- the tyres
    float fx = 0, fy = 0, mz = 0;
    for (int k = 0; k < 4; k++) {
        Wheel *q = &W[k];
        float vx = c->vx - c->r * q->y, vy = c->vy + c->r * q->x;
        float a = k < 2 ? c->steer : 0, ca = cosf(a), sa = sinf(a);
        float lx = vx * ca + vy * sa, ly = -vx * sa + vy * ca;
        float den = fmaxf(fabsf(lx), 2.2f);
        float m = grip(c, q->surface) * (1.06f - 0.06f * q->load / 3500) * (1 - 0.08f * c->damage);
        float soft = q->surface == ASPHALT ? 1 + 0.35f * c->snow : 1.7f;       // loose ground: later, and softer
        float sx = (q->w * RADIUS - lx) / den / (SLIP_X * soft);
        float sy = -ly / den / ((k < 2 ? SLIP_F : SLIP_R) * soft);
        float s = sqrtf(sx * sx + sy * sy) + 1e-5f;
        // most grip at s = 1, then it slides with 85 % of it (Pacejka's curve)
        float f = m * q->load * sinf(1.35f * atanf(2.32f * s));
        float tx = f * sx / s, ty = f * sy / s;
        q->sx = fabsf(sx); q->sy = fabsf(sy); q->slip = s;
        // brakes: more in front; they let go before a wheel locks for long
        float bt = stop * BRAKE * (k < 2 ? 0.31f : 0.19f) * RADIUS * (sx < -1.25f && speed > 3 ? 0.25f : 1);
        if (k >= 2) bt += c->hand * 9500 * RADIUS;
        float dt_ = k >= 2 ? drive * 0.5f * (1 - c->hand) : 0;
        if (k >= 2) dt_ -= (W[k].w - W[5 - k].w) * 95;                         // the differential holds them together
        float roll = q->load * (q->surface == ASPHALT ? 0.012f : q->surface == SHOULDER ? 0.035f : 0.075f) * (1 + 1.2f * c->snow);
        float stiff = m * q->load * 3.1f / (SLIP_X * soft * den) * RADIUS * RADIUS;
        float inertia = WHEEL_I + (k >= 2 ? 0.11f * ratio * ratio * 0.5f * (c->shift <= 0) : 0);
        float nw = q->w + dt * (dt_ - tx * RADIUS) / (inertia + dt * stiff);
        float bw = dt * bt / (inertia + dt * stiff);
        nw = nw > bw ? nw - bw : nw < -bw ? nw + bw : 0;
        q->w = clampf(nw, -90, 330);
        q->turn = fmodf(q->turn + q->w * dt, 6.2831853f);
        tx -= roll * clampf(lx, -1, 1);
        float wx = tx * ca - ty * sa, wy = tx * sa + ty * ca;
        fx += wx; fy += wy;
        mz += q->x * wy - q->y * wx;
    }

    // --- the air, the hill, and a hand on the car's shoulder: stability
    // control brakes a turn that has got away from what the driver asks for
    fx -= DRAG * c->vx * fabsf(c->vx) + (c->damage > 0.6f ? 60 * c->vx * 0.1f : 0);
    fy -= DRAG * 2.0f * c->vy * fabsf(c->vy);
    if (down >= 2 && speed > 6) {
        float ref = clampf(c->vx * c->steer / (FRONT + REAR) / (1 + c->vx * c->vx * 0.0011f), -mu * G * 1.1f / speed, mu * G * 1.1f / speed);
        float extra = c->r - ref;
        if (fabsf(beta) > 0.10f && c->r * beta < 0)
            mz -= extra * YAW_I * (0.8f + 8.0f * smooth(0.10f, 0.45f, fabsf(beta))) * (1 + 0.8f * c->wet) * (1 - 0.88f * c->loose);
        mz -= c->r * YAW_I * 0.12f;
    }
    float gf = c->g.nx * ch + c->g.ny * sh, gl = -c->g.nx * sh + c->g.ny * ch;
    float hold = down / 4.0f;
    float ax = fx / MASS - G * gf * hold, ay = fy / MASS - G * gl * hold;
    c->ax += (fx / MASS - c->ax) * fminf(1, dt * 12);
    c->ay += (fy / MASS - c->ay) * fminf(1, dt * 12);

    // --- it moves
    float nvx = c->vx + dt * (ax + c->r * c->vy), nvy = c->vy + dt * (ay - c->r * c->vx);
    c->vx = nvx; c->vy = nvy;
    c->r += dt * mz / YAW_I;
    if (speed < 0.6f && in->gas < 0.05f && c->gear > 0) c->vx *= 0.97f, c->vy *= 0.97f, c->r *= 0.95f;
    c->x += dt * (c->vx * ch - c->vy * sh);
    c->y += dt * (c->vx * sh + c->vy * ch);
    c->head += dt * c->r;
    if (c->head > 3.14159265f) c->head -= 6.2831853f;
    if (c->head < -3.14159265f) c->head += 6.2831853f;

    // --- and its body on the springs
    float mp = fx * CG_H * (down > 0), mr = fy * CG_H * (down > 0);
    for (int k = 0; k < 4; k++) mp += W[k].load * W[k].x, mr += W[k].load * W[k].y;
    float vz0 = c->vz;
    c->vz += dt * ((load - DOWN * speed * speed) / MASS - G);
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
    if (down == 0) c->air += dt;
    else {
        if (c->air > 0.12f) c->land = fmaxf(c->land, -vz0);
        if (c->air > 0 && down >= 2) c->air = 0;
    }
}

void car_step(Car *c, const World *w, const Input *in, float dt) {
    c->hit = c->scrape = c->land = 0;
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
        if (k % 4 == 0) {
            walls(c, w);
            trees(c, w);
        }
    }
    traffic(c, w, dt);
}

// A driver for tests, and for the picture behind the menu.
void car_bot(const Car *c, const World *w, float skill, Input *in) {
    float v = fmaxf(c->vx, 0);
    float mu = grip(c, ASPHALT) * 0.80f * skill;
    float want = 82;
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
    in->steer = clampf(k / fminf(grip(c, ASPHALT) * G * 1.04f / (v * v + 4), 0.21f), -1, 1);
    in->gas = clampf((want - v) * 0.35f + 0.15f, 0, 1);
    in->brake = clampf((v - want) * 0.28f - 0.1f, 0, 1);
    if (in->brake > 0.05f) in->gas = 0;
}
