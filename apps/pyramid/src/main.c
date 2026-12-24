// LOST PYRAMID. You have a good map of the pyramid, but it does not say where
// you are. Find every diamond, mind the arrows, pits and spiders; then comes
// the next pyramid, and it is larger. See ../README.md.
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

static struct { int best, reached, turn; } rec = {0, 1, 0};
static void rec_load(void) {
    FILE *f = fopen(plat_save(), "r");
    if (!f) return;
    if (fscanf(f, "%d %d %d", &rec.best, &rec.reached, &rec.turn) < 2) rec.reached = 1;
    rec.reached = maxi(1, mini(rec.reached, 999));
    fclose(f);
}
static void rec_save(void) {
    char tmp[300];
    snprintf(tmp, sizeof tmp, "%s.new", plat_save());
    FILE *f = fopen(tmp, "w");
    if (!f) return;
    fprintf(f, "%d %d %d\n", rec.best, rec.reached, rec.turn);
    if (fclose(f) == 0) rename(tmp, plat_save());
}

// ---------------------------------------------------------------- screens

static const char *NAMES[10] = {"THE FORGOTTEN TOMB", "HALLS OF THE JACKAL", "THE CROOKED PASSAGE", "HOUSE OF THE SERPENT", "THE SCARAB KING", "CHAMBERS OF NIGHT",
                                "THE DROWNED PHARAOH", "A THOUSAND LAMPS", "THE PATIENT DEAD", "THE LAST DYNASTY"};
static const char *roman(int n) {
    static char b[24];
    static const struct { int v; const char *s; } t[] = {{100, "C"}, {90, "XC"}, {50, "L"}, {40, "XL"}, {10, "X"}, {9, "IX"}, {5, "V"}, {4, "IV"}, {1, "I"}};
    b[0] = 0;
    for (int i = 0; i < 9; i++) while (n >= t[i].v && strlen(b) < 18) { strcat(b, t[i].s); n -= t[i].v; }
    return b;
}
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

static const char *dangers(int n) {
    static const char *w[] = {"", "ARROWS, PITS AND SPIDERS", "LOW ARROWS, SPIKES AND SCARABS", "SWINGING BLADES AND A ROLLING STONE", "BREATH OF FIRE"};
    return n < 5 ? w[n] : "ALL OF THEM, AND FASTER";
}

// ---------------------------------------------------------------- the machine plays

