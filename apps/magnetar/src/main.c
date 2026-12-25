// MAGNETAR. A station falls towards a dead star, and its machines have taken
// it over. All that is iron obeys the magnet in your hand. See ../README.md.
//
//   magnetar -pak FILE            play
//   magnetar -pak FILE -shot F .. one picture (shots.sh)
//   magnetar -pak FILE -bot SECS  the machine plays, as a test (no screen)
//   magnetar -pak FILE -demo SECS the same on the screen, by itself: for measuring
#include "plat.h"
#include <time.h>
#include <unistd.h>

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static float T;
static int god;

// ---------------------------------------------------------------- what is kept

static struct { int best, reached, turn, loop; } rec = {0, 0, 0, 0};
static void rec_load(void) {
    FILE *f = fopen(plat_save(), "r");
    if (!f) return;
    if (fscanf(f, "%d %d %d %d", &rec.best, &rec.reached, &rec.turn, &rec.loop) < 3) rec.reached = 0;
    rec.reached = maxi(0, mini(rec.reached, 3)); rec.loop = maxi(0, mini(rec.loop, 99));
    fclose(f);
}
static void rec_save(void) {
    char tmp[300];
    snprintf(tmp, sizeof tmp, "%s.new", plat_save());
    FILE *f = fopen(tmp, "w");
    if (!f) return;
    fprintf(f, "%d %d %d %d\n", rec.best, rec.reached, rec.turn, rec.loop);
    if (fclose(f) == 0) rename(tmp, plat_save());
}

// ---------------------------------------------------------------- buttons

// Fingers that come down and go up again on the same button. Each is followed
// by itself: a thumb still resting on the glass must not hold up the others.
static struct { int down, up, id; float x0, y0, x, y; } tap_[10];
static void taps(const Input *in) {
    int seen[10] = {0};
    for (int k = 0; k < 10; k++) tap_[k].up = 0;
    for (int i = 0; i < in->n; i++) {
        const Finger *f = &in->f[i];
        int k = 0;
        while (k < 10 && !(tap_[k].down && tap_[k].id == f->id)) k++;
        if (k == 10) {
            for (k = 0; k < 10 && tap_[k].down; k++) {}
            if (k == 10) continue;
            tap_[k].down = 1; tap_[k].id = f->id; tap_[k].x0 = f->x; tap_[k].y0 = f->y;
        }
        tap_[k].x = f->x; tap_[k].y = f->y; seen[k] = 1;
    }
    for (int k = 0; k < 10; k++) if (tap_[k].down && !seen[k]) { tap_[k].down = 0; tap_[k].up = 1; }
}
static int in_(float px, float py, float x, float y, float w, float h) { return px >= x && py >= y && px <= x + w && py <= y + h; }
static int button(const char *s, float cx, float cy, float w, float h, float size, int strong) {
    float x = cx - w / 2, y = cy - h / 2; int on = 0, hit = 0;
    for (int k = 0; k < 10; k++) if (in_(tap_[k].x0, tap_[k].y0, x, y, w, h)) { on |= tap_[k].down; hit |= tap_[k].up && in_(tap_[k].x, tap_[k].y, x - 30, y - 30, w + 60, h + 60); }
    float bg[4] = {strong ? .08f : .03f, strong ? .34f : .07f, strong ? .62f : .11f, on ? .95f : strong ? .80f : .60f}, rim[4] = {.45f, .80f, 1, strong ? .95f : .45f}, t[4] = {.92f, .97f, 1, 1};
    ui_slant(x - 2, y - 2, w + 4, h + 4, 14, rim); float bk[4] = {.01f, .02f, .03f, 1}; ui_slant(x, y, w, h, 14, bk); ui_slant(x, y, w, h, 14, bg);
    ui_text(cx + 7, cy + size * .33f, s, 0, size, t, 1);
    if (hit) plat_fx("ui", .6f, 0);
    return hit;
}

