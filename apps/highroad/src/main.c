// drive PAK --shots DIR SPEC...   pictures for looking at: SPEC is
//                                 seconds[:option...], options wet snow bonnet orbit at=STATION bot=SKILL slide=SECONDS
//                                 crash=SECONDS (ago) swap=SECONDS (ago) she grade=HOUR mood=0..1 intro turbo meet=KIND
// drive PAK --bench SECONDS       how fast this machine draws
// drive PAK --serve DIR           the game's engine: see serve()
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#include "scene.h"
#include "sound.h"

static World W;
static double ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec * 1e-6;
}

static void write_ppm(const char *path, const uint8_t *p, int pitch) {
    FILE *f = fopen(path, "wb");
    if (!f) { perror(path); return; }
    fprintf(f, "P6\n%d %d\n255\n", OUT_W, OUT_H);
    uint8_t *row = malloc(OUT_W * 3);
    for (int y = 0; y < OUT_H; y++) {
        for (int x = 0; x < OUT_W; x++) memcpy(row + x * 3, (uint8_t[]){p[y * pitch + x * 4 + 2], p[y * pitch + x * 4 + 1], p[y * pitch + x * 4]}, 3);
        fwrite(row, 3, OUT_W, f);
    }
    free(row);
    fclose(f);
}

static void copy_out(uint8_t *to, const uint8_t *from, int pitch) {
    if (pitch == OUT_W * 4) memcpy(to, from, OUT_W * OUT_H * 4);
    else for (int y = 0; y < OUT_H; y++) memcpy(to + y * OUT_W * 4, from + y * pitch, OUT_W * 4);
}

static int shots(Scene *s, const char *dir, int n, char **spec) {
    static Car c;
    for (int i = 0; i < n; i++) {
        float t = atof(spec[i]), skill = 0.9f, drop = -1, crash = -1, swap = -1, zoom = 0;
        int intro = 0, turbo = 0, she = 0;
        int meet = -1;                      // one of KIND, put into sight
        int at = 0;
        Look k = {0};
        char *o = strdup(spec[i]);
        for (char *q = strtok(o, ":"); q; q = strtok(NULL, ":")) {
            if (!strcmp(q, "wet")) k.wet = 1, k.overcast = 1, k.rain = 1, k.lamps = 0.6f;
            if (!strcmp(q, "damp")) k.wet = 0.8f;
            if (!strcmp(q, "snow")) k.snow = 1, k.overcast = 0.9f, k.rain = 1, k.lamps = 0.6f;
            if (!strcmp(q, "bonnet")) k.view = 1;
            if (!strcmp(q, "orbit")) k.view = 2;
            if (!strncmp(q, "at=", 3)) at = atoi(q + 3);
            if (!strncmp(q, "bot=", 4)) skill = atof(q + 4);
            if (!strncmp(q, "slide=", 6)) drop = atof(q + 6);
            if (!strncmp(q, "meet=", 5)) meet = atoi(q + 5);
            if (!strncmp(q, "crash=", 6)) crash = atof(q + 6);
            if (!strncmp(q, "grade=", 6)) k.grade = atof(q + 6);
            if (!strncmp(q, "mood=", 5)) k.mood = atof(q + 5);
            if (!strncmp(q, "style=", 6)) scene_style(s, atoi(q + 6));
            if (!strncmp(q, "zoom=", 5)) zoom = atof(q + 5);
            if (!strncmp(q, "swap=", 5)) swap = atof(q + 5);
            if (!strcmp(q, "she")) she = 1;
            if (!strcmp(q, "intro")) intro = 1;
            if (!strcmp(q, "turbo")) turbo = 1;
        }
        free(o);
        memset(&c, 0, sizeof c);
        c.wet = k.wet; c.snow = k.snow; c.she = she;
        car_place(&c, &W, at);
        traffic_place(&c, &W);
        if (meet >= 0)
            for (int j = 0; j < 3; j++) {
                Other *o = &c.other[j];
                float v = KIND[(meet + j) % TRAILER].pace;
                memset(o, 0, sizeof *o);
                o->mark = 1; o->kind = (meet + j) % TRAILER; o->paint = 4 + 3 * j; o->aim = o->o = W.half * (j == 1 ? 0.5f : -0.5f);
                o->v = j == 1 ? -v : v; o->s = c.g.s + (j == 1 ? 46 : 21 + 14 * j);
            }
        scene_reset(s, &c);
        if (intro) scene_start(s);
        scene_zoom(s, zoom);
        float dt = 1 / 30.0f;
        for (float a = 0; a < t; a += dt) {
            Input in = {0};
            car_bot(&c, &W, skill, &in);
            if (drop >= 0 && a > t - drop) in.steer = 0.75f, in.gas = 1, in.brake = a < t - drop + 0.2f;
            if (intro) in = (Input){0};
            if (turbo) c.turbo = 1;
            if (swap >= 0 && a <= t - swap && a + dt > t - swap) c.she = !c.she;
            if (crash >= 0 && a <= t - crash && a + dt > t - crash) c.other[0] = (Other){.mark = 1, .kind = TRUCK, .s = c.g.s + 8, .o = c.g.o, .aim = c.g.o, .v = 0.5f, .paint = 5};
            car_step(&c, &W, &in, dt);
            scene_step(s, &c, &k, dt);
        }
        int pitch;
        const uint8_t *p = NULL;
        for (int j = 0; j < 3; j++) {
            scene_draw(s, &c, &k);
            p = scene_take(s, &pitch);
        }
        char path[300], st[200];
        snprintf(path, sizeof path, "%s/%02d.ppm", dir, i);
        write_ppm(path, p, pitch);
        scene_stats(s, st, sizeof st);
        printf("%s: %s, %.0f km/h at %d, o %.1f\n", path, st, c.vx * 3.6f, c.g.i, c.g.o);
    }
    return 0;
}