static void bot(Input *in) {
    static int prev[CELLS], q[CELLS];
    memset(in, 0, sizeof *in);
    if (G.state != ST_PLAY) return;
    int n = L.n, c = at(&L, cellof(G.p.x), cellof(G.p.z)), a = 0, b = 0, goal = -1;
    for (int i = 0; i < n * n; i++) prev[i] = -1;
    for (int i = 0; i < L.nprop; i++) if (L.prop[i].r > .5f) prev[L.prop[i].cell] = n * n;     // not through statues
    prev[c] = c; q[b++] = c;
    while (a < b && goal < 0) {
        int k = q[a++];
        for (int i = 0; i < L.ngem; i++) if (!L.gem[i].got && L.gem[i].cell == k) goal = k;
        for (int d = 0; d < 4; d++) if (walk_(&L, k % n + DX[d], k / n + DZ[d])) { int o = k + DX[d] + DZ[d] * n; if (prev[o] < 0) { prev[o] = k; q[b++] = o; } }
    }
    if (goal < 0) return;
    int step = goal;
    while (prev[step] != c && step != c) step = prev[step];
    v3 t = centre(step % n, step / n);
    if (step == goal) for (int i = 0; i < L.ngem; i++) if (!L.gem[i].got && L.gem[i].cell == goal) t = L.gem[i].p;
    v3 d = sub(t, G.p); d.y = 0;
    // things in the way: go round them
    for (int i = 0; i < L.nprop; i++) if (L.prop[i].r > 0) {
        v3 e = sub(L.prop[i].p, G.p); e.y = 0;
        float l = len(e), rr = L.prop[i].kind == PK_SARCO ? 1.7f : L.prop[i].r + .5f;
        if (L.prop[i].kind == PK_PEDESTAL && L.prop[i].cell == goal) continue;
        if (l < rr + .25f && dot(e, d) > 0) { v3 s = cross(V(0, 1, 0), norm(e)); if (dot(s, d) < 0) s = mul(s, -1); d = add(mul(s, 1.2f), mul(norm(e), l < rr ? -.6f : 0)); }
    }
    float dy = wrapa(atan2f(d.x, -d.z) - G.yaw), run = 1;
    in->mx = clampf(dy / .0040f, -60, 60);
    if (fabsf(dy) > .5f) run = .15f;
    float u = G.v.x * G.v.x + G.v.z * G.v.z;
    for (int s = 0; s < 2; s++) {                            // a pit: jump from its edge
        int id = s ? c : step;
        if (L.c[id].dark != 1) continue;
        v3 e = sub(centre(id % n, id / n), G.p); e.y = 0;
        float l = len(e);
        if (l < S * .5f - PIT0 + .42f && l > .3f && dot(e, yawdir(G.yaw)) > 0 && u > 9) in->jump = 1;
    }
    for (int i = 0; i < L.ntrap; i++) {
        Trap *t2 = &L.trap[i];
        v3 e = sub(centre(t2->x, t2->z), G.p); e.y = 0;
        float l = len(e), ahead = dot(norm(e), yawdir(G.yaw));
        if (l > 4) continue;
        if (t2->kind == T_ARROW_HI && t2->t >= 0 && t2->t < 1.3f && l < 1.3f) in->duck = 1;
        if (t2->kind == T_ARROW_LO && t2->t > .3f && t2->t < 1.2f && l < 1.3f) in->jump = 1;
        if (t2->kind == T_ARROW_FAR && t2->t >= 0 && t2->t < 2.6f) in->duck = 1;
        if (t2->kind == T_SPIKES && ahead > .5f && l > 1.2f && l < 2.1f) { float p = fmodf(G.time + t2->phase, t2->period) / t2->period; if (p > .12f && p < .93f) run = 0; }
        if (t2->kind == T_BLADE && ahead > .5f && l > .5f && l < 1.2f) { float x = .74f * sinf((G.time + .18f) * 6.2832f / t2->period + t2->phase); if (fabsf(x) < .45f) run = 0; }
        if (t2->kind == T_FLAME && l < 1.6f) in->duck = 1;
        if (t2->kind == T_DROP && t2->t >= 0 && t2->t < 5 && l < 1.8f) in->duck = 1;
        if (t2->kind == T_SWARM && ahead > .5f && l > .7f && l < 1.5f && t2->state) run = 0;
    }
    for (int i = 0; i < G.nsp; i++) if (G.sp[i].alive) {
        v3 e = sub(G.sp[i].p, G.p); e.y = 0;
        if (len(e) < 1.3f && dot(e, yawdir(G.yaw)) > 0) in->jump = 1;
    }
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
    int num, seed, noui, map, trap, torch;
    float x, z, yaw, pitch, bot, every, wait, sd, sh, sy, demo;
    const char *shot, *pak, *show;
} opt = {.trap = -1, .torch = -1, .x = -1, .z = -1, .yaw = 1e9f, .sd = 1.2f, .sh = 1.3f, .pak = "pyramid.pak"};

static int headless(int ow, int oh) {
    double a = now();
    build_start(opt.num ? opt.num : 1, opt.seed);
    build_take();
    fprintf(stderr, "pyramid %d: %d x %d, built in %.2f s; %d faces, %d triangles, light map %d\n", L.number, L.n, L.n, now() - a, W.nf, W.ni / 3, W.lmh * 2);
    game_new(L.number, opt.seed, 5, 0);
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
        if (opt.trap == T_KINDS) { G.p = mad(G.sp[0].p, V(1, 0, 0), 0); G.sp[0].p = mad(G.p, yawdir(G.yaw), 1.7f); G.hurtt = 99; }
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
        if (opt.map) { G.map = 1; G.mapt = 1; G.revealt = 5; G.pin[0].x = 5.5f; G.pin[0].y = 9.5f; G.npin = 1; L.gem[1].got = 1; G.gems = 1; }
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
    int deaths = 0, lost = 0, hp = G.hearts, solved = 0, k = 0, most = 0;
    float next = opt.every;
    for (float t = 0; t < opt.bot; t += 1 / 30.f) {
        bot(&in);
        game_step(1 / 30.f, &in);
        if (G.hearts < hp) lost += hp - G.hearts;
        hp = G.hearts;
        if (G.state == ST_DEAD) { deaths++; G.hearts = hp = 5; G.state = ST_PLAY; G.hurtt = 2; }
        if (opt.every > 0 && t >= next) {
            char nm[64];
            next += opt.every;
            game_draw();
            Post p = {.hurt = G.hurt, .flash = G.flash};
            T = t;
            finish(&p);
            most = maxi(most, r_tris);
            snprintf(nm, sizeof nm, "bot_%03d.ppm", k++);
            if (!opt.noui) ppm(nm, ow, oh);                  // -noui: only count
        }
        if (G.state == ST_WON) {
            solved++;
            printf("pyramid %d solved after %.0f s; %d lives lost, %d deaths, score %d\n", L.number, G.time, lost, deaths, G.score);
            if (t + 5 >= opt.bot) break;
            int nn = L.number + 1, sc = G.score;
            build_start(nn, opt.seed); build_take(); game_new(nn, opt.seed, 5, sc);
            hp = 5; lost = deaths = 0;
        }
    }
    printf("bot: %d solved; in pyramid %d with %d of %d diamonds, cell %d,%d, %d lives lost\n", solved, L.number, G.gems, L.ngem, cellof(G.p.x), cellof(G.p.z), lost);
    if (most) printf("at most %d triangles in a frame\n", most);
    return 0;
}

