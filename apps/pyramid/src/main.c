// LOST PYRAMID. Stone guardians bar the way and want gold; a cat knows where
// things are hidden. Through to the daylight. See ../README.md.
//
//   pyramid -pak FILE            play
//   pyramid -pak FILE -shot F .. one picture (dev-shots.sh)
//   pyramid -pak FILE -bot SECS  the machine plays, as a test (no screen)
//   pyramid -pak FILE -demo SECS the same on the screen, by itself: for measuring
#include "plat.h"
#include <pthread.h>
#include <time.h>
#include <unistd.h>

static Level L;
static World W;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

// ---------------------------------------------------------------- building a pyramid, off the main thread

static volatile float progress;
static volatile int built;
static int b_num, b_threads = 2;
static uint32_t b_seed;
static World NW;
static Level NL;
static pthread_t b_thread;

static void *build(void *a) {
    (void)a;
    double t0 = now();
    level_make(&NL, b_num, b_seed);
    world_faces(&NW, &NL);
    world_bake(&NW, b_threads, &progress);
    world_mesh(&NW);
    world_visible(&NW, b_threads);
    fprintf(stderr, "pyramid: number %d, %d x %d cells, built in %.1f s\n", b_num, NL.n, NL.n, now() - t0);
    built = 1;
    return NULL;
}
static void build_start(int num, uint32_t seed) {
    b_num = num; b_seed = seed; progress = 0; built = 0;
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, 4 << 20);
    pthread_create(&b_thread, &at, build, NULL);
}
static void build_take(void) {                               // the new one becomes the one
    pthread_join(b_thread, NULL);
    r_finish();
    world_free(&W);
    memcpy(&L, &NL, sizeof L);
    W = NW;
    W.l = &L;
    memset(&NW, 0, sizeof NW);
    ui_map_make(&L);
    scene_level(&W);
}

// ---------------------------------------------------------------- what is kept

static struct { int best, reached, turn, out; } rec = {0, 1, 0, 0};      // best, reached: of version 1, kept for it; out: pyramids left by the sunny side
static void rec_load(void) {
    FILE *f = fopen(plat_save(), "r");
    if (!f) return;
    if (fscanf(f, "%d %d %d %d", &rec.best, &rec.reached, &rec.turn, &rec.out) < 2) rec.reached = 1;
    rec.reached = maxi(1, mini(rec.reached, 999));
    fclose(f);
}
static void rec_save(void) {
    char tmp[300];
    snprintf(tmp, sizeof tmp, "%s.new", plat_save());
    FILE *f = fopen(tmp, "w");
    if (!f) return;
    fprintf(f, "%d %d %d %d\n", rec.best, rec.reached, rec.turn, rec.out);
    if (fclose(f) == 0) rename(tmp, plat_save());
}

// ---------------------------------------------------------------- screens

static int pic[4] = {-1, -1, -1, -1};
static float T;

// Fingers that come down and go up again on the same button. Each is followed
// by itself: a thumb still resting on the glass must not hold up the others.
static struct { int down, up, id; float x0, y0, x, y, t; } tap_[10];     // t: when it came down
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
            tap_[k].down = 1; tap_[k].id = f->id; tap_[k].x0 = f->x; tap_[k].y0 = f->y; tap_[k].t = T;
        }
        tap_[k].x = f->x; tap_[k].y = f->y; seen[k] = 1;
    }
    for (int k = 0; k < 10; k++) if (tap_[k].down && !seen[k]) { tap_[k].down = 0; tap_[k].up = 1; }
}
static int in_(float px, float py, float x, float y, float w, float h) { return px >= x && py >= y && px <= x + w && py <= y + h; }
static int button(const char *s, float cx, float cy, float w, float h, float size, int strong) {
    float x = cx - w / 2, y = cy - h / 2;
    int on = 0, hit = 0;
    for (int k = 0; k < 10; k++) if (in_(tap_[k].x0, tap_[k].y0, x, y, w, h)) {
        on |= tap_[k].down;
        hit |= tap_[k].up && in_(tap_[k].x, tap_[k].y, x - 30, y - 30, w + 60, h + 60);
    }
    float bg[4] = {strong ? .52f : .10f, strong ? .25f : .07f, strong ? .06f : .05f, on ? .95f : strong ? .80f : .62f}, rim[4] = {1, .78f, .42f, .85f}, t[4] = {1, .92f, .74f, 1};
    float bk[4] = {.04f, .025f, .015f, 1};
    ui_rect(x - 2, y - 2, w + 4, h + 4, rim);
    ui_rect(x, y, w, h, bk);
    ui_rect(x, y, w, h, bg);
    ui_text(cx, cy + size * .34f, s, size > 45, size, t, 1);
    if (hit) plat_fx("tick", .6f, 0);
    return hit;
}

