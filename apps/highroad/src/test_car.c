// test_car PAK: the car alone, without pictures: what it can do, whether a
// driver gets round the track, and that nothing blows up.
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "car.h"

#define AIDS 2
static const float AID[] = {0.10f, 0.32f, 0.90f}, SLACK[] = {1.45f, 1.45f, 1.50f}, HEAT[] = {0.60f, 0.40f, 0.15f};       // main.py: PRO, NORMAL, EASY
#define SET_AID(c, a) ((c).aid = AID[a])
// the clock, as main.py runs it
static const float PAR[8] = {18, 17, 21, 16, 24, 21, 20, 23};
static float slack(int aid, int lap) { return fmaxf(0.6f, SLACK[aid] * powf(0.85f, lap)); }

#define KEEP 12                // so many saved seconds count
#define COST 3                 // seconds a big crash costs
#define PATIENCE 3             // big crashes until they swap seats

static World w;

static Car fresh_car(int station, int traffic) {
    Car c;
    memset(&c, 0, sizeof c);
    car_place(&c, &w, station);
    if (traffic) traffic_place(&c, &w);
    else for (int k = 0; k < N_TRAFFIC; k++) c.other[k].s = -1000, c.other[k].loose = 1, c.other[k].x = c.other[k].y = -1e4f;
    return c;
}

// hold the heading, as a hand on the wheel would
#define HOLD (in.steer = clampf(-c.head * 6 - (c.y - 1500) * 0.03f - c.r * 0.5f, -1, 1))
static int spins;
#define WHILE(c_) for (spins = 0; (c_) && spins < 6000; spins++)

// A person with a phone, not a racing driver: sees where the road goes a
// second ahead, a fifth of a second late; steers with a thumb that is not
// exact; brakes when the sign says so, and now and then does not look.
typedef struct { float u, late_u[32], late_v[32], gain, noise, dull; int at, sign; float since; unsigned seed; int new_; } Human;     // new_: a beginner: later, shakier, hardly ever brakes

static float hrnd(Human *h) {
    h->seed = h->seed * 1103515245u + 12345u;
    return ((h->seed >> 8) & 0xffff) / 65536.0f;
}