static const float ICE[4] = {.90f, .96f, 1, 1}, SOFT[4] = {.62f, .80f, .94f, .9f}, GOLD[4] = {1, .74f, .34f, 1};

// ---------------------------------------------------------------- pictures

static float g_fade;
static void finish(float dt) {
    Post p = {.hurt = G.hurt, .flash = G.flash, .glow = 1.0f, .time = fmodf(T, 7) + 1};
    g_fade = maxf(0, g_fade - dt * 1.3f); p.fade = g_fade;
    fx_waves(p.wave);
    p.more[0] = G.slow; p.more[1] = clampf(G.shake - .8f, 0, 1) * .5f + (G.surge > 0 ? .06f : 0) + clampf(G.hurt - .5f, 0, 1) * .4f;
    if (G.state == ST_DEAD) p.fade = maxf(p.fade, smooth(1.2f, 2.6f, G.st) * .72f);
    r_end(&p);
}
static void ppm(const char *name, int w, int h) {
    r_finish();
    int st;
    const uint8_t *px = r_pixels(&st);
    FILE *f = fopen(name, "wb");
    if (!f || !px) return;
    fprintf(f, "P6\n%d %d\n255\n", w, h);
    static uint8_t row[1334 * 3];
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < w; x++) for (int c = 0; c < 3; c++) row[x * 3 + c] = px[y * st + x * 4 + 2 - c];
        fwrite(row, 3, w, f);
    }
    fclose(f);
}

// ---------------------------------------------------------------- the machine plays

static struct {
    int num, seed, noui, foes[F_KINDS], shard, boom, surge, dark, title, held, loop, human, bench;
    float x, z, yaw, pitch, bot, every, wait, demo, scale, after; const char *shot, *pak;
} opt = {.num = 0, .x = 1e9f, .yaw = 1e9f, .pak = "magnetar.pak"};