static int bench(Scene *s, float seconds) {
    static Car c;
    static uint8_t copy[OUT_W * OUT_H * 4];
    Look k = {.target_ms = getenv("DRIVE_MS") ? atof(getenv("DRIVE_MS")) : 0};
    if (getenv("DRIVE_WET")) k.wet = k.overcast = k.rain = k.lamps = 1;
    if (getenv("DRIVE_SNOW")) k.snow = k.overcast = k.rain = k.lamps = 1;
    car_place(&c, &W, getenv("DRIVE_AT") ? atoi(getenv("DRIVE_AT")) : 0);
    c.heat = 1;                                        // the thickest traffic there is
    traffic_place(&c, &W);
    scene_reset(s, &c);
    double t0 = ms(), last = t0, worst = 0, phys = 0, rec = 0, wait = 0, cop = 0, five = t0;
    int n = 0, m = 0, most = 0, most_at = 0;
    while (last - t0 < seconds * 1000) {
        float dt = 1 / 30.0f;
        Input in;
        double a = ms();
        car_bot(&c, &W, 0.85f, &in);
        car_step(&c, &W, &in, dt);
        scene_step(s, &c, &k, dt);
        if (hypotf(c.vx, c.vy) < 1 && n > 100 && fabsf(c.g.o) > 4) car_place(&c, &W, c.g.i);
        double b = ms();
        scene_draw(s, &c, &k);
        double d = ms();
        if (scene_tris(s) > most) most = scene_tris(s), most_at = c.g.i;
        int pitch;
        const uint8_t *p = scene_take(s, &pitch);
        double e = ms();
        if (p) copy_out(copy, p, pitch);
        double now = ms();
        phys += b - a; rec += d - b; wait += e - d; cop += now - e;
        if (n > 5 && now - last > worst) worst = now - last;
        last = now; n++; m++;
        if (now - five > 5000) {
            char st[200];
            scene_stats(s, st, sizeof st);
            printf("%.1f fps (worst %.0f ms): physics %.1f, record %.1f, wait %.1f, copy %.1f ms | %d at %.0f km/h | %s\n", m * 1000 / (now - five), worst,
                phys / m, rec / m, wait / m, cop / m, c.g.i, c.vx * 3.6f, st);
            printf("  most triangles so far: %d at %d\n", most, most_at);
            fflush(stdout);
            five = now; m = 0; worst = phys = rec = wait = cop = 0;
        }
    }
    return 0;
}