int main(int argc, char **argv) {
    int turns = 0;
    float scale = 1;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i], *b = i + 1 < argc ? argv[i + 1] : "";
#define OPT(n) (!strcmp(a, n) && ++i)
        if (OPT("-torch")) opt.torch = atoi(b); else if (OPT("-n")) opt.num = atoi(b); else if (OPT("-s")) opt.seed = atoi(b); else if (OPT("-at")) sscanf(b, "%f,%f", &opt.x, &opt.z);
        else if (OPT("-yaw")) opt.yaw = atof(b) * .0174533f; else if (OPT("-pitch")) opt.pitch = atof(b) * .0174533f; else if (OPT("-shot")) opt.shot = b;
        else if (OPT("-turn")) turns = atoi(b); else if (OPT("-scale")) scale = atof(b); else if (OPT("-pak")) opt.pak = b;
        else if (OPT("-show")) opt.show = b; else if (OPT("-sp")) sscanf(b, "%f,%f,%f", &opt.sd, &opt.sh, &opt.sy);
        else if (OPT("-trap")) opt.trap = atoi(b); else if (OPT("-bot")) opt.bot = atof(b); else if (OPT("-demo")) opt.demo = atof(b); else if (OPT("-every")) opt.every = atof(b); else if (OPT("-time")) opt.wait = atof(b);
        else if (!strcmp(a, "-noui")) opt.noui = 1; else if (!strcmp(a, "-map")) opt.map = 1; else if (OPT("-threads")) b_threads = atoi(b); else { fprintf(stderr, "pyramid: what is %s?\n", a); return 1; }
    }
    if (pak_open(opt.pak)) { fprintf(stderr, "pyramid: cannot read %s\n", opt.pak); return 1; }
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
    ui_load();
    static const char *PN[4] = {"pic_title", "pic_far", "pic_near", "pic_dead"};
    for (int i = 0; i < 4; i++) { int t = r_tex(PN[i]); if (t >= 0) pic[i] = r_set(t, -1, -1, -1); }
    fprintf(stderr, "pyramid: %s, ready in %.2f s\n", r_device(), now() - t0);
    G.l = &L; G.w = &W;
    if (!opt.seed) opt.seed = (int)(time(NULL) & 0xffffff);
    if (none) return headless(ow, oh);

    int state = ST_TITLE, level = opt.num ? opt.num : rec.reached, seed = opt.seed, score = 0, hearts = 5;
    double last = now();
    float st = 0, fade = 1;
    char line[96];
    while (!plat_done()) {
        Input in;
        memset(&in, 0, sizeof in);
        plat_poll(&in);
        if (opt.demo > 0) {                                  // the machine plays, and presses the buttons
            if (T > opt.demo) break;
            if (state == ST_PLAY) bot(&in); else { memset(&in, 0, sizeof in); in.enter = st > 1.5f; }
            if (state == ST_PLAY && G.state == ST_DEAD && G.st > 1.5f) in.enter = 1;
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
            char b[64];
            if (st > .4f && !in.n) scene_warm();             // what is loaded now need not be waited for later
            empty_frame();
            backdrop(0, 1.06f + .02f * sinf(T * .13f), 1);
            ui_rect(0, 0, SW, 196, veil);
            ui_text(SW / 2, 118, "LOST PYRAMID", 1, 104, GOLDT, 1);
            ui_text(SW / 2, 172, "YOU HAVE A MAP. BUT WHERE ARE YOU?", 0, 30, PALE, 1);
            snprintf(b, sizeof b, "PYRAMID %s", roman(level));
            ui_rect(SW / 2 - 260, 520, 520, 66, veil);
            ui_text(SW / 2, 566, b, 0, 40, PALE, 1);
            if (level > 1 && button("<", SW / 2 - 310, 553, 78, 78, 42, 0)) level--;
            if (level < rec.reached && button(">", SW / 2 + 310, 553, 78, 78, 42, 0)) level++;
            if (rec.best) { snprintf(b, sizeof b, "BEST %d", rec.best); ui_text(SW - 30 - ui_width(b, 0, 30), 236, b, 0, 30, SOFT, 0); }
            if (button("TURN", SW - 100, SH - 56, 140, 64, 28, 0)) { rec.turn ^= 1; rec_save(); r_turn(rec.turn ? 3 : 1); plat_turned(rec.turn ? 3 : 1); }
            int go = button("ENTER", SW / 2, 654, 400, 96, 50, 1) || in.enter, leave = button("LEAVE", 100, SH - 56, 140, 64, 28, 0);
            finish(&p);
            if (leave) break;
            if (go) {
                seed = (int)(hash32(seed + level * 77 + (int)(T * 1000)) & 0xffffff);
                build_start(level, seed);
                state = ST_LOAD; st = 0; score = 0; hearts = 5; fade = .7f;
            }
        } else if (state == ST_LOAD) {
            char b[96];
            static int want;                                 // asked to go in: 1 to be shown, 2 shown
            if (st <= dt) want = 0;
            static int cold;
            cold = scene_warm();
            int go = built && !cold && want == 2;
            // a tap anywhere will do, even before all is ready
            for (int k = 0; k < 10; k++) if (tap_[k].down && st > .5f && T - tap_[k].t < st - .4f) in.enter = 1;
            if (in.enter && !want) { want = 1; plat_fx("tick", .6f, 0); }
            empty_frame();
            // the pyramid ahead: each a little nearer and larger than the last
            backdrop(level < 4 ? 1 : 2, 1.02f + .10f * ((level - 1) % 3) + .012f * minf(st, 8), .85f);
            ui_rect(0, SH - 262, SW, 262, deep);
            snprintf(b, sizeof b, "PYRAMID %s", roman(level));
            ui_text(60, SH - 172, b, 1, 78, GOLDT, 0);
            ui_text(62, SH - 118, NAMES[(level - 1) % 10], 0, 36, PALE, 0);
            snprintf(b, sizeof b, "BEWARE: %s", dangers(level));
            ui_text(62, SH - 66, b, 0, 28, SOFT, 0);
            snprintf(b, sizeof b, "%d DIAMONDS", mini(2 + level, 12));
            ui_text(SW - 60 - ui_width(b, 0, 40), SH - 180, b, 0, 40, PALE, 0);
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
                game_new(level, seed, hearts, score);
                state = ST_PLAY; st = 0; fade = 1;
                snprintf(line, sizeof line, "level %d", level);
                plat_event(line);
                last = now();
                fprintf(stderr, "pyramid: number %d entered, %.2f s\n", level, last - t1);
            }
        } else {
            int act = 0;                                     // 1 on to the next, 2 again, 3 leave
            if (G.state != ST_PAUSE) game_step(dt, &in);
            game_draw();
            p.hurt = G.hurt; p.flash = G.flash;
            if (G.state == ST_FALL) p.fade = maxf(p.fade, smooth(.1f, .7f, G.st));
            if (G.state == ST_WON) {
                p.flash = maxf(p.flash, .9f * smooth(.5f, 2.2f, G.st));
                if (G.st > .3f) ui_text(SW / 2, SH * .42f, "ALL DIAMONDS FOUND", 1, 66, GOLDT, 1);
                if (G.st > 2.6f) act = 1;
            }
            if (G.state == ST_DEAD) {
                p.hurt = maxf(p.hurt, .75f * smooth(0, 1, G.st)); p.fade = maxf(p.fade, .45f * smooth(.4f, 2, G.st));
                if (G.st > 1.0f) {
                    char b[64];
                    ui_text(SW / 2, 270, "THE PYRAMID KEEPS YOU", 1, 64, GOLDT, 1);
                    snprintf(b, sizeof b, "%d OF %d DIAMONDS     SCORE %d", G.gems, L.ngem, G.score);
                    ui_text(SW / 2, 330, b, 0, 32, PALE, 1);
                    if (button("TRY AGAIN", SW / 2, 470, 460, 100, 48, 1) || in.enter) act = 2;
                    if (button("LEAVE", SW / 2, 600, 300, 76, 34, 0)) act = 3;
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
            if (act) { rec.best = maxi(rec.best, G.score); fade = .9f; }
            if (act == 1) {
                score = G.score + maxi(0, (int)(60 + 45 * L.ngem - G.time)) * 5 + G.hearts * 50;     // quick and whole pays
                hearts = maxi(G.hearts, 3);
                rec.best = maxi(rec.best, score);
                level++;
                rec.reached = maxi(rec.reached, level);
            }
            if (act == 2) { score = G.base_score; hearts = 5; }      // another pyramid of the same size
            if (act == 1 || act == 2) {
                seed = (int)(hash32(seed + level) & 0xffffff);
                build_start(level, seed);
                state = ST_LOAD; st = 0;
            }
            if (act == 3) { state = ST_TITLE; level = mini(level, rec.reached); }
            if (act) { rec_save(); snprintf(line, sizeof line, "score %d", rec.best); plat_event(line); }
        }
        int stride;
        const uint8_t *px = r_pixels(&stride);
        if (px) plat_show(px, stride);
    }
    r_finish();
    snprintf(line, sizeof line, "score %d", rec.best);
    plat_event(line);
    plat_event("bye");
    return 0;
}