static void bot(Input *in) {
    memset(in, 0, sizeof *in);
    if (G.state != ST_PLAY) return;
    static float mag, side, sidet, rest;
    static uint32_t seed = 99; Rng r = {seed}; seed = rnd32(&r);
    v3 e = V(G.p.x, G.p.y + G.eye, G.p.z), goal = G.p; int go = 0, best = -1; float bd = 1e9f;
    for (int i = 0; i < NFOE; i++) if (foe[i].used && foe[i].dying <= 0) { float d = len(sub(foe_mid(&foe[i]), e)); if (!clear_(e, foe_mid(&foe[i]))) d += 20; if (d < bd) { bd = d; best = i; } }
    v3 look = mad(e, yawdir(G.yaw), 5);
    int threat = 0;
    for (int i = 0; i < NOBJ; i++) if (ob[i].used) { float d = len(sub(ob[i].p, e)); if (ob[i].st == OS_SHOT && d < 6) threat++; if (ob[i].kind == O_MINE && ob[i].st == OS_FREE && ob[i].from >= 0 && d < 7) { look = ob[i].p; best = -2; threat += d < 3.5f; } }
    if (best >= 0) { look = foe_mid(&foe[best]); if (foe[best].kind == F_BOSS) look = add(look, V(0, -.05f, 0)); }
    if (best != -1) { sidet -= 1 / 30.f; if (sidet <= 0) { sidet = rndr(&r, .6f, 1.8f); side = rndf(&r) < .5f ? -1 : 1; } in->kx = side; in->ky = bd > 9 ? -1 : bd < 4 ? 1 : 0; if (rndf(&r) < .006f) in->dash = 1; }
    else {                                                   // on to the door, or the middle of the next hall
        if (G.cleared) { const Door *d = &D[G.room * 2]; goal = V(d->x, 0, d->z); go = 1; if (G.zone == G.room * 2 + 1 || len(V(goal.x - G.p.x, 0, goal.z - G.p.z)) < .8f) goal = V(d->x + (d->alongx ? 0 : -4), 0, d->z + (d->alongx ? -4 : 0)); }
        else if (G.wave < 0) { const Door *d = &D[G.room * 2 - 1]; goal = V(d->x, 0, d->z); float dx = G.p.x - d->x, dz = G.p.z - d->z; go = 1;
            const Zone *z = &Z[G.room * 2 - 1];              // round the bends of the way: along its pieces
            for (int k = z->nrect - 1; k > 0; k--) { const float *q = z->rect[k], *w = z->rect[k - 1]; if (!(G.p.x > q[0] && G.p.x < q[2] && G.p.z > q[1] && G.p.z < q[3]) && G.p.x > w[0] - 1 && G.p.x < w[2] + 1 && G.p.z > w[1] - 1 && G.p.z < w[3] + 1) { goal = V(clampf(G.p.x, q[0] + 1.75f, q[2] - 1.75f), 0, clampf(G.p.z, q[1] + 1.75f, q[3] - 1.75f)); break; } }
            if (dx * dx + dz * dz < 2.2f || G.zone == G.room * 2) goal = V(d->x + (d->alongx ? 0 : -5), 0, d->z + (d->alongx ? -5 : 0)); }
        if (go) {
            const Door *dd = &D[G.cleared ? G.room * 2 : maxi(G.room * 2 - 1, 0)]; if (Z[G.zone].room && len(V(dd->x - G.p.x, 0, dd->z - G.p.z)) > 1.6f) { flow_to(G.zone, goal); v3 f = flow_dir(G.zone, G.p); if (len(f) > .1f && len(V(goal.x - G.p.x, 0, goal.z - G.p.z)) > 1.5f) goal = add(G.p, mul(f, 3)); }
            look = V(goal.x, e.y, goal.z); in->ky = -1;
        }
    }
    static float ex, ey, lag;
    if (opt.human && best != -1) {                           // a thumb: late, and never quite where it should be
        lag += 1 / 30.f; ex += rndr(&r, -1, 1) * .030f - ex * .04f; ey += rndr(&r, -1, 1) * .020f - ey * .04f;
        v3 q = sub(look, e); float l = len(q); look = add(look, add(mul(g_right, ex * l), mul(g_up, ey * l)));
    }
    v3 d = sub(look, e);
    float dy = wrapa(atan2f(d.x, -d.z) - G.yaw), dp = atan2f(d.y, sqrtf(d.x * d.x + d.z * d.z)) - G.pitch;
    in->mx = clampf(dy / .0036f * .35f, -70, 70); in->my = clampf(-dp / .0032f * .35f, -50, 50);
    if (opt.human && best != -1) { in->mx = clampf(in->mx * .30f, -26, 26); in->my = clampf(in->my * .30f, -16, 16); if (fmodf(lag, 5) > 3.4f) in->kx = in->ky = 0; if (threat && rndf(&r) < .75f) threat = 0; }
    if (go && fabsf(dy) > .8f) in->ky = 0;
    // the magnet: when shells come, for armour, and now and then for what lies about
    v3 at; int rip = best >= 0 && bd < 10 && foe_rippable(&foe[best], G.p, &at);
    rest -= 1 / 30.f;
    if (mag > 0) { mag -= 1 / 30.f; in->mag = 1; if (G.held >= 6 || (G.held > 1 && !threat && !rip)) { mag = 0; rest = 1.2f; } }
    else if (rest <= 0 && G.energy > 40 && (threat > 1 || rip)) { mag = 2.2f; in->mag = 1; }
}

void test_do(const char *w) {
    if (!strcmp(w, "surge")) { G.surget = .01f; G.warned = 1; }
    if (!strcmp(w, "dark")) for (int i = 0; i < Z[G.zone].nlamp; i++) { Z[G.zone].lamp[i].hp = 0; Z[G.zone].lamp[i].flick = .5f; }
    if (!strcmp(w, "breach")) for (int i = 0; i < Z[G.zone].nwin; i++) if (i == Z[G.zone].nwin / 2) Z[G.zone].win[i].hp = 0;
    if (!strcmp(w, "god")) god = 1;
}

