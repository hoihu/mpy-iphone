#ifdef __APPLE__
// A window on the Mac, to play without a phone. A mouse button is a finger;
// or W A S D and the arrow keys (right click: look with the mouse), Space to
// jump, E for the hand, Q for the cat, M for the map, Esc to pause.
#include "plat.h"
#include <SDL.h>
#include <unistd.h>

static SDL_Window *win;
static SDL_Renderer *ren;
static SDL_Texture *tx;
static int quit, down, look, W, H;
static float mx, my;

// sounds from files, if bake/sounds.sh has made them
#define NV 24
typedef struct { char name[16]; int16_t *d; int n; } Snd;
static Snd snd[64];
static int nsnd;
static struct { int s; double pos, step; float g; } voice[NV];
static struct { int s; double pos, step; float g, to; } lp[4];
static SDL_AudioDeviceID dev;

static Snd *sound(const char *name) {
    for (int i = 0; i < nsnd; i++) if (!strcmp(snd[i].name, name)) return snd[i].n ? &snd[i] : NULL;
    if (nsnd == 64) return NULL;
    Snd *s = &snd[nsnd++];
    snprintf(s->name, sizeof s->name, "%s", name);
    char p[300];
    snprintf(p, sizeof p, "build/pyramid/snd/%s.wav", name);
    SDL_AudioSpec sp; Uint8 *b; Uint32 n;
    if (SDL_LoadWAV(p, &sp, &b, &n)) { s->d = (int16_t *)b; s->n = n / 2; }
    return s->n ? s : NULL;
}
static void mix(void *u, Uint8 *out, int bytes) {
    (void)u;
    int16_t *o = (int16_t *)out;
    for (int i = 0; i < bytes / 2; i++) {
        float x = 0;
        for (int v = 0; v < NV; v++) if (voice[v].g > 0) {
            Snd *s = &snd[voice[v].s];
            int k = (int)voice[v].pos;
            if (k >= s->n - 1) { voice[v].g = 0; continue; }
            x += s->d[k] * voice[v].g; voice[v].pos += voice[v].step;
        }
        for (int v = 0; v < 4; v++) if (lp[v].g > .001f || lp[v].to > .001f) {
            Snd *s = &snd[lp[v].s];
            lp[v].g += (lp[v].to - lp[v].g) * .0004f;
            x += s->d[(int)lp[v].pos % s->n] * lp[v].g; lp[v].pos += lp[v].step;
            if (lp[v].pos >= s->n) lp[v].pos -= s->n;
        }
        o[i] = (int16_t)clampf(x * .5f, -32000, 32000);
    }
}
void plat_fx(const char *name, float loud, float pitch) {
    Snd *s = dev ? sound(name) : NULL;
    if (!s) return;
    SDL_LockAudioDevice(dev);
    int b = 0;
    for (int v = 0; v < NV; v++) if (voice[v].g <= 0) { b = v; break; }
    voice[b].s = (int)(s - snd); voice[b].pos = 0; voice[b].step = pow(2, pitch / 12); voice[b].g = loud;
    SDL_UnlockAudioDevice(dev);
}
void plat_loop(int slot, const char *name, float loud, float pitch) {
    Snd *s = dev ? sound(name) : NULL;
    if (!s) return;
    SDL_LockAudioDevice(dev);
    if (lp[slot].s != (int)(s - snd)) { lp[slot].s = (int)(s - snd); lp[slot].pos = 0; }
    lp[slot].to = loud; lp[slot].step = pow(2, pitch / 12);
    SDL_UnlockAudioDevice(dev);
}
void plat_buzz(int ms, float strength) { (void)ms; (void)strength; }