// ---------------------------------------------------------------- the engine for the game
//
// The game (main.py) starts this program and talks to it through
// two FIFOs in DIR: `ask` (an Ask for every frame) and `say` (a Say in
// answer). The picture is in the file `picture`, 750 x 1334 pixels of four
// bytes. An answer brings the picture that was asked for before: while the
// game puts its dials on that one, the GPU draws the next.

typedef struct {
    uint32_t magic, cmd;           // 0 frame, 1 start at `station`, 2 back onto the road, 3 end
    float dt, steer, gas, brake;
    float wet, overcast, snow, rain, lamps, flash;
    float fade[4], aid, heat;      // aid: how much the car helps to steer, heat: how thick the traffic is, 0..1
    float mood, talk, grade;       // see Look
    int32_t view, paint, bot, station, she;      // she: she drives
    Hear hear;
} Ask;

typedef struct {
    uint32_t magic, picture;       // 1: there is one
    float speed, rpm, throttle, brake, steer, ax, ay, slip_f, slip_r, damage, air, s, o, hit, scrape, land;
    int32_t gear, gate, near, over, shifted, hit_what, surface, station, wrong_way, ahead_oncoming, kick, crashed, flying;
    float ahead, heading, bend, bend_at, sun_x, x, y, ms, turbo, charge;
} Say;

#define MAGIC 0x36565244

static int read_all(int fd, void *p, size_t n) {
    for (size_t k = 0; k < n;) {
        ssize_t r = read(fd, (char *)p + k, n - k);
        if (r <= 0) { if (r < 0 && errno == EINTR) continue; return -1; }
        k += r;
    }
    return 0;
}

static int read_ask(int fd, Ask *a) {
    return read_all(fd, a, sizeof *a) || a->magic != MAGIC ? -1 : 0;
}