static void empty_frame(void) { Frame f; memset(&f, 0, sizeof f); r_begin(&f); }
static void finish(Post *p) { p->glow = .85f; p->time = fmodf(T, 7) + 1; r_end(p); }

static void backdrop(int k, float zoom, float dim) {
    float w[4] = {dim, dim, dim, 1}, z = .5f / zoom;
    if (pic[k] >= 0) ui_pic(pic[k], 0, 0, SW, SH, .5f - z, .5f - z, .5f + z, .5f + z, w);
}

static const float GOLDT[4] = {1, .84f, .50f, 1}, PALE[4] = {.98f, .93f, .82f, .95f}, SOFT[4] = {.90f, .82f, .68f, .85f};

// ---------------------------------------------------------------- the machine plays

static struct { float t, still, x, z; int calls, pets, petted, kind, led; float idle, halt, leadt, haltt; int halts, ends, was; } B;
static void bot(Input *in) {
    memset(in, 0, sizeof *in);
    if (G.state != ST_PLAY) return;
    int n = L.n, c = at(&L, cellof(G.p.x), cellof(G.p.z));
    v3 t;
    int go = B.kind = go_next(&t), goal = at(&L, cellof(t.x), cellof(t.z));
    B.t += 1 / 30.f;
    for (int i = 0; i < G.nbug; i++) if (!G.bug[i].got && go != GO_EXIT && G.away[at(&L, cellof(G.bug[i].p.x), cellof(G.bug[i].p.z))] >= 0 && G.away[at(&L, cellof(G.bug[i].p.x), cellof(G.bug[i].p.z))] < 4) { t = G.bug[i].p; goal = at(&L, cellof(t.x), cellof(t.z)); }
    int after = B.led && G.cat.with && (G.cat.state == CAT_LEAD || G.cat.state == CAT_FOLLOW) && go != GO_EXIT && G.act == A_NONE && !G.giving;
    if (after) { t = G.cat.p; t.y = 0; goal = at(&L, cellof(t.x), cellof(t.z)); }     // -led: wherever she goes
    if (after && go == GO_GOLD) {                            // ... but what gold you see beside the way, you take
        float best = 2.6f;
        for (int i = 0; i < L.ncoin + L.njar; i++) {
            if (i < L.ncoin ? L.coin[i].got : L.jar[i - L.ncoin].broken) continue;
            v3 p = i < L.ncoin ? L.coin[i].p : L.prop[L.jar[i - L.ncoin].prop].p, e = sub(p, G.p);
            e.y = 0;
            if (len(e) < best && sees(&L, G.p.x, G.p.z, p.x, p.z)) { best = len(e); t = p; t.y = 0; goal = at(&L, cellof(t.x), cellof(t.z)); after = 2; }
        }
    }
    int step = way(c, goal);
    v3 look = t;
    if (step >= 0 && step != goal) t = centre(step % n, step / n);
    v3 d = sub(t, G.p); d.y = 0;
    float far = len(d);
    for (int i = 0; i < L.nprop; i++) if (L.prop[i].r > 0) {     // things in the way: go round them
        int jar = 0;
        for (int k = 0; k < L.njar; k++) jar |= L.jar[k].prop == i;
        v3 e = sub(L.prop[i].p, G.p); e.y = 0;
        float l = len(e), rr = L.prop[i].kind == PK_SARCO ? 1.7f : L.prop[i].r + .45f;
        if (jar || l >= rr + .25f || dot(e, d) <= 0) continue;
        v3 s = cross(V(0, 1, 0), norm(e));
        if (dot(s, d) < 0) s = mul(s, -1);
        d = add(mul(s, 1.2f), mul(norm(e), l < rr ? -.6f : 0));
    }
    float run = 1;
    if (step == goal && far < .5f) {                         // there: turn to it, and tap
        run = 0;
        if (go == GO_GATE) look = gate_pos(&L.gate[gate_next()]);
        if (go == GO_SECRET) look = slab_pos();
        if (go == GO_CHEST) look = L.prop[L.secret.chest].p;
        d = sub(look, G.p);
        if (go == GO_EXIT) { d = V(0, 0, -1); run = 1; }
    }
    if (after == 1 && G.cat.state == CAT_FOLLOW) run = 0;
    if (after == 1 && len(sub(G.cat.p, G.p)) < 1.7f) run = 0;
    float dy = wrapa(atan2f(d.x, -d.z) - G.yaw);
    in->mx = clampf(dy / .0040f, -60, 60);
    if (fabsf(dy) > .5f) run *= .15f;
    if (G.act && !G.giving && fabsf(dy) < .2f && B.t > .5f) { in->act = 1; B.t = 0; }
    if (B.led) {
        B.idle = G.cat.with && G.cat.state == CAT_FOLLOW ? B.idle + 1 / 30.f : 0;
        if (B.idle > 4) { in->cat = 1; B.idle = 0; B.calls++; }
    } else if (G.cat.with && G.cat.state != CAT_PET && (int)G.time % 17 == 5 && B.t > .5f) { in->pet = 1; B.t = 0; B.pets++; }       // whatever she is doing
    if (!B.led && G.cat.with && G.cat.state == CAT_FOLLOW && (int)G.time % 12 == 0 && B.t > .5f) { in->cat = 1; B.t = 0; B.calls++; }
    B.still = hypotf(G.p.x - B.x, G.p.z - B.z) > .8f || run == 0 ? 0 : B.still + 1 / 30.f;
    if (B.still == 0) { B.x = G.p.x; B.z = G.p.z; }
    if (B.still > 3) { in->kx = (int)G.time & 2 ? 1 : -1; if (B.still > 4) B.still = 0; }       // caught on something
    in->ky = -run;
}