static void script_load(void);
int plat_init(int *w, int *h, int *turn) {
    *turn = 0; *w = W = 1334; *h = H = 750;
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO)) return -1;
    win = SDL_CreateWindow("Lost Pyramid", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED, W, H, SDL_WINDOW_RESIZABLE);
    ren = SDL_CreateRenderer(win, -1, SDL_RENDERER_PRESENTVSYNC);
    if (!ren) return -1;
    SDL_RenderSetLogicalSize(ren, W, H);
    tx = SDL_CreateTexture(ren, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING, W, H);
    SDL_AudioSpec sp = {.freq = 48000, .format = AUDIO_S16SYS, .channels = 1, .samples = 512, .callback = mix};
    dev = SDL_OpenAudioDevice(NULL, 0, &sp, NULL, 0);
    script_load();
    if (dev) { SDL_PauseAudioDevice(dev, 0); plat_loop(0, "oasis", .35f, 0); }
    return 0;
}
// PYRAMID_SCRIPT: fingers from a file, for tests without a window (with
// SDL_VIDEODRIVER=dummy). A line each, times in seconds, sideways coordinates:
//   T drag ID X0 Y0 X1 Y1 SECS    a finger comes down, moves, goes up
//   T shot NAME                   the picture, as NAME.ppm
//   T win                         out into the day
//   T before N                    stand before something: see -before in main.c
//   T gold N                      in the purse
//   T quit
static struct { float t, x0, y0, x1, y1, d; int id, kind; char name[40]; } act[200];
static int nact;
static float clock_;
static char want[40];
static void script(Input *in) {
    static Uint32 t0;
    if (!t0) t0 = SDL_GetTicks();
    clock_ = (SDL_GetTicks() - t0) / 1000.f;
    for (int i = 0; i < nact; i++) {
        float u = clock_ - act[i].t;
        if (act[i].kind == 0 && u >= 0 && u < act[i].d && in->n < 8) {
            u /= act[i].d;
            in->f[in->n++] = (Finger){100 + i, lerpf(act[i].x0, act[i].x1, u), lerpf(act[i].y0, act[i].y1, u)};
        }
        if (act[i].kind == 1 && u >= 0) { snprintf(want, sizeof want, "%s", act[i].name); act[i].kind = 9; }
        if (act[i].kind == 2 && u >= 0) quit = 1;
        if (act[i].kind == 3 && u >= 0) { G.state = ST_WON; G.st = 0; act[i].kind = 9; }
        if (act[i].kind == 4 && u >= 0) { stand_before(act[i].id); act[i].kind = 9; }
        if (act[i].kind == 5 && u >= 0) { G.gold = act[i].id; act[i].kind = 9; }
    }
}
static void script_load(void) {
    const char *p = getenv("PYRAMID_SCRIPT");
    FILE *f = p ? fopen(p, "r") : NULL;
    char l[200], w[20];
    while (f && fgets(l, sizeof l, f) && nact < 200) {
        float t; int n = 0;
        if (sscanf(l, "%f %19s %n", &t, w, &n) < 2) continue;
        act[nact].t = t;
        if (!strcmp(w, "drag") && sscanf(l + n, "%d %f %f %f %f %f", &act[nact].id, &act[nact].x0, &act[nact].y0, &act[nact].x1, &act[nact].y1, &act[nact].d) == 6) act[nact++].kind = 0;
        else if (!strcmp(w, "shot") && sscanf(l + n, "%39s", act[nact].name) == 1) act[nact++].kind = 1;
        else if (!strcmp(w, "quit")) act[nact++].kind = 2;
        else if (!strcmp(w, "win")) act[nact++].kind = 3;
        else if (!strcmp(w, "before") && sscanf(l + n, "%d", &act[nact].id) == 1) act[nact++].kind = 4;
        else if (!strcmp(w, "gold") && sscanf(l + n, "%d", &act[nact].id) == 1) act[nact++].kind = 5;
    }
    if (f) fclose(f);
}

void plat_poll(Input *in) {
    SDL_Event e;
    if (nact) { script(in); while (SDL_PollEvent(&e)) {} return; }
    while (SDL_PollEvent(&e)) {
        if (e.type == SDL_QUIT) quit = 1;
        if (e.type == SDL_MOUSEBUTTONDOWN && e.button.button == 1) { down = 1; mx = e.button.x; my = e.button.y; }
        if (e.type == SDL_MOUSEBUTTONUP && e.button.button == 1) down = 0;
        if (e.type == SDL_MOUSEBUTTONDOWN && e.button.button == 3) { look = !look; SDL_SetRelativeMouseMode(look); }
        if (e.type == SDL_MOUSEMOTION) { if (look) { in->mx += e.motion.xrel * .8f; in->my += e.motion.yrel * .8f; } else { mx = e.motion.x; my = e.motion.y; } }
        if (e.type == SDL_KEYDOWN && !e.key.repeat) switch (e.key.keysym.sym) {
            case SDLK_SPACE: in->jump = 1; break;
            case SDLK_m: in->map = 1; break;
            case SDLK_ESCAPE: in->esc = 1; if (look) { look = 0; SDL_SetRelativeMouseMode(0); } break;
            case SDLK_RETURN: in->enter = in->act = 1; break;
            case SDLK_e: in->act = 1; break;
            case SDLK_q: in->cat = 1; break;
            case SDLK_f: in->pet = 1; break;
        }
    }
    const Uint8 *k = SDL_GetKeyboardState(NULL);
    in->kx = k[SDL_SCANCODE_D] - k[SDL_SCANCODE_A]; in->ky = k[SDL_SCANCODE_S] - k[SDL_SCANCODE_W];
    in->mx += (k[SDL_SCANCODE_RIGHT] - k[SDL_SCANCODE_LEFT]) * 9; in->my += (k[SDL_SCANCODE_DOWN] - k[SDL_SCANCODE_UP]) * 5;
    in->duck = k[SDL_SCANCODE_C] || k[SDL_SCANCODE_LSHIFT];
    if (down) { in->n = 1; in->f[0] = (Finger){1, mx, my}; }
}
void plat_show(const uint8_t *p, int stride) {
    if (want[0]) {
        char n[60];
        snprintf(n, sizeof n, "%s.ppm", want);
        want[0] = 0;
        FILE *f = fopen(n, "wb");
        fprintf(f, "P6\n%d %d\n255\n", W, H);
        for (int i = 0; i < W * H; i++) { uint8_t q[3] = {p[i * 4 + 2], p[i * 4 + 1], p[i * 4]}; fwrite(q, 3, 1, f); }
        fclose(f);
        printf("%.1f s: %s; gold %d, act %d, at %.1f %.1f y %.2f, yaw %.0f, duck %.1f, state %d\n", clock_, n, G.gold, G.act, G.p.x / S, G.p.z / S, G.p.y, G.yaw * 57.3f, G.ducked, G.state);
    }
    SDL_UpdateTexture(tx, NULL, p, stride);
    SDL_RenderClear(ren);
    SDL_RenderCopy(ren, tx, NULL, NULL);
    SDL_RenderPresent(ren);
}
int plat_alone;
float plat_target(void) { return 0; }
int plat_done(void) { return quit; }
int plat_paused(void) { return 0; }
void plat_event(const char *l) { (void)l; }
const char *plat_save(void) { return nact ? "/dev/null" : "build/pyramid/save.txt"; }
int plat_threads(void) { return 6; }
void plat_turned(int t) { r_turn(0); (void)t; }
#endif
