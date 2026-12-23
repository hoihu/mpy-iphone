// test_car PAK: the car alone, without pictures: what it can do, whether a
// driver gets round the track, and that nothing blows up.
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "car.h"

#define AIDS 2
static const float AID[] = {0, 0.6f, 1};           // game_drive.py: PRO, NORMAL, EASY
#define SET_AID(c, a) ((c).aid = AID[a])
// the clock, as game_drive.py runs it
static const float PAR[8] = {24, 31, 27, 38, 30, 29, 31, 30}, SLACK[4] = {1.30f, 1.18f, 1.10f, 1.05f};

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
    // round something that stands or crawls, if the other lane is free
    int slow = 0, block = 0;
    for (int q = 0; q < N_TRAFFIC; q++) {
        const Other *o = &c->other[q];
        float L = w.n * w.ds, d = fmodf(o->s - c->g.s + 1.5f * L, L) - 0.5f * L;
        if (o->o < 0 && d > -9 && d < 40 && (o->loose > 0 || o->v < 16) && fabsf(o->o) < w.half) slow = 1;
        if (o->o > 0 && d > -5 && d < 60 + v * 5) block = 1;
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
    float g = 1.15f * 9.8f * (1 - 0.3f * c->wet) * (1 - 0.6f * c->snow), ok = sqrtf(g / fmaxf(fabsf(k), 1e-4f));
    float need = fmaxf(0, v * v - ok * ok) / (2 * g * 0.8f);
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
    for (int wx = 0; wx < 6; wx++) {
        int new_ = wx >= 3;
        float km = 0, off = 0, time = 0; int crash = 0, what[8] = {0}, wreck = 0, reset = 0;
        for (int run = 0; run < 12; run++) {
            Car c = fresh_car(run * 350, 1);
            c.wet = wx % 3 == 1; c.snow = wx % 3 == 2;
            SET_AID(c, aid);
            Human h = {.gain = 1.6f + 0.25f * run, .noise = (0.12f + 0.02f * (run % 4)) * (new_ ? 2.5f : 1), .new_ = new_, .seed = 77 + run * 991};
            float dt = 1 / 37.0f, stuck = 0, quiet = 0;
            for (float t = 0; t < 200; t += dt) {
                Input in = {0};
                human(&h, &c, &in, dt);
                car_step(&c, &w, &in, dt);
                km += fmaxf(c.vx, 0) * dt / 1000; time += dt; quiet -= dt;
                if (c.g.surface == GRASS) off += dt;
                if (c.hit > 3 && c.hit_what != HIT_BUSH && quiet < 0) crash++, what[c.hit_what]++, quiet = 1.5f;
                if (c.damage >= 1) wreck++, c.damage = 0;
                stuck = fabsf(c.g.o) > 30 || c.vx < 1.2f ? stuck + dt : 0;
                if (stuck > 2.2f) { stuck = 0; reset++; car_place(&c, &w, c.g.i); memset(h.late_u, 0, sizeof h.late_u); h.u = 0; }
            }
        }
        printf("%s, help %d, %s: %.0f km at %.0f km/h; per 10 km: %.1f crashes, %.1f times stuck, %.1f wrecks; off the road %.0f %% (rail %d tree %d car %d wall %d)\n", new_ ? "beginner" : "person  ", aid,
            wx % 3 == 0 ? "dry " : wx % 3 == 1 ? "wet " : "snow", km, km / time * 3600, crash / km * 10, reset / km * 10, wreck / km * 10, off / time * 100, what[HIT_RAIL], what[HIT_TREE], what[HIT_CAR], what[HIT_WALL]);
    }
}