// How long the GPU takes, with parts left out: three places, a fixed size.
static int bench(void) {
    static const struct { int room; float x, z, yaw; int f[4]; const char *n; } S[4] = {{0, 0, -1.6f, 0, {2, 1, 0, 0}, "dock"}, {2, -4, -58.5f, -.4f, {2, 1, 1, 0}, "gallery"}, {3, -20, -84, -1, {0, 0, 0, 1}, "reactor"}, {2, -4, -58.5f, 1.6f, {0, 0, 0, 0}, "gallery, no windows"}};
    static const struct { int skip; const char *n; } K[] = {{0, "all"}, {4, "no lights"}, {8, "2 lights"}, {1, "no sprites"}, {5, "no sprites, no lights"}, {17, "no sprites, no things"}, {23, "empty"}};
    for (int s = 0; s < 4; s++) {
        Input in; memset(&in, 0, sizeof in);
        game_new(0, 0); game_room(S[s].room); if (S[s].room) { D[S[s].room * 2 - 1].locked = 1; G.wave = 0; } G.wavet = 1e9f;
        G.p = V(S[s].x, 0, S[s].z); G.yaw = S[s].yaw; G.zone = zone_at(G.p.x, G.p.z);
        for (int i = 0; i < 6; i++) game_step(1 / 30.f, &in);
        for (int k = 0, n = 0; k < 4; k++) for (int i = 0; i < S[s].f[k]; i++, n++) { v3 f = yawdir(G.yaw), r = V(-f.z, 0, f.x); Foe *q = foe_new(k, add(add(G.p, mul(f, 5 + n)), add(mul(r, n * 1.4f - 2), V(0, k == 0 ? 2 : k == 3 ? 3 : 1.05f, 0)))); if (q) q->born = 9; }
        G.time = 30;
        for (int k = 0; k < (int)(sizeof K / sizeof K[0]); k++) {
            g_skip = K[k].skip;
            double t = 0;
            for (int i = 0; i < 50; i++) { if (i == 10) { r_finish(); t = now(); } game_draw(); ui_hud(); Post p = {.glow = 1}; r_end(&p); }
            r_finish();
            fprintf(stderr, "%-20s %-22s %5.1f ms   %d triangles\n", S[s].n, K[k].n, (now() - t) * 1000 / 40, r_tris);
        }
    }
    return 0;
}

