#ifdef __linux__
// The iPhone: the framebuffer, the glass, and the arcade (apps/magnetar/main.py),
// which starts this program and stays in charge of the buttons, the sound's
// volume and the vibration.
//
//   /run/magnetar.ctl   written by the arcade: play (every second), pause or quit,
//                      and the volume. Without news for five seconds of play, or
//                      half an hour of pause, the game ends.
//   /run/magnetar.out   lines for the arcade: level N, score N, buzz MS PERCENT,
//                      bye
//   /run/soundtrack.fx the arcade's sound player (soundtrack.py): four bytes an
//                      effect; MAGNETAR_FX lists its effects by number
#include "plat.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/fb.h>
#include <linux/input.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define CTL "/run/magnetar.ctl"
#define OUT "/run/magnetar.out"
#define FXF "/run/soundtrack.fx"

static uint8_t *fb;
static int fbfd = -1, fbstride, W, H, TURN, touch = -1, out = -1, fxf = -1, quit, paused, nosync;
static struct { int id, x, y; } slot[10];
static int cur;
static char fxname[96][16];
static int nfx;

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

static void names(void) {
    const char *s = getenv("MAGNETAR_FX");
    while (s && *s && nfx < 96) {
        const char *e = strchr(s, ',');
        int n = e ? (int)(e - s) : (int)strlen(s);
        snprintf(fxname[nfx++], 16, "%.*s", n, s);
        s = e ? e + 1 : NULL;
    }
}
static void send(const char *name, float loud, float pitch, int sl) {
    if (fxf < 0) fxf = open(FXF, O_WRONLY | O_APPEND | O_CLOEXEC);
    if (fxf < 0) return;
    for (int i = 0; i < nfx; i++) if (!strcmp(fxname[i], name)) {
        uint8_t r[4] = {(uint8_t)i, (uint8_t)(clampf(loud, 0, 1) * 255), (uint8_t)clampf(128 + roundf(pitch * 4), 0, 255), (uint8_t)sl};
        if (write(fxf, r, 4) != 4) { close(fxf); fxf = -1; }
        return;
    }
}
void plat_fx(const char *name, float loud, float pitch) { send(name, loud, pitch, 0); }
void plat_loop(int sl, const char *name, float loud, float pitch) {
    static struct { float g; double t; } last[4];
    if (sl < 1 || sl > 3) return;
    double t = now();
    if (loud < .01f && last[sl].g < .01f) return;
    if (fabsf(loud - last[sl].g) < .04f && t - last[sl].t < .2) return;
    last[sl].g = loud; last[sl].t = t;
    send(name, loud, pitch, sl);
}
void plat_event(const char *l) {
    if (out < 0) return;
    char b[128];
    int n = snprintf(b, sizeof b, "%s\n", l);
    if (write(out, b, n) < 0) return;
}
void plat_buzz(int ms, float strength) { char b[40]; snprintf(b, sizeof b, "buzz %d %d", ms, (int)(strength * 100)); plat_event(b); }

int plat_alone;
static void control(void) {
    if (plat_alone) return;
    static double next, seen;
    double t = now();
    if (!seen) seen = t;
    if (t < next) return;
    next = t + .1;
    static struct timespec was;
    struct stat st;
    if (!stat(CTL, &st) && (st.st_mtim.tv_sec != was.tv_sec || st.st_mtim.tv_nsec != was.tv_nsec)) {
        was = st.st_mtim; seen = t;
        char b[16] = "";
        int fd = open(CTL, O_RDONLY | O_CLOEXEC);
        if (fd >= 0) { int n = (int)read(fd, b, 15); b[n > 0 ? n : 0] = 0; close(fd); }
        if (!strncmp(b, "quit", 4)) quit = 1;
        else if (b[0]) {
            static int vol = -1;
            int v = -1;
            paused = !strncmp(b, "pause", 5);
            if (sscanf(b, "%*s %d", &v) == 1) { if (vol >= 0 && v != vol) ui_volume(v); vol = v; }
        }
    }
    if (t - seen > (paused ? 1800 : 5)) quit = 1;                              // the arcade is gone
}

static void put(const char *path, const char *v) { FILE *f = fopen(path, "w"); if (f) { fputs(v, f); fclose(f); } }

int plat_init(int *w, int *h, int *turn) {
    // The A8's tiler works in a pool of fixed size, given out when the GPU is
    // opened, and fails when it runs dry: ask for the largest (61 x 128 KiB).
    // And let the firmware have both halves of a render at once.
    put("/sys/module/powervr/parameters/a8_pm_blocks", "61");
    put("/sys/module/powervr/parameters/a8_joint", "1");
    names();
    TURN = *turn;
    out = open(OUT, O_WRONLY | O_CREAT | O_TRUNC | O_APPEND | O_CLOEXEC, 0644);
    fbfd = open("/dev/fb0", O_RDWR | O_CLOEXEC);
    struct fb_var_screeninfo v;
    struct fb_fix_screeninfo f;
    if (fbfd < 0 || ioctl(fbfd, FBIOGET_VSCREENINFO, &v) || ioctl(fbfd, FBIOGET_FSCREENINFO, &f)) { fprintf(stderr, "magnetar: no /dev/fb0\n"); return -1; }
    if (v.bits_per_pixel != 32 || v.red.offset != 16 || v.blue.offset != 0) { fprintf(stderr, "magnetar: an unexpected screen format\n"); return -1; }
    fbstride = f.line_length;
    size_t off = (size_t)v.yoffset * fbstride + v.xoffset * 4, len = f.smem_len ? f.smem_len : (size_t)fbstride * v.yres_virtual;
    fb = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fbfd, 0);
    if (fb == MAP_FAILED) { perror("magnetar: fb0"); return -1; }
    fb += off;
    W = *w = v.xres; H = *h = v.yres;
    DIR *d = opendir("/sys/class/input");
    struct dirent *e;
    while (d && (e = readdir(d))) {
        char p[300], n[80] = "";
        if (strncmp(e->d_name, "event", 5)) continue;
        snprintf(p, sizeof p, "/sys/class/input/%s/device/name", e->d_name);
        FILE *q = fopen(p, "r");
        if (!q) continue;
        if (!fgets(n, sizeof n, q)) n[0] = 0;
        fclose(q);
        for (char *c = n; *c; c++) *c |= 32;
        if (!strstr(n, "touch")) continue;
        snprintf(p, sizeof p, "/dev/input/%s", e->d_name);
        touch = open(p, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        break;
    }
    if (d) closedir(d);
    for (int i = 0; i < 10; i++) slot[i].id = -1;
    return 0;
}