// How far they come before the clock runs out, the weather as in the game.
static void clocked(int aid, int new_) {
    static const char SKY[3][9] = {"....rrd.", ".drsssrd", "rrss..dr"};
    int reach[24], wrecked = 0;
    float speed = 0, sec = 0;
    for (int run = 0; run < 24; run++) {
        Car c = fresh_car(2, 1);
        c.seed = 1000 + run * 7919;
        SET_AID(c, aid);
        Human h = {.gain = 1.6f + 0.12f * run, .noise = (0.12f + 0.02f * (run % 4)) * (new_ ? 2.5f : 1), .new_ = new_, .seed = 5 + run * 177};
        float left = 10 + PAR[0] * SLACK[0], dt = 1 / 37.0f, stuck = 0;
        int gate = 1;
        while (left > 0 && c.damage < 1 && gate < 40) {
            int lap = (gate - 1) / 8;
            char k = SKY[lap > 2 ? 2 : lap][(gate - 1) % 8];
            c.wet += clampf((k == 'r' ? 1 : k == 'd' ? 0.75f : 0) - c.wet, -0.05f * dt, 0.1f * dt);
            c.snow += clampf((k == 's') - c.snow, -0.07f * dt, 0.08f * dt);
            Input in = {0};
            human(&h, &c, &in, dt);
            car_step(&c, &w, &in, dt);
            left -= dt; sec += dt; speed += c.vx * dt;
            stuck = fabsf(c.g.o) > 30 || c.vx < 1.2f ? stuck + dt : 0;
            if (stuck > 2.6f) { stuck = 0; car_place(&c, &w, c.g.i); memset(h.late_u, 0, sizeof h.late_u); h.u = 0; }
            if (c.gate == gate % 8) {
                int l = lap + (gate % 8 == 0);
                left = fminf(left, 14) + PAR[gate % 8] * SLACK[l > 3 ? 3 : l];
                gate++;
                c.damage = fmaxf(0, c.damage - 0.12f);
            }
        }
        wrecked += c.damage >= 1;
        int q = run;
        for (; q > 0 && reach[q - 1] > gate - 1; q--) reach[q] = reach[q - 1];
        reach[q] = gate - 1;
    }
    printf("%s, %-6s: gates reached: worst quarter %d, half %d, best quarter %d, best %d; %d of 24 wrecked; %.0f km/h\n", new_ ? "beginner" : "person  ",
        aid == 0 ? "PRO" : aid == 1 ? "NORMAL" : "EASY", reach[6], reach[12], reach[18], reach[23], wrecked, speed / sec * 3.6f);
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc < 2 || world_open(&w, argv[1])) return 1;
    if (argc > 2 && !strcmp(argv[2], "people")) {
        for (int aid = 0; aid <= AIDS; aid++) people(aid);
        for (int aid = 0; aid <= AIDS; aid++) clocked(aid, 0), clocked(aid, 1);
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
        // round in circles at 70 km/h, all the steering it has
        in = (Input){0, 1, 0};
        WHILE (c.vx < 19.5f) HOLD, car_step(&c, &flat, &in, dt);
        in.steer = 1;
        float amax = 0, bmax = 0;
        for (t = 0; t < 5; t += dt) {
            in.gas = clampf((19.5f - c.vx) * 0.5f, 0, 1);
            car_step(&c, &flat, &in, dt);
            if (t > 2) amax += fabsf(c.ay) * dt / 3, bmax = fmaxf(bmax, fabsf(atan2f(c.vy, c.vx)));
        }
        (void)gmax;
        printf("%s: 0-100 %.1f s, 0-200 %.1f s, top %.0f km/h, 100-0 in %.0f m, corner %.2f g, body angle %.0f deg\n",
               wet == 0 ? "dry " : wet == 1 ? "wet " : "snow", t100, t200, top, stop, amax / 9.81f, bmax * 57.3f);
        // full throttle in second gear with the wheel turned: does it slide, and can it be held?
        in = (Input){0, 1, 0};
        car_place(&c, &flat, 10);
        in = (Input){0, 1, 0};
        for (t = 0; t < 2.4f; t += dt) HOLD, car_step(&c, &flat, &in, dt);
        float angle = 0; int spun = 0;
        for (t = 0; t < 4; t += dt) {
            in.steer = t < 1.2f ? 1 : t < 1.6f ? -0.6f : 0;
            car_step(&c, &flat, &in, dt);
            float b = fabsf(atan2f(c.vy, c.vx)) * 57.3f;
            angle = fmaxf(angle, b);
            if (b > 80) spun = 1;
        }
        // the handbrake on purpose: 90 km/h, turn in, pull it for half a second, then gas and a little lock the other way
        float slide = 0, held = 0;
        if (wet == 0) {
            car_place(&c, &flat, 10);
            in = (Input){0, 1, 0};
            WHILE (c.vx < 25) HOLD, car_step(&c, &flat, &in, dt);
            for (t = 0; t < 3.0f; t += dt) {
                in.steer = t < 0.7f ? 1 : t < 1.6f ? 0.2f : 0;
                in.gas = 1; in.brake = t > 0.2f && t < 0.7f;
                car_step(&c, &flat, &in, dt);
                float b = fabsf(atan2f(c.vy, c.vx)) * 57.3f;
                slide = fmaxf(slide, b);
                if (b > 12) held += dt;
            }
            printf("      handbrake: tail out %.0f deg, sliding for %.1f s, ends at %.0f deg and %.0f km/h\n", slide, held, fabsf(atan2f(c.vy, c.vx)) * 57.3f, c.vx * 3.6f);
        }
        printf("      power slide: up to %.0f deg, %s, ends at %.0f deg\n", angle, spun ? "SPUN" : "held", fabsf(atan2f(c.vy, c.vx)) * 57.3f);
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