static int headless(int ow, int oh) {
    Input in;
    memset(&in, 0, sizeof in);
    game_new(opt.loop, 0);
    game_room(opt.num);
    if (opt.shot) {
        if (opt.num) { D[opt.num * 2 - 1].locked = 1; G.wave = 0; }
        G.wavet = 1e9f; G.bigt = G.msgt = 0; G.time = 20;
        if (opt.x < 1e8f) G.p = V(opt.x, 0, opt.z);
        if (opt.yaw < 1e8f) G.yaw = opt.yaw;
        G.pitch = opt.pitch; G.zone = zone_at(G.p.x, G.p.z);
        v3 f = yawdir(G.yaw), r = V(-f.z, 0, f.x);
        Cam c = {.p = V(G.p.x, G.eye, G.p.z), .yaw = G.yaw, .pitch = G.pitch, .fovy = .98f, .t = G.time};
        scene_begin(&c, 0); Post p0 = {.fade = 1}; r_end(&p0);     // sets the eye's axes
        for (int k = 0, n = 0; k < F_KINDS; k++) for (int i = 0; i < opt.foes[k]; i++, n++) {
            Foe *q = foe_new(k, add(add(G.p, mul(f, k == F_BOSS ? 7.5f : 4.2f + (n & 1) * 1.1f)), add(mul(r, (n & 1 ? 1 : -1) * (n + 1) / 2 * 1.9f), V(0, k == F_WASP ? 1.9f : k == F_BOSS ? 3 : 1.05f, 0))));
            if (q) { q->yaw = atan2f(-f.x, -f.z) + .35f * (n % 3 - 1); q->stun = 0; }
        }
        if (opt.dark) test_do("dark");
        if (opt.surge) test_do("surge");
        for (int i = 0; i < opt.shard; i++) { Obj *o = obj_new(i % 5 == 4 ? O_JUNK : O_SHARD, add(G.p, add(mul(f, gr(2, 6)), add(mul(r, gr(-2, 2)), V(0, gr(.3f, 1.5f), 0)))), V(0, 0, 0)); if (o) o->heat = .5f; }
        for (int i = 0; i < opt.held; i++) { Obj *o = obj_new(i % 3 ? O_SLUG : O_SHARD, add(add(G.p, V(0, 1.6f, 0)), f), V(0, 0, 0)); if (o) { o->st = OS_HELD; G.held++; } }
        for (float t = 0, b = 0; t < maxf(opt.wait, .7f); t += 1 / 30.f) {
            v3 p = G.p; float y = G.yaw, pi = G.pitch;
            in.mag = opt.held > 0; if (opt.boom && t >= maxf(opt.wait, .7f) - (opt.surge ? 0 : opt.after) && !b) { b = 1; fx_boom(add(G.p, add(mul(f, 5.5f), V(0, 1.3f, 0))), opt.boom * .5f, 1); }
            game_step(1 / 30.f, &in); G.p = p; G.yaw = y; G.pitch = pi; G.hull = 100; G.energy = 80; G.hurt = 0;
        }
        for (int i = 0; i < 3; i++) { game_draw(); if (!opt.noui) ui_hud(); T = 1; finish(9); }
        ppm(opt.shot, ow, oh);
        fprintf(stderr, "%d triangles, %d draws, exposure %.2f\n", r_tris, r_calls, g_exposure);
        return 0;
    }
    int k = 0, most = 0, deaths = 0; float next = opt.every, t0 = 0; int room = G.room;
    int hits[4] = {0};
    for (float t = 0; t < opt.bot; t += 1 / 30.f) {
        float was = G.hull;
        bot(&in);
        game_step(1 / 30.f, &in);
        if (was - G.hull > 2) hits[mini(G.room, 3)]++;
        if (G.room != room) { printf("%6.1f s: hall %d done after %.0f s, score %d, kills %d, returned %d, caught %d\n", t, room, t - t0, G.score, G.kills, G.returned, G.caught); room = G.room; t0 = t; }
        if (G.state == ST_DEAD && G.st > 2) { deaths++; printf("%6.1f s: dead in hall %d, wave %d, %d left\n", t, G.room, G.wave, G.left); int s = G.base; game_room(G.room); G.score = s; }
        if (G.state == ST_WON) { printf("%6.1f s: WON, score %d, kills %d, returned %d, caught %d, best combo %d\n", t, G.score, G.kills, G.returned, G.caught, G.maxcombo); break; }
        if (opt.every > 0 && t >= next) {
            char nm[64];
            next += opt.every;
            game_draw(); if (!opt.noui) ui_hud();
            T = t; finish(1 / 30.f);
            most = maxi(most, r_tris);
            snprintf(nm, sizeof nm, "bot_%03d.ppm", k++);
            if (opt.noui < 2) ppm(nm, ow, oh);
        }
    }
    printf("bot: hall %d wave %d, %d left, %d deaths, hits by hall %d %d %d %d, at %.1f %.1f, score %d\n", G.room, G.wave, G.left, deaths, hits[0], hits[1], hits[2], hits[3], G.p.x, G.p.z, G.score);
    for (int i = 0; i < NFOE; i++) if (foe[i].used) printf("  machine %d at %.1f %.1f %.1f hp %.0f aware %d stun %.1f, zone %d, %s, target %d off %.2f\n", foe[i].kind, foe[i].p.x, foe[i].p.y, foe[i].p.z, foe[i].hp, foe[i].aware, foe[i].stun, zone_at(foe[i].p.x, foe[i].p.z), clear_(V(G.p.x, G.p.y + G.eye, G.p.z), foe_mid(&foe[i])) ? "in sight" : "hidden", G.ttype, G.lockt);
    for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].kind == O_MINE) printf("  mine at %.1f %.1f %.1f state %d from %d hp %.0f, zone %d\n", ob[i].p.x, ob[i].p.y, ob[i].p.z, ob[i].st, ob[i].from, ob[i].hp, zone_at(ob[i].p.x, ob[i].p.z));
    if (most) printf("at most %d triangles in a frame\n", most);
    return 0;
}