static int serve(Scene *s, const char *dir) {
    char path[300];
    snprintf(path, sizeof path, "%s/picture", dir);
    int fd = open(path, O_RDWR | O_CREAT, 0600);
    if (fd < 0 || ftruncate(fd, OUT_W * OUT_H * 4)) { perror(path); return 1; }
    uint8_t *shm = mmap(NULL, OUT_W * OUT_H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    snprintf(path, sizeof path, "%s/say", dir);
    int say = open(path, O_WRONLY);
    snprintf(path, sizeof path, "%s/ask", dir);
    int ask = open(path, O_RDONLY);
    if (say < 0 || ask < 0 || shm == MAP_FAILED) { perror(dir); return 1; }
    signal(SIGPIPE, SIG_DFL);
    static Car c;
    car_place(&c, &W, 0);
    traffic_place(&c, &W);
    scene_reset(s, &c);
    sound_start("/dev/snd/pcmC0D0p");
    float target = getenv("DRIVE_MS") ? atof(getenv("DRIVE_MS")) : 27;
    Ask a;
    while (!read_ask(ask, &a) && a.cmd != 3) {
        double t0 = ms();
        Look k = {.wet = a.wet, .overcast = a.overcast, .snow = a.snow, .rain = a.rain, .lamps = a.lamps, .flash = a.flash,
            .fade = {a.fade[0], a.fade[1], a.fade[2], a.fade[3]}, .view = a.view, .paint = a.paint, .mood = a.mood, .talk = a.talk, .grade = a.grade, .target_ms = target};
        if (a.cmd == 1) {
            memset(&c, 0, sizeof c);
            c.seed = (unsigned)(ms() * 1000) | 1; c.heat = a.heat;
            car_place(&c, &W, a.station);
            traffic_place(&c, &W);
            scene_reset(s, &c);
            scene_start(s);
        } else if (a.cmd == 2) {
            car_place(&c, &W, c.g.i);
            scene_reset(s, &c);
        }
        c.wet = a.wet; c.snow = a.snow; c.aid = a.aid; c.heat = a.heat; c.she = a.she != 0;
        Input in = {a.steer, a.gas, a.brake};
        if (a.bot) car_bot(&c, &W, a.bot / 100.0f, &in);
        float dt = clampf(a.dt, 0, 0.1f);
        if (dt > 0) car_step(&c, &W, &in, dt);
        a.hear.line[sizeof a.hear.line - 1] = 0;
        if (a.cmd != 1) sound_tell(&a.hear, &c, &W);
        scene_step(s, &c, &k, dt > 0 ? dt : 1e-4f);
        scene_draw(s, &c, &k);
        int pitch;
        const uint8_t *p = scene_take(s, &pitch);
        if (p) copy_out(shm, p, pitch);
        const Track *t = &W.t[c.g.i];
        float rel = c.head - t->head, L = W.n * W.ds;
        Say o = {.magic = a.magic, .picture = p != NULL, .speed = hypotf(c.vx, c.vy) * (c.vx < -0.3f ? -1 : 1), .rpm = c.rpm, .throttle = c.throttle, .brake = c.brake, .steer = c.steer,
            .ax = c.ax, .ay = c.ay, .slip_f = fmaxf(c.w[0].slip, c.w[1].slip), .slip_r = fmaxf(c.w[2].slip, c.w[3].slip), .damage = c.damage,
            .air = c.air, .s = c.g.s, .o = c.g.o, .hit = c.hit, .scrape = c.scrape, .land = c.land, .gear = c.gear, .gate = c.gate, .near = c.near,
            .over = c.over, .shifted = c.shifted, .hit_what = c.hit_what, .station = c.g.i, .wrong_way = cosf(rel) < -0.3f && c.vx > 3,
            .heading = c.head, .x = c.x, .y = c.y, .kick = c.kick, .crashed = c.crashed, .flying = c.fly > 0, .turbo = c.turbo, .charge = c.drift ? c.charge : 0};
        for (int i = 0; i < 4; i++) if (c.w[i].surface > o.surface) o.surface = c.w[i].surface;
        o.ahead = 1e9f;
        for (int i = 0; i < N_TRAFFIC; i++) {
            float d = fmodf(c.other[i].s - c.g.s + 1.5f * L, L) - 0.5f * L;
            if (d > 0 && d < o.ahead) o.ahead = d, o.ahead_oncoming = c.other[i].v < 0;
        }
        // the next real bend: how tight, how far
        for (int i = 4; i < 130; i++) {
            float q = W.t[(c.g.i + i) % W.n].curv;
            if (fabsf(q) > 1 / 125.0f) {
                float m = q;
                for (int j = i; j < i + 40; j++) { float z = W.t[(c.g.i + j) % W.n].curv; if (z * q > 0 && fabsf(z) > fabsf(m)) m = z; }
                o.bend = m; o.bend_at = i * W.ds;
                break;
            }
        }
        float sy;
        scene_sun(s, &o.sun_x, &sy);
        o.ms = ms() - t0;
        if (write(say, &o, sizeof o) != sizeof o) break;
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "usage: drive PAK --shots DIR SPEC... | --bench SECONDS | --serve DIR\n");
        return 2;
    }
    // The game starts us with its own files open, the writing end of `ask`
    // among them: with a copy of that here we would never see it go away.
    for (int fd = 3; fd < 256; fd++) close(fd);
    setvbuf(stdout, NULL, _IOLBF, 0);
    // the A8's tiler works in a pool of fixed size, given out when the GPU is
    // opened, and hangs when it runs dry: ask for the largest (61 x 128 KiB)
    FILE *f = fopen("/sys/module/powervr/parameters/a8_pm_blocks", "w");
    if (f) {
        fputs("61", f);
        fclose(f);
    }
    // and hands the firmware both halves of a render at once
    f = fopen("/sys/module/powervr/parameters/a8_joint", "w");
    if (f) {
        fputs("1", f);
        fclose(f);
    }
    double t0 = ms();
    if (world_open(&W, argv[1])) return 1;
    const char *q = getenv("DRIVE_SCALE");
    Scene *s = scene_open(&W, q ? atof(q) : 1.0f);
    fprintf(stderr, "drive: ready after %.1f s\n", (ms() - t0) / 1000);
    int r = !strcmp(argv[2], "--shots") ? shots(s, argv[3], argc - 4, argv + 4)
        : !strcmp(argv[2], "--bench") ? bench(s, atof(argv[3])) : !strcmp(argv[2], "--serve") ? serve(s, argv[3]) : 2;
    fflush(NULL);
    _exit(r);                               // the kernel takes the GPU's things back
}