static void human(Human *h, const Car *c, Input *in, float dt) {
    float v = fmaxf(c->vx, 0), look = 7 + v * 0.95f, lane = -w.half * 0.5f;
    // round whatever is in the way, if the other lane is free
    int slow = 0, block = 0;
    for (int q = 0; q < N_TRAFFIC; q++) {
        const Other *o = &c->other[q];
        float L = w.n * w.ds, d = fmodf(o->s - c->g.s + 1.5f * L, L) - 0.5f * L;
        float vo = o->loose > 0 ? 0 : o->v, when = d / fmaxf(v - vo, 1);
        if (o->o < 0 && fabsf(o->o) < w.half && (fabsf(d) < 10 || (d > 0 && when < (h->new_ ? 1.3f : 2.2f)))) slow = 1;
        if (o->o > 0 && d > -10 && when < 2.6f) block = 1;
    }
    if (slow && !block) lane = w.half * 0.45f;
    const Track *t = &w.t[(c->g.i + (int)(look / w.ds)) % w.n];
    float dx = t->x - sinf(t->head) * lane - c->x, dy = t->y + cosf(t->head) * lane - c->y;
    float ch = cosf(c->head), sh = sinf(c->head);
    float a = atan2f(-dx * sh + dy * ch, fmaxf(dx * ch + dy * sh, 1));
    // the sign: the tightest of the next real bend, as main.c finds it
    float k = 0, far = 1e9f;
    for (int i = 4; i < 115; i++) {
        float q = w.t[(c->g.i + i) % w.n].curv;
        if (fabsf(q) > 1 / 125.0f) {
            k = q; far = i * w.ds;
            for (int j = i; j < i + 40; j++) { float z = w.t[(c->g.i + j) % w.n].curv; if (z * q > 0 && fabsf(z) > fabsf(k)) k = z; }
            break;
        }
    }
    float g = 30.0f * (1 - 0.10f * c->wet) * (1 - 0.18f * c->snow), ok = sqrtf(g / fmaxf(fabsf(k), 1e-4f));
    float need = fmaxf(0, v * v - ok * ok) / (2 * 22.0f);
    float here = sqrtf(g / fmaxf(fabsf(w.t[c->g.i].curv), 1e-4f));
    int sign = v <= ok * 1.02f || far > 1e8f ? 0 : need < far * 0.55f ? 1 : 2;
    if (v > here * 1.05f) sign = 2;
    if (sign != h->sign) { h->since += dt; if (h->since > 0.32f + h->dull) h->sign = sign, h->since = 0, h->dull = hrnd(h) < 0.12f ? 0.6f : 0; }
    else h->since = 0;
    // someone in front in this lane
    for (int q = 0; q < N_TRAFFIC; q++) {
        const Other *o = &c->other[q];
        float L = w.n * w.ds, d = fmodf(o->s - c->g.s + 1.5f * L, L) - 0.5f * L;
        if (d > 0 && d < 14 + v * 1.1f + (v - o->v) * (v - o->v) * 0.05f && fabsf(o->o - c->g.o) < 2.2f && fabsf(o->o - lane) < 2.4f && (o->loose > 0 ? 0 : o->v) < v) sign = h->sign = d < 12 + (v - (o->loose > 0 ? 0 : o->v)) * (v - (o->loose > 0 ? 0 : o->v)) * 0.065f ? 2 : 1;
    }
    int n = (int)((h->new_ ? 0.34f : 0.22f) / dt);
    h->late_u[h->at % 32] = a;
    float seen = h->late_u[(h->at + 32 - n) % 32];
    h->at++;
    float want = clampf(seen * h->gain + (hrnd(h) - 0.5f) * h->noise, -1, 1);
    if (fabsf(want) < 0.06f) want = 0;
    h->u += (want - h->u) * fminf(1, dt / 0.11f);
    in->steer = h->u;
    in->gas = h->sign == 0; in->brake = h->sign == 2;
    if (h->new_) in->gas = h->sign < 2 || h->dull > 0 || h->seed % 3, in->brake = !in->gas;
}

static void people(int aid) {
    const float dt_ = 1 / 37.0f;
    for (int wx = 0; wx < 6; wx++) {
        int new_ = wx >= 3;
        float km = 0, off = 0, time = 0; int crash = 0, what[8] = {0}, wreck = 0, reset = 0, kicks = 0, near = 0, air = 0; float slide = 0;
        for (int run = 0; run < 8; run++) {
            Car c = fresh_car(run * 350, 1);
            c.wet = wx % 3 == 1; c.snow = wx % 3 == 2;
            SET_AID(c, aid);
            c.heat = HEAT[aid];
            Human h = {.gain = 1.6f + 0.25f * run, .noise = (0.12f + 0.02f * (run % 4)) * (new_ ? 2.5f : 1), .new_ = new_, .seed = 77 + run * 991};
            float dt = 1 / 37.0f, stuck = 0, quiet = 0;
            for (float t = 0; t < 200; t += dt) {
                Input in = {0};
                human(&h, &c, &in, dt);
                car_step(&c, &w, &in, dt);
                km += fmaxf(c.vx, 0) * dt / 1000; time += dt; quiet -= dt;
                if (c.g.surface == GRASS) off += dt;
                if (c.hit > 3 && c.hit_what != HIT_BUSH && quiet < 0) crash++, what[c.hit_what]++, quiet = 1.5f;
                wreck += c.crashed; kicks += c.kick; near += c.near; air += c.air > 0; slide += c.drift ? dt : 0;
                stuck = fabsf(c.g.o) > 30 || c.vx < 1.2f ? stuck + dt : 0;
                if (stuck > 2.2f) { stuck = 0; reset++; car_place(&c, &w, c.g.i); memset(h.late_u, 0, sizeof h.late_u); h.u = 0; }
            }
        }
        printf("%s, help %d, %s: %.0f km at %.0f km/h; per 10 km: %.1f knocks, %.1f big crashes, %.1f times stuck, %.1f turbos, %.1f close calls; in the air %.1f %%, drifting %.0f %%, off the road %.0f %% (rail %d tree %d car %d wall %d)\n", new_ ? "beginner" : "person  ", aid,
            wx % 3 == 0 ? "dry " : wx % 3 == 1 ? "wet " : "snow", km, km / time * 3600, crash / km * 10, wreck / km * 10, reset / km * 10, kicks / km * 10, near / km * 10, air * dt_ / time * 100, slide / time * 100, off / time * 100, what[HIT_RAIL], what[HIT_TREE], what[HIT_CAR], what[HIT_WALL]);
    }
}