int main(int argc, char **argv) {
    int turns = 0;
    opt.scale = 1; opt.after = .28f;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i], *b = i + 1 < argc ? argv[i + 1] : "";
#define OPT(n) (!strcmp(a, n) && ++i)
        if (OPT("-n")) opt.num = atoi(b); else if (OPT("-s")) opt.seed = atoi(b); else if (OPT("-at")) sscanf(b, "%f,%f", &opt.x, &opt.z); else if (OPT("-loop")) opt.loop = atoi(b);
        else if (OPT("-yaw")) opt.yaw = atof(b) * .0174533f; else if (OPT("-pitch")) opt.pitch = atof(b) * .0174533f; else if (OPT("-shot")) opt.shot = b;
        else if (OPT("-turn")) turns = atoi(b); else if (OPT("-scale")) opt.scale = atof(b); else if (OPT("-pak")) opt.pak = b;
        else if (OPT("-foes")) sscanf(b, "%d,%d,%d,%d", &opt.foes[0], &opt.foes[1], &opt.foes[2], &opt.foes[3]); else if (OPT("-shards")) opt.shard = atoi(b); else if (OPT("-held")) opt.held = atoi(b); else if (OPT("-boom")) opt.boom = atoi(b); else if (OPT("-after")) opt.after = atof(b);
        else if (!strcmp(a, "-human")) opt.human = 1; else if (!strcmp(a, "-surge")) opt.surge = 1; else if (!strcmp(a, "-dark")) opt.dark = 1; else if (!strcmp(a, "-noui")) opt.noui++;
        else if (!strcmp(a, "-bench")) opt.bench = 1; else if (OPT("-bot")) opt.bot = atof(b); else if (OPT("-demo")) opt.demo = atof(b); else if (OPT("-every")) opt.every = atof(b); else if (OPT("-time")) opt.wait = atof(b);
        else { fprintf(stderr, "magnetar: what is %s?\n", a); return 1; }
    }
    if (pak_open(opt.pak)) { fprintf(stderr, "magnetar: cannot read %s\n", opt.pak); return 1; }
    int none = opt.shot || opt.bot > 0 || opt.bench, ow = turns ? 750 : 1334, oh = turns ? 1334 : 750;
    if (!none) {
        plat_alone = opt.demo > 0;
        rec_load();
        turns = turns ? turns : rec.turn ? 3 : 1;
        if (plat_init(&ow, &oh, &turns) < 0) return 1;
        r_target(plat_target());
    }
    double t0 = now();
    if (r_init(ow, oh, turns, opt.scale)) return 2;
    if (level_load() || scene_load()) { fprintf(stderr, "magnetar: the pack is not complete\n"); return 1; }
    ui_load(); game_load();
    fprintf(stderr, "magnetar: %s, ready in %.2f s\n", r_device(), now() - t0);
    G.r.s = opt.seed ? (uint32_t)opt.seed : (uint32_t)time(NULL) | 1;
    if (opt.bench) return bench();
    if (none) return headless(ow, oh);

    if (opt.demo > 0) rec.reached = opt.num;
    int start = rec.reached, score_sent = -1;
    double last = now();
    char line[96];
    G.state = ST_TITLE; G.best = rec.best; G.zone = 4; g_fade = 1;
    level_reset();
    while (!plat_done()) {
        Input in;
        memset(&in, 0, sizeof in);
        plat_poll(&in);
        {                                                    // the music goes by what is up
            static int mood = -1; int now_ = 0;
            if (G.state != ST_TITLE) { for (int i = 0; i < NFOE; i++) if (foe[i].used) now_ = foe[i].kind == F_BOSS ? 2 : maxi(now_, 1); if (G.nqueue) now_ = maxi(now_, 1); if (G.wave > 0 && !G.cleared && G.end <= 0) now_ = maxi(now_, 1); }
            static float since; since += 1;
            if (now_ != mood && (now_ > mood || since > 60)) { static const char *M[3] = {"music station", "music fight", "music atlas"}; mood = now_; since = 0; plat_event(M[mood]); }
        }
        if (opt.demo > 0) { if (T > opt.demo) break; if (G.state == ST_PLAY) bot(&in); else { in.n = 0; in.enter = G.st > 1.5f; } }
        double t = now();
        float dt = clampf((float)(t - last), .001f, .05f);
        last = t;
        if (plat_paused()) { if (G.state == ST_PLAY) { G.state = ST_PAUSE; G.st = 0; plat_loop(1, "hum", 0, 0); plat_loop(2, "ray", 0, 0); } usleep(60000); continue; }
        T += dt;
        taps(&in);
        if (god) G.hull = 100;
        if (G.state == ST_TITLE) {
            G.st += dt; G.real += dt; G.time += dt;
            // the gallery, and the star behind it
            float a = T * .045f;
            G.p = V(-7.0f + 8.5f * sinf(a), 0, -61.2f + 1.2f * cosf(a * 1.7f)); G.yaw = -.42f + .30f * sinf(a * 1.3f + 1); G.pitch = .06f + .03f * sinf(a * 2); G.eye = 1.75f; G.zone = 4;
            G.pulse = .10f + .9f * powf(.5f + .5f * sinf(T * .55f), 10); Z[4].k[2] = .80f + 1.05f * G.pulse; level_step(dt, G.pulse, G.p); fx_step(dt, dt);
            game_draw();
            char b[64];
            float veil[4] = {0, .01f, .02f, .34f};
            ui_rect(0, 0, SW, 214, veil); ui_rect(0, SH - 224, SW, 224, veil);
            ui_text(SW / 2, 128, "MAGNETAR", 1, 142, ICE, 1);
            ui_text(SW / 2, 182, "EVERYTHING IRON OBEYS YOU", 0, 32, SOFT, 1);
            static const char *HN[4] = {"DOCKING BAY", "ASSEMBLY", "OBSERVATORY", "REACTOR"};
            snprintf(b, sizeof b, rec.loop ? "%s  /  ORBIT %d" : "%s", HN[start], rec.loop + 1); ui_text(SW / 2, SH - 176, b, 0, 34, SOFT, 1);
            if (start > 0 && button("<", SW / 2 - 310, SH - 186, 78, 60, 38, 0)) start--;
            if (start < rec.reached && button(">", SW / 2 + 310, SH - 186, 78, 60, 38, 0)) start++;
            if (rec.best) { snprintf(b, sizeof b, "BEST %d", rec.best); ui_text(SW - 36, 60, b, 0, 34, GOLD, 2); }
            if (button("TURN", SW - 112, SH - 60, 150, 64, 30, 0)) { rec.turn ^= 1; rec_save(); r_turn(rec.turn ? 3 : 1); plat_turned(rec.turn ? 3 : 1); }
            int go = button("START", SW / 2, SH - 86, 400, 96, 54, 1) || in.enter, leave = button("LEAVE", 112, SH - 60, 150, 64, 30, 0);
            finish(dt);
            if (leave) break;
            if (go) { game_new(rec.loop, 0); if (start) game_room(start); g_fade = 1; score_sent = -1; snprintf(line, sizeof line, "level %d", start + 1); plat_event(line); }
        } else {
            int was = G.room;
            if (G.state != ST_PAUSE) game_step(dt, &in);
            else G.st += dt;
            game_draw();
            char b[64];
            if (G.state == ST_PLAY) ui_hud();
            float veil[4] = {0, .01f, .02f, .62f};
            if (G.state == ST_PAUSE) {
                plat_loop(1, "hum", 0, 0); plat_loop(2, "ray", 0, 0);
                ui_rect(0, 0, SW, SH, veil); ui_text(SW / 2, 230, "PAUSED", 1, 100, ICE, 1);
                int on = button("GO ON", SW / 2, 370, 420, 96, 48, 1) || in.enter || (in.esc && G.st > .2f), end = button("TITLE", SW / 2, 500, 420, 80, 38, 0);
                if (on) { G.state = ST_PLAY; G.st = 0; for (int i = 0; i < 8; i++) G.touch[i].role = 0; }
                if (end) { fx_clear(); foes_clear(); level_reset(); G.state = ST_TITLE; G.st = 0; g_fade = 1; start = rec.reached; }
            } else if (G.state == ST_DEAD && G.st > 1.2f) {
                float a[4] = {1, .30f, .16f, clampf(G.st - 1.2f, 0, 1)};
                ui_text(SW / 2, 250, "HULL LOST", 1, 110, a, 1); snprintf(b, sizeof b, "SCORE %d", G.score); ui_text(SW / 2, 316, b, 0, 40, SOFT, 1);
                if (G.score > rec.best) { rec.best = G.best = G.score; rec_save(); }
                if (G.st > 1.6f) {
                    if (button("TRY THIS HALL AGAIN", SW / 2, 430, 520, 96, 44, 1) || in.enter) { int s = G.base; game_room(G.room); G.score = s; g_fade = .8f; }
                    else if (button("TITLE", SW / 2, 555, 420, 80, 38, 0)) { fx_clear(); foes_clear(); level_reset(); G.state = ST_TITLE; G.st = 0; g_fade = 1; start = rec.reached; }
                }
            } else if (G.state == ST_WON) {
                ui_rect(0, 0, SW, SH, veil); ui_text(SW / 2, 170, "HALCYON IS YOURS", 1, 96, ICE, 1);
                const char *L[4] = {"SCORE", "MACHINES", "THROWN BACK", "SHELLS CAUGHT"}; int v[4] = {G.score, G.kills, G.returned, G.caught};
                for (int i = 0; i < 4; i++) { ui_text(SW / 2 - 30, 260 + i * 50, L[i], 0, 36, SOFT, 2); snprintf(b, sizeof b, "%d", v[i]); ui_text(SW / 2 + 30, 260 + i * 50, b, 0, 40, i ? ICE : GOLD, 0); }
                if (G.score > rec.best) { rec.best = G.best = G.score; rec_save(); }
                if (G.st < .1f) { rec.loop = maxi(rec.loop, G.loop + 1); rec.reached = 0; rec_save(); }
                ui_text(SW / 2, 490, "ANOTHER STATION CALLS. ITS MACHINES ARE FASTER.", 0, 30, SOFT, 1);
                if (button("NEXT ORBIT", SW / 2, 580, 460, 96, 48, 1) || in.enter) { game_new(G.loop + 1, G.score); g_fade = 1; }
            }
            finish(dt);
            if (G.room != was) { if (G.loop >= rec.loop && G.room > rec.reached) { rec.reached = G.room; rec_save(); } snprintf(line, sizeof line, "level %d", G.room + 1); plat_event(line); }
            if (G.score != score_sent) { score_sent = G.score; snprintf(line, sizeof line, "score %d", G.score); plat_event(line); }
        }
        int st; const uint8_t *px = r_pixels(&st);
        if (px) plat_show(px, st);
    }
    r_finish();
    plat_event("bye");
    return 0;
}