// ---------------------------------------------------------------- pictures into files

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

static struct {
    int num, seed, noui, map, trap, torch, at, led;
    int until;
    float x, z, yaw, pitch, bot, every, wait, sd, sh, sy, demo, face;
    const char *shot, *pak, *show, *cat;
} opt = {.trap = -1, .torch = -1, .x = -1, .z = -1, .yaw = 1e9f, .sd = 1.2f, .sh = 1.3f, .pak = "pyramid.pak"};

// for tests: before a guardian (1, 2), the secret door (3), the cat (4), the way out (5), a scarab (6)
void stand_before(int what) {
    const Secret *s = &L.secret;
    v3 o = V(DX[s->dir], 0, DZ[s->dir]);
    G.yaw = 0; G.v = V(0, 0, 0);
    if (what <= 2) { const Gate *g = &L.gate[2 - what]; G.p = add(centre(g->x, g->z + 1), V(-g->side * .25f, 0, .5f)); }
    if (what == 3) { G.p = mad(slab_pos(), o, 1.9f); G.yaw = atan2f(-o.x, o.z); }
    if (what == 4) G.p = V(L.cat.x, 0, L.cat.z + 2.0f);
    if (what == 5) G.p = add(L.door, V(0, 0, 5.2f));
    if (what == 6) { G.p = G.bug[0].p; G.bug[0].p = mad(G.p, yawdir(G.yaw), 1.8f); }
    G.safe = G.p;
}