// How far they come before the clock runs out, the weather as in the game.
static void clocked(int aid, int new_) {
    static const char SKY[3][9] = {"......d.", "...ss...", ".rd..s.."};
    int reach[24], wrecked = 0, swaps = 0;
    float speed = 0, sec = 0;
    for (int run = 0; run < 24; run++) {
        Car c = fresh_car(2, 1);
        c.seed = 1000 + run * 7919;
        SET_AID(c, aid);
        Human h = {.gain = 1.6f + 0.12f * run, .noise = (0.12f + 0.02f * (run % 4)) * (new_ ? 2.5f : 1), .new_ = new_, .seed = 5 + run * 177};
        float left = 9 + PAR[0] * slack(aid, 0), dt = 1 / 37.0f, stuck = 0, hop = 0;
        int gate = 1, strikes = 0;
        while (left > 0 && gate < 60) {
            int lap = (gate - 1) / 8;
            c.heat = fminf(1, HEAT[aid] + 0.25f * lap);
            char k = SKY[lap > 2 ? 2 : lap][(gate - 1) % 8];
            c.wet += clampf((k == 'r' ? 1 : k == 'd' ? 0.75f : 0) - c.wet, -0.05f * dt, 0.1f * dt);
            c.snow += clampf((k == 's') - c.snow, -0.07f * dt, 0.08f * dt);
            Input in = {0};
            human(&h, &c, &in, dt);
            if (hop > 0) in.gas = 0;
            car_step(&c, &w, &in, dt);
            wrecked += c.crashed;
            if (c.crashed) strikes++, left = fmaxf(1, left - COST);
            hop -= dt;
            if (strikes >= PATIENCE && c.fly <= 0 && hop <= 0) strikes = 0, hop = 0.95f, c.she = !c.she, swaps++;
            left -= dt; sec += dt; speed += c.vx * dt;
            stuck = fabsf(c.g.o) > 30 || c.vx < 1.2f ? stuck + dt : 0;
            if (stuck > 2.6f) { stuck = 0; car_place(&c, &w, c.g.i); memset(h.late_u, 0, sizeof h.late_u); h.u = 0; }
            if (c.gate == gate % 8) {
                int l = lap + (gate % 8 == 0);
                left = fminf(left, KEEP) + PAR[gate % 8] * slack(aid, l);
                gate++;
            }
        }
        int q = run;
        for (; q > 0 && reach[q - 1] > gate - 1; q--) reach[q] = reach[q - 1];
        reach[q] = gate - 1;
    }
    printf("%s, %-6s: gates reached: worst quarter %d, half %d, best quarter %d, best %d; %.1f big crashes and %.1f swaps a game; %.0f km/h\n", new_ ? "beginner" : "person  ",
        aid == 0 ? "PRO" : aid == 1 ? "NORMAL" : "EASY", reach[6], reach[12], reach[18], reach[23], wrecked / 24.0f, swaps / 24.0f, speed / sec * 3.6f);
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc < 2 || world_open(&w, argv[1])) return 1;
    if (argc > 2 && !strcmp(argv[2], "people")) {
        int aid = argc > 3 ? atoi(argv[3]) : 1;
        if (argc > 4) clocked(aid, atoi(argv[4]));
        else people(aid);
        return 0;
    }
    // a flat, straight, endless place: the numbers from a car magazine
    World flat = w;
    static Track line[4000];
    for (int i = 0; i < 4000; i++) line[i] = (Track){200 + (i % 4000) * 2.0f, 1500, 50, 0, 0, 0, 0, 0};
    static float level[4000][2][BANKS];
    for (int i = 0; i < 4000 * 2 * BANKS; i++) ((float *)level)[i] = 50;
    flat.bank = level;
    flat.t = line; flat.n = 4000; flat.half = 60; flat.n_plants = 0; flat.gallery_n = 0;
    memset(flat.plant_first, 0, sizeof flat.plant_first);
    for (int wet = 0; wet < 3; wet++) {
        Car c;
        memset(&c, 0, sizeof c);
        c.wet = wet == 1; c.snow = wet == 2;
        car_place(&c, &flat, 10);
        for (int k = 0; k < N_TRAFFIC; k++) c.other[k].loose = 1, c.other[k].x = -1e4f;
        Input in = {0, 1, 0};
        float t100 = 0, t200 = 0, t = 0, dt = 1 / 60.0f;
        for (; t < 45; t += dt) {
            HOLD;
            car_step(&c, &flat, &in, dt);
            if (!t100 && c.vx > 27.78f) t100 = t;
            if (!t200 && c.vx > 55.56f) t200 = t;
        }
        float top = c.vx * 3.6f;
        WHILE (c.vx > 27.78f) in.gas = 0, in.brake = 0.3f, HOLD, car_step(&c, &flat, &in, dt);
        float x0 = c.x;
        in.brake = 1;
        WHILE (c.vx > 0.5f) HOLD, car_step(&c, &flat, &in, dt);
        float stop = c.x - x0, gmax = 0;
        printf("%s: 0-100 %.1f s, 0-200 %.1f s, top %.0f km/h, 100-0 in %.0f m\n", wet == 0 ? "dry " : wet == 1 ? "wet " : "snow", t100, t200, top, stop);
        (void)gmax;
        // a drift on an open field: in at 150 km/h, two seconds, out again
        car_place(&c, &flat, 10);
        in = (Input){0, 1, 0};
        WHILE (c.vx < 42) HOLD, car_step(&c, &flat, &in, dt);
        float slide = 0, held = 0, last = 0, v0 = c.vx, low = 99, h0 = c.head, turned_ = 0;
        int kicks = 0;
        for (t = 0; t < 5; t += dt) {
            in.steer = t < 2 ? 0.7f : 0;
            in.gas = 1; in.brake = t > 0.1f && t < 0.35f;
            car_step(&c, &flat, &in, dt);
            last = fabsf(atan2f(c.vy, c.vx)) * 57.3f;
            slide = fmaxf(slide, last); low = fminf(low, hypotf(c.vx, c.vy));
            if (last > 8) held += dt;
            kicks += c.kick; turned_ += c.r * dt;
        }
        (void)h0;
        printf("      drift: tail out %.0f deg for %.1f s, turned %.0f deg, %.0f -> %.0f (lowest) -> %.0f km/h, ends at %.0f deg, turbo %d\n",
               slide, held, turned_ * 57.3f, v0 * 3.6f, low * 3.6f, c.vx * 3.6f, last, kicks);
    }
    // into a tree-hard thing: does it go up, over, and come down on the road, going its way?
    for (int run = 0; run < 6; run++) {
        Car c = fresh_car(200 + run * 600, 1);
        Input in = {0};
        for (float t = 0; t < 6; t += 1 / 60.0f) car_bot(&c, &w, 0.9f, &in), car_step(&c, &w, &in, 1 / 60.0f);
        c.other[0] = (Other){.mark = 1, .kind = run % 2 ? TRUCK : HATCH, .s = c.g.s + 9, .o = c.g.o, .aim = c.g.o, .v = 0.5f};
        float v0 = c.vx, high = 0, t = 0, up = 0; int big = 0;
        for (; t < 4; t += 1 / 60.0f) {
            car_step(&c, &w, &in, 1 / 60.0f);
            big += c.crashed; high = fmaxf(high, c.z - c.g.z); if (c.fly > 0) up += 1 / 60.0f;
            if (big && c.fly <= 0) { t += 1 / 60.0f; break; }
        }
        for (float q = 0; q < 1; q += 1 / 60.0f) car_bot(&c, &w, 0.9f, &in), car_step(&c, &w, &in, 1 / 60.0f);
        printf("crash at %.0f km/h into a %s: %d, %.1f m up, %.1f s; a second later %.0f km/h, %.1f m from the middle, %.0f deg off the road's way\n", v0 * 3.6f,
               run % 2 ? "lorry" : "car", big, high, up, c.vx * 3.6f, c.g.o, (c.head - w.t[c.g.i].head) * 57.3f);
    }
    for (int run = 0; run < 5; run++) {
        float skill = (float[]){0.80f, 0.95f, 1.05f, 0.9f, 0.9f}[run];
        Car c = fresh_car(0, run != 1);
        c.wet = run == 3; c.snow = run == 4;
        float dt = 1 / 30.0f, t = 0, top = 0, dmg = 0, off = 0, air = 0;
        int hits = 0, gates = 0, near = 0, over = 0;
        float split[8] = {0};
        for (; t < 700 && gates < 9; t += dt) {
            Input in = {0};
            car_bot(&c, &w, skill, &in);
            car_step(&c, &w, &in, dt);
            if (isnan(c.x) || isnan(c.vx) || fabsf(c.vx) > 120) { printf("BLOWN UP at %.1f s\n", t); return 1; }
            if (c.gate >= 0) { if (gates < 9 && gates > 0) split[gates - 1] = t; gates++; }
            if (c.hit > 3) hits++;
            static float quiet; quiet -= dt;
            if (argc > 2 && quiet < 0 && (c.hit > 3 || (c.g.surface == GRASS) || fabsf(atan2f(c.vy, fmaxf(c.vx, 3))) > 0.5f)) quiet = 6, printf("   run %d t %.1f at %d: v %.0f o %.1f beta %.2f r %.2f curv %.4f hit %.1f(%d) air %.2f slips %.1f %.1f %.1f %.1f\n", run, t, c.g.i, c.vx * 3.6f, c.g.o, atan2f(c.vy, c.vx), c.r, w.t[c.g.i].curv, c.hit, c.hit_what, c.air, c.w[0].slip, c.w[1].slip, c.w[2].slip, c.w[3].slip);
            near += c.near; over += c.over;
            top = fmaxf(top, c.vx);
            if (c.g.surface == GRASS) off += dt;
            air = fmaxf(air, c.air);
            if (fabsf(c.g.o) > 25 || (c.vx < 1 && t > 5)) {
                static float stuck; stuck += dt;
                if (stuck > 3) { stuck = 0; printf("   (put back at %d after %.0f s: o %.1f v %.1f)\n", c.g.i, t, c.g.o, c.vx); car_place(&c, &w, c.g.i); }
            }
            dmg = c.damage;
        }
        printf("bot %.2f%s: %d gates in %.0f s, top %.0f km/h, %d hits, damage %.2f, off road %.1f s, longest jump %.2f s, passed %d, close %d\n   splits",
               skill, run == 3 ? " wet" : run == 4 ? " snow" : run == 1 ? " alone" : "", gates, t, top * 3.6f, hits, dmg, off, air, over, near);
        for (int k = 0; k < 8; k++) printf(" %.0f", split[k]);
        printf("\n");
    }
    return 0;
}