// The kernel keeps few events for a reader who is late (loading takes a
// moment to move into) and drops the rest, a finger's lifting perhaps: ask it
// where the fingers are now.
static void fingers(void) {
    struct { __u32 code; __s32 v[10]; } id = {ABS_MT_TRACKING_ID, {0}}, x = {ABS_MT_POSITION_X, {0}}, y = {ABS_MT_POSITION_Y, {0}};
    struct input_absinfo a;
    for (int i = 0; i < 10; i++) id.v[i] = -1;
    if (ioctl(touch, EVIOCGMTSLOTS(sizeof id), &id) < 0 || ioctl(touch, EVIOCGMTSLOTS(sizeof x), &x) < 0 || ioctl(touch, EVIOCGMTSLOTS(sizeof y), &y) < 0) {
        for (int i = 0; i < 10; i++) slot[i].id = -1;
        return;
    }
    for (int i = 0; i < 10; i++) { slot[i].id = id.v[i]; slot[i].x = x.v[i]; slot[i].y = y.v[i]; }
    if (!ioctl(touch, EVIOCGABS(ABS_MT_SLOT), &a)) cur = a.value < 0 || a.value > 9 ? 9 : a.value;
}

void plat_poll(Input *in) {
    struct input_event ev[64];
    ssize_t n;
    control();
    static int lost;
    while (touch >= 0 && (n = read(touch, ev, sizeof ev)) > 0) for (int i = 0; i < (int)(n / sizeof ev[0]); i++) {
        int v = ev[i].value;
        if (ev[i].type == EV_SYN) {
            if (ev[i].code == SYN_DROPPED) lost = 1;
            else if (ev[i].code == SYN_REPORT && lost) { lost = 0; fingers(); }
        }
        if (ev[i].type != EV_ABS || lost) continue;
        if (ev[i].code == ABS_MT_SLOT) cur = v < 0 || v > 9 ? 9 : v;
        else if (ev[i].code == ABS_MT_TRACKING_ID) slot[cur].id = v;
        else if (ev[i].code == ABS_MT_POSITION_X) slot[cur].x = v;
        else if (ev[i].code == ABS_MT_POSITION_Y) slot[cur].y = v;
    }
    int turn = TURN;
    for (int i = 0; i < 10 && in->n < 8; i++) if (slot[i].id >= 0) {
        float x = slot[i].x, y = slot[i].y;
        in->f[in->n++] = turn == 3 ? (Finger){slot[i].id, H - y, x} : (Finger){slot[i].id, y, W - x};
    }
}

// The picture's memory is not cached for the CPU: read it in the widest steps there are.
static void copy(uint8_t *d, const uint8_t *s, size_t n) {
#ifdef __aarch64__
    for (; n >= 64; n -= 64, d += 64, s += 64)
        __asm__ volatile("ldnp q0, q1, [%1]\n ldnp q2, q3, [%1, #32]\n stnp q0, q1, [%0]\n stnp q2, q3, [%0, #32]" ::"r"(d), "r"(s) : "v0", "v1", "v2", "v3", "memory");
#endif
    if (n) memcpy(d, s, n);
}

void plat_show(const uint8_t *p, int stride) {
    if (paused || quit) return;
    if (!nosync) { uint32_t z = 0; if (ioctl(fbfd, FBIO_WAITFORVSYNC, &z)) nosync = 1; }
    if (stride == fbstride) copy(fb, p, (size_t)stride * H);
    else for (int y = 0; y < H; y++) copy(fb + (size_t)y * fbstride, p + (size_t)y * stride, W * 4);
    static int n; static double t0;                          // now and then, how it runs
    double t = now();
    if (!t0) t0 = t;
    static int most; static float low = 1, sum;
    most = maxi(most, r_tris); low = minf(low, r_scale()); sum += r_scale();
    if (++n % 400 == 0) { fprintf(stderr, "magnetar: %.1f frames a second, up to %d triangles, size %.2f, at least %.2f; hall %d wave %d\n", 400 / (t - t0), most, sum / 400, low, G.room, G.wave); t0 = t; most = 0; low = 1; sum = 0; }
}
float plat_target(void) { return 25; }
int plat_done(void) { return quit; }
int plat_paused(void) { return paused; }
const char *plat_save(void) { if (plat_alone) return "/run/magnetar.demo"; static const char *p; if (!p) p = access("/data/var", W_OK) ? "/run/magnetar.sav" : "/data/var/magnetar.sav"; return p; }
int plat_threads(void) { return 2; }
void plat_turned(int t) { TURN = t; }
#endif