static int headless(int ow, int oh) {
    double a = now();
    build_start(opt.num ? opt.num : 1, opt.seed);
    build_take();
    fprintf(stderr, "pyramid %d: %d x %d, built in %.2f s; %d faces, %d triangles, light map %d\n", L.number, L.n, L.n, now() - a, W.nf, W.ni / 3, W.lmh * 2);
    game_new(L.number, opt.seed);
    Input in;
    memset(&in, 0, sizeof in);
    if (opt.shot) {
        for (int i = 0; i < L.ntrap && opt.trap >= 0; i++) if (L.trap[i].kind == opt.trap) {     // stand before one of these
            Trap *q = &L.trap[i];
            v3 c = centre(q->x, q->z), r = q->axis ? V(0, 0, 1) : V(1, 0, 0);
            float d = opt.sd;
            G.p = mad(c, r, -d); G.yaw = atan2f(r.x, -r.z);
            if (q->t < 0 && opt.trap != T_SPIKES) q->t = 0;
            if (q->kind == T_BOULDER) { q->state = 1; G.p = mad(c, q->b, d); G.yaw = atan2f(-q->b.x, q->b.z); }
            G.hurtt = 99;
            break;
        }
        if (opt.at) stand_before(opt.at);
        if (opt.torch >= 0 && opt.torch < L.ntorch) {        // before a fire, a little to the side of it
            v3 f = L.torch[opt.torch].p, c = V((cellof(f.x) + .5f) * S, 0, (cellof(f.z) + .5f) * S), d = V(f.x - c.x, 0, f.z - c.z);
            d = len(d) < .3f ? V(1, 0, 0) : norm(d);
            G.p = add(mad(c, d, -.45f), mul(V(-d.z, 0, d.x), 1.1f)); G.yaw = atan2f(f.x - G.p.x, -(f.z - G.p.z)); G.hurtt = 99;
            opt.pitch = opt.pitch ? opt.pitch : .22f;
        }
        for (float t = 0; t < opt.wait; t += 1 / 30.f) game_step(1 / 30.f, &in);
        if (opt.x >= 0) { G.p = V(opt.x * S, 0, opt.z * S); G.v = V(0, 0, 0); }
        if (opt.yaw < 1e8f) G.yaw = opt.yaw;
        G.pitch = opt.pitch;
        if (opt.noui) G.time = maxf(G.time, 30);
        if (opt.map) { G.map = 1; G.mapt = 1; G.pin[0].x = 5.5f; G.pin[0].y = 9.5f; G.npin = 1; }
        if (opt.cat) {                                       // the cat alone, holding still: sit,move,gait,turn,nod,tail,leap,paw,low,yaw (at -sp's distance)
            CatPose *q = &G.cat.pose;
            float y = 2.4f;
            memset(q, 0, sizeof *q);
            sscanf(opt.cat, "%f,%f,%f,%f,%f,%f,%f,%f,%f,%f", &q->sit, &q->move, &q->gait, &q->turn, &q->nod, &q->tail, &q->leap, &q->paw, &q->low, &y);
            q->t = 1;
            G.cat.p = mad(G.p, yawdir(G.yaw), opt.sd); G.cat.yaw = y - G.yaw; G.cat.state = CAT_FOLLOW;
        }
        if (opt.face) {                                      // the cat's face, from as near as -sp says (and from the side)
            float a = G.cat.yaw + opt.face - 1, y = G.cat.p.y + .385f * CATS;
            v3 h = add(G.cat.p, V(.14f * sinf(G.cat.yaw), 0, .14f * cosf(G.cat.yaw)));
            G.p = add(h, V(sinf(a) * opt.sd, 0, cosf(a) * opt.sd)); G.yaw = -a; G.cat.pose.turn = 0; G.cat.pose.nod = opt.sh;
            G.eye = y + .12f; G.pitch = atan2f(-.12f, opt.sd) + opt.pitch; G.cat.pose.lids = opt.sy;
        }
        for (int i = 0; i < 2; i++) {
            game_draw();
            if (opt.show) {
                char nm[200];
                snprintf(nm, sizeof nm, "%s", opt.show);
                int c = 0, cnt = 1;
                for (char *q = nm; *q; q++) cnt += *q == ',';
                for (char *q = strtok(nm, ","); q; q = strtok(NULL, ","), c++) {
                    v3 p = add(add(G.p, mul(yawdir(G.yaw), opt.sd)), mul(g_right, (c - (cnt - 1) * .5f) * opt.sd * .62f));
                    p.y = opt.sh;
                    m4 m = m4mul(m4trans(p), m4roty(opt.sy - G.yaw));
                    float one[4] = {1, 1, 1, 1};
                    draw_mesh(mesh_id(q), &m, p, one, 1, 1, 0, strcmp(q, "gem") ? P_PROP : P_GEM);
                }
            }
            Post p = {.hurt = G.hurt, .flash = G.flash};
            T = 1;
            finish(&p);
        }
        ppm(opt.shot, ow, oh);
        fprintf(stderr, "%d triangles, %d draws, exposure %.2f\n", r_tris, r_calls, g_exposure);
        return 0;
    }
    int k = 0, most = 0, done = 0, from = opt.seed, to = maxi(opt.until, opt.seed);
    float next = maxf(opt.every, opt.wait);                  // -time: the first picture
    for (int s = from; s <= to; s++) {                       // one pyramid after the other
        if (s > from) { build_start(1, s); build_take(); game_new(1, s); }
        memset(&B, 0, sizeof B);
        B.led = opt.led;
        float t = 0, gate1 = 0, gate2 = 0, cat = 0;
        float far = 0, fast = 0, lost = 0, gone = 0, petd = 0;   // the cat: how far off, how fast, how long out of sight, and where she is petted
        for (; t < opt.bot && G.state != ST_WON; t += 1 / 30.f) {
            bot(&in);
            game_step(1 / 30.f, &in);
            if (!gate1 && L.gate[1].open > 0) gate1 = t;
            if (!gate2 && L.gate[0].open > 0) gate2 = t;
            if (!cat && G.cat.with) cat = t;
            if (G.cat.with) {
                v3 d = sub(G.cat.p, G.p); d.y = 0;
                far = maxf(far, len(d)); fast = maxf(fast, G.cat.speed);
                gone = len(d) > 2 && !sees(&L, G.p.x, G.p.z, G.cat.p.x, G.cat.p.z) ? gone + 1 / 30.f : 0;
                lost = maxf(lost, gone);
                if (G.cat.state == CAT_LEAD) {               // a halt: she stands for a third of a second and more
                    B.leadt += 1 / 30.f;
                    if (G.cat.speed < .3f) { B.halt += 1 / 30.f; B.haltt += 1 / 30.f; if (B.halt >= .33f && B.halt - 1 / 30.f < .33f) { B.halts++; } } else B.halt = 0;
                }
                if (B.was == CAT_LEAD && G.cat.state != CAT_LEAD && G.cat.state != CAT_PET) { B.ends++; if (G.cat.go == GO_GOLD || G.cat.state == CAT_FOLLOW) { B.halts++; } }
                B.was = G.cat.state;
                if (G.cat.state == CAT_PET && G.cat.t >= 0 && G.cat.t - 1 / 30.f < 0) { petd = maxf(petd, len(d)); B.petted++; }
            }
            if (opt.every > 0 && t >= next) {
                char nm[64];
                next += opt.every;
                v3 wp = G.p; float wy = G.yaw, wn = G.pitch;
                if (opt.face) {                              // -face ANGLE -sp DIST: beside the cat on her way
                    float a = G.cat.yaw + opt.face - 1;
                    G.p = add(G.cat.p, V(sinf(a) * opt.sd, .42f - G.eye, cosf(a) * opt.sd)); G.yaw = -a; G.pitch = -.06f;
                }
                game_draw();
                G.p = wp; G.yaw = wy; G.pitch = wn;
                Post p = {.hurt = G.hurt, .flash = G.flash};
                T = t;
                finish(&p);
                most = maxi(most, r_tris);
                snprintf(nm, sizeof nm, "bot_%03d.ppm", k++);
                if (!opt.noui) ppm(nm, ow, oh);              // -noui: only count
            }
        }
        done += G.state == ST_WON;
        printf("seed %d: the cat %.1f m off at most, out of sight for %.1f s, %.1f m/s; petted %d of %d times, from %.1f m\n", s, far, lost, fast, B.petted, B.pets, petd);
        if (opt.led) printf("seed %d: led for %.0f s, %d halts, %.0f s standing, called %d times\n", s, B.leadt, B.halts, B.haltt, B.calls);
        printf("seed %d: %s after %.0f s; guardians at %.0f and %.0f s, cat at %.0f s; gold %d found, %d left, %d jars, %d scarabs, secret %s%s", s, G.state == ST_WON ? "out" : "STUCK", t, gate1, gate2, cat, G.found, G.gold, G.jars, G.bugs, L.secret.taken ? "found" : "missed", G.state == ST_WON ? "\n" : "");
        if (G.state != ST_WON) printf(", at %.1f,%.1f wanting %d, purse %d, act %d\n", G.p.x / S, G.p.z / S, B.kind, G.gold, G.act);
    }
    printf("bot: %d of %d came out\n", done, to - from + 1);
    if (most) printf("at most %d triangles in a frame\n", most);
    return done <= to - from;
}

int main(int argc, char **argv) {
    int turns = 0;
    float scale = 1;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i], *b = i + 1 < argc ? argv[i + 1] : "";
#define OPT(n) (!strcmp(a, n) && ++i)
        if (OPT("-torch")) opt.torch = atoi(b); else if (OPT("-before")) opt.at = atoi(b); else if (OPT("-cat")) opt.cat = b; else if (OPT("-face")) opt.face = atof(b) + 1; else if (OPT("-until")) opt.until = atoi(b); else if (OPT("-n")) opt.num = atoi(b); else if (OPT("-s")) opt.seed = atoi(b); else if (OPT("-at")) sscanf(b, "%f,%f", &opt.x, &opt.z);
        else if (OPT("-yaw")) opt.yaw = atof(b) * .0174533f; else if (OPT("-pitch")) opt.pitch = atof(b) * .0174533f; else if (OPT("-shot")) opt.shot = b;
        else if (OPT("-turn")) turns = atoi(b); else if (OPT("-scale")) scale = atof(b); else if (OPT("-pak")) opt.pak = b;
        else if (OPT("-show")) opt.show = b; else if (OPT("-sp")) sscanf(b, "%f,%f,%f", &opt.sd, &opt.sh, &opt.sy);
        else if (OPT("-trap")) opt.trap = atoi(b); else if (OPT("-bot")) opt.bot = atof(b); else if (OPT("-demo")) opt.demo = atof(b); else if (OPT("-every")) opt.every = atof(b); else if (OPT("-time")) opt.wait = atof(b);
        else if (!strcmp(a, "-led")) opt.led = 1; else if (!strcmp(a, "-noui")) opt.noui = 1; else if (!strcmp(a, "-map")) opt.map = 1; else if (OPT("-threads")) b_threads = atoi(b); else { fprintf(stderr, "pyramid: what is %s?\n", a); return 1; }
    }
    char more[400];                                          // the small pack lies beside the large one
    const char *sl = strrchr(opt.pak, '/');
    snprintf(more, sizeof more, "%.*smore.pak", sl ? (int)(sl - opt.pak + 1) : 0, opt.pak);
    if (pak_open(opt.pak) || pak_open(more)) { fprintf(stderr, "pyramid: cannot read %s and %s\n", opt.pak, more); return 1; }
    int none = opt.shot || opt.bot > 0, ow = turns ? 750 : 1334, oh = turns ? 1334 : 750;
    if (!none) {
        plat_alone = opt.demo > 0;
        rec_load();
        turns = turns ? turns : rec.turn ? 3 : 1;
        if (plat_init(&ow, &oh, &turns) < 0) return 1;
        b_threads = plat_threads();
        r_target(plat_target());
    }
    double t0 = now();
    if (r_init(ow, oh, turns, scale)) return 2;
    if (scene_load()) { fprintf(stderr, "pyramid: the pack is not complete\n"); return 1; }
    actors_load();
    things_load();
    cat_load();
    ui_load();
    static const char *PN[4] = {"pic_title", "pic_far", "pic_near", "pic_dead"};
    for (int i = 0; i < 4; i++) { int t = r_tex(PN[i]); if (t >= 0) pic[i] = r_set(t, -1, -1, -1); }
    fprintf(stderr, "pyramid: %s, ready in %.2f s\n", r_device(), now() - t0);
    G.l = &L; G.w = &W;
    if (!opt.seed) opt.seed = (int)(time(NULL) & 0xffffff);
    if (none) return headless(ow, oh);

    int state = ST_TITLE, level = 1, seed = opt.seed;
    double last = now();
    float st = 0, fade = 1;
    char line[96];
    while (!plat_done()) {
        Input in;
        memset(&in, 0, sizeof in);
        plat_poll(&in);
        if (opt.demo > 0) {                                  // the machine plays, and presses the buttons
            if (T > opt.demo) break;
            if (state == ST_PLAY && opt.at) {                // ... or stays with the cat (-before 4) and pets her
                static int there;
                if (!there) { there = 1; stand_before(opt.at); }
                memset(&in, 0, sizeof in); in.pet = G.cat.still > .5f && G.cat.state == CAT_FOLLOW;
            } else if (state == ST_PLAY) bot(&in); else { memset(&in, 0, sizeof in); in.enter = st > 1.5f; }
            if (state == ST_PLAY && G.state == ST_WON) in.enter = 1;
        }
        double t = now();
        float dt = clampf((float)(t - last), .001f, .05f);
        last = t;
        if (plat_paused()) {
            if (state == ST_PLAY && G.state == ST_PLAY) G.state = ST_PAUSE;
            usleep(60000);
            continue;
        }
        T += dt; st += dt;
        taps(&in);
        Post p = {0};
        float veil[4] = {0, 0, 0, .30f}, deep[4] = {0, 0, 0, .44f};
        fade = maxf(0, fade - dt * 1.4f);
        p.fade = fade;
        if (state == ST_TITLE) {
            if (st > .4f && !in.n) scene_warm();             // what is loaded now need not be waited for later
            empty_frame();
            backdrop(0, 1.06f + .02f * sinf(T * .13f), 1);
            ui_rect(0, 0, SW, 196, veil);
            ui_text(SW / 2, 118, "LOST PYRAMID", 1, 104, GOLDT, 1);
            ui_text(SW / 2, 172, "THE GUARDIANS WANT GOLD. THE CAT KNOWS WHERE.", 0, 30, PALE, 1);
            if (button("TURN", SW - 100, SH - 56, 140, 64, 28, 0)) { rec.turn ^= 1; rec_save(); r_turn(rec.turn ? 3 : 1); plat_turned(rec.turn ? 3 : 1); }
            int go = button("ENTER", SW / 2, 654, 400, 96, 50, 1) || in.enter, leave = button("LEAVE", 100, SH - 56, 140, 64, 28, 0);
            finish(&p);
            if (leave) break;
            if (go) {
                seed = (int)(hash32(seed + level * 77 + (int)(T * 1000)) & 0xffffff);
                build_start(level, seed);
                state = ST_LOAD; st = 0; fade = .7f;
            }
        } else if (state == ST_LOAD) {
            static int want;                                 // asked to go in: 1 to be shown, 2 shown
            if (st <= dt) want = 0;
            static int cold;
            cold = scene_warm();
            int go = built && !cold && want == 2;
            // a tap anywhere will do, even before all is ready
            for (int k = 0; k < 10; k++) if (tap_[k].down && st > .5f && T - tap_[k].t < st - .4f) in.enter = 1;
            if (in.enter && !want) { want = 1; plat_fx("tick", .6f, 0); }
            empty_frame();
            backdrop(1, 1.02f + .012f * minf(st, 8), .95f);
            ui_rect(0, SH - 262, SW, 262, deep);
            ui_text(60, SH - 172, "INTO THE PYRAMID", 1, 70, GOLDT, 0);
            ui_text(62, SH - 112, "GATHER GOLD FOR THE STONE JACKALS.", 0, 32, PALE, 0);
            ui_text(62, SH - 66, "SOMEBODY WAITS BEHIND THE FIRST ONE.", 0, 32, SOFT, 0);
            // one button, which fills while the pyramid is built
            float x = SW - 390, y = SH - 136, w = 330, h = 92, full = built && !cold ? 1 : minf(progress, .98f);
            float rim[4] = {1, .78f, .42f, .9f}, bk[4] = {.04f, .025f, .015f, 1}, gold[4] = {.52f, .25f, .06f, .9f};
            if (want) { gold[0] = .86f; gold[1] = .52f; gold[2] = .16f; }
            ui_rect(x - 2, y - 2, w + 4, h + 4, rim);
            ui_rect(x, y, w, h, bk);
            ui_rect(x, y, w * full, h, gold);
            const char *say = want ? "OPENING ..." : built && !cold ? "GO IN" : "BUILDING ...";
            ui_text(x + w / 2, y + h / 2 + 14, say, 0, want || !built || cold ? 38 : 44, PALE, 1);
            finish(&p);
            if (want) want = 2;
            if (go) {
                double t1 = now();
                build_take();
                game_new(level, seed);
                state = ST_PLAY; st = 0; fade = 1;
                snprintf(line, sizeof line, "level %d", level);
                plat_event(line);
                last = now();
                fprintf(stderr, "pyramid: number %d entered, %.2f s\n", level, last - t1);
            }
        } else {
            int act = 0;                                     // 1 another one, 3 leave
            if (G.state != ST_PAUSE) game_step(dt, &in);
            game_draw();
            p.hurt = G.hurt; p.flash = G.flash;
            if (G.state == ST_FALL) p.fade = maxf(p.fade, smooth(.1f, .7f, G.st));
            if (G.state == ST_WON) {                         // out into the day
                p.flash = maxf(p.flash, 1.6f * smooth(0, 1.1f, G.st) * smooth(2.6f, 1.4f, G.st));
                if (G.st > 1.3f) {
                    char b[96];
                    ui_rect(0, 0, SW, SH, (float[4]){0, 0, 0, 1});
                    backdrop(0, 1.06f + .02f * sinf(T * .13f), 1);
                    ui_rect(0, 40, SW, 300, veil);
                    ui_text(SW / 2, 140, "DAYLIGHT", 1, 104, GOLDT, 1);
                    snprintf(b, sizeof b, "%d GOLD     %d OF %d SCARABS     %d OF %d JARS", G.found, G.bugs, G.nbug, G.jars, L.njar);
                    ui_text(SW / 2, 216, b, 0, 36, PALE, 1);
                    ui_text(SW / 2, 272, G.cat.with ? "AND A CAT THAT STAYS WITH YOU" : "", 0, 32, SOFT, 1);
                    if (G.st > 2.2f) {
                        if (button("ANOTHER PYRAMID", SW / 2, 560, 560, 100, 46, 1) || in.enter) act = 1;
                        if (button("LEAVE", SW / 2, 672, 300, 76, 34, 0)) act = 3;
                    }
                }
            }
            if (G.state == ST_PAUSE) {
                float d[4] = {0, 0, 0, .55f};
                ui_rect(0, 0, SW, SH, d);
                ui_text(SW / 2, 230, "PAUSE", 1, 84, GOLDT, 1);
                if (button("GO ON", SW / 2, 380, 440, 104, 50, 1) || in.enter) { G.state = ST_PLAY; memset(G.touch, 0, sizeof G.touch); G.stick = 0; }
                if (button("LEAVE", SW / 2, 520, 300, 80, 36, 0)) act = 3;
            }
            finish(&p);
            if (act) { fade = .9f; if (G.state == ST_WON) { rec.out++; rec_save(); } }
            if (act == 1) {
                seed = (int)(hash32(seed + level) & 0xffffff);
                build_start(level, seed);
                state = ST_LOAD; st = 0;
            }
            if (act == 3) { state = ST_TITLE; st = 0; }
        }
        int stride;
        const uint8_t *px = r_pixels(&stride);
        if (px) plat_show(px, stride);
    }
    r_finish();
    plat_event("bye");
    return 0;
}
