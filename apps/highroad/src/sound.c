// Everything is made here, sample by sample, 10 ms at a time: nothing is a
// recording. The parts, in the order of this file:
//
//   struck things    sums of decaying sine waves: sheet metal, glass, bells,
//                    the music's electric piano and marimba
//   the room         eight delays that feed each other (a feedback network)
//   the car          the eight cylinders of a V8 firing into two exhaust
//                    pipes, the turbo, tyres, wind, what the road is made of
//   the others       motor and tyres of the nearest four, with the Doppler
//                    shift of their speed, and their horns
//   hits             metal, glass and a thump, as hard as it was
//   the passenger    a voice of four formants, hers or his, that reads the
//                    speech bubble
//   the music        four tunes, one for each hour, that follow the driving
//
// The way from the game is a ring of messages (sound_tell); the thread that
// plays never waits for anything but the speaker.
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>
#ifdef __linux__
#include <sound/asound.h>
#include <sys/ioctl.h>
#include <sys/syscall.h>
#endif

#include "sound.h"

#define FS SOUND_FS
#define B SOUND_B
#define PI 3.14159265358979f
#define TAU (2 * PI)
#define OTHERS 4

int sound_solo;
static float buf_dry[B], buf_wet[B];         // the block in the making: as it is, and what goes into the room
static float mus_dry[B], mus_wet[B];         // the same for the music

static uint32_t seed = 22222;
static inline float rnd(void) { seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return (seed >> 8) * (1.f / 16777216.f); }
static inline float hiss(void) { return 2 * rnd() - 1; }
static float hz(float m) { return 440 * powf(2, (m - 69) / 12); }
static inline float soft(float x) { x = clampf(x, -3, 3); return x * (27 + x * x) / (27 + 9 * x * x); }     // nearly tanh
static float glide(float *x, float to, float seconds) { return *x += (to - *x) * (1 - expf(-(float)B / FS / seconds)); }      // a block's step

// A filter that lets through what is below, around or above f.
typedef struct { float a, b; } Svf;
typedef struct { float k, a1, a2, a3; } Cut;
static Cut cut(float f, float q) {
    Cut c;
    float g = tanf(PI * clampf(f, 20, 20000) / FS);
    c.k = 1 / q; c.a1 = 1 / (1 + g * (g + c.k)); c.a2 = g * c.a1; c.a3 = g * c.a2;
    return c;
}
static inline float svf(Svf *s, const Cut *c, float x, float *band) {
    float v3 = x - s->b, v1 = c->a1 * s->a + c->a2 * v3, v2 = s->b + c->a2 * s->a + c->a3 * v3;
    s->a = 2 * v1 - s->a; s->b = 2 * v2 - s->b;
    *band = v1;
    return v2;                                                              // (above: x - k * band - below)
}
static inline float around(Svf *s, const Cut *c, float x) { float b; svf(s, c, x, &b); return b * c->k; }
static inline float below(Svf *s, const Cut *c, float x) { float b; return svf(s, c, x, &b); }
static inline float above(Svf *s, const Cut *c, float x) { float b, l = svf(s, c, x, &b); return x - c->k * b - l; }

// A saw without the overtones the samples cannot hold
static inline float saw(float *ph, float inc) {
    float p = *ph += inc;
    if (p >= 1) p = *ph -= 1;
    float y = 2 * p - 1;
    if (p < inc) { p /= inc; y -= p + p - p * p - 1; }
    else if (p > 1 - inc) { p = (p - 1) / inc; y -= p * p + p + p + 1; }
    return y;
}

// ---------------------------------------------------------------- messages

typedef struct { int id, kind, oncoming, across; float dist, closing, v; } Near;
typedef struct {
    Hear h;
    float rpm, throttle, speed, slip, wet, snow, turbo, charge, air, fly, spin, hit, land, scrape, damage;
    int shifted, surface, drift, kick, crashed, what, tunnel, near;
    Near other[OTHERS];
} Msg;

#define RING 32
static Msg ring[RING];
static unsigned put_, got_;
static Msg now_ = {.rpm = 1000};             // the last one
static double heard_at = -100;

static double clock_(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

void sound_tell(const Hear *h, const Car *c, const World *w) {
    unsigned p = __atomic_load_n(&put_, __ATOMIC_RELAXED);
    if (p - __atomic_load_n(&got_, __ATOMIC_ACQUIRE) >= RING) return;
    Msg *m = &ring[p % RING];
    memset(m, 0, sizeof *m);
    m->h = *h;
    m->rpm = c->rpm; m->throttle = h->phase == OVER ? 0 : c->throttle; m->speed = hypotf(c->vx, c->vy);
    for (int i = 0; i < 4; i++) {
        m->slip = fmaxf(m->slip, c->w[i].slip);
        if (c->w[i].surface > m->surface) m->surface = c->w[i].surface;
    }
    m->wet = c->wet; m->snow = c->snow; m->turbo = c->turbo; m->charge = c->drift ? c->charge : 0; m->drift = c->drift;
    m->air = c->air; m->fly = c->fly; m->spin = c->fly > 0 ? (abs(c->flips) + c->nods) / fmaxf(c->fly_all, 0.1f) : 0;
    m->hit = c->hit; m->what = c->hit_what; m->land = c->land; m->scrape = c->scrape; m->damage = c->damage;
    m->shifted = c->shifted; m->kick = c->kick; m->crashed = c->crashed; m->near = c->near;
    m->tunnel = w->gallery_n && (c->g.i - w->gallery + w->n) % w->n <= w->gallery_n;
    // whoever is nearest
    float ch = cosf(c->head), sh = sinf(c->head), vx = c->vx * ch - c->vy * sh, vy = c->vx * sh + c->vy * ch;
    for (int k = 0; k < OTHERS; k++) m->other[k] = (Near){.id = -1, .dist = 140};
    for (int i = 0; i < N_TRAFFIC; i++) {
        const Other *o = &c->other[i];
        if (!o->mark) continue;
        float dx = o->x - c->x, dy = o->y - c->y, d = hypotf(dx, dy) + 0.5f;
        if (d >= m->other[OTHERS - 1].dist) continue;
        float ox = o->loose > 0 ? o->vx : cosf(o->head) * fabsf(o->v), oy = o->loose > 0 ? o->vy : sinf(o->head) * fabsf(o->v);
        int k = OTHERS - 1;
        for (; k > 0 && m->other[k - 1].dist > d; k--) m->other[k] = m->other[k - 1];
        float ahead_ = dx * ch + dy * sh, across = -dx * sh + dy * ch;
        m->other[k] = (Near){i, o->kind, o->v < 0 && ahead_ > 0, fabsf(across) < 2.3f, d, ((vx - ox) * dx + (vy - oy) * dy) / d, hypotf(ox, oy)};
    }
    __atomic_store_n(&put_, p + 1, __ATOMIC_RELEASE);
}

// ---------------------------------------------------------------- struck things

#define VOICES 44
#define MODES 24                             // a multiple of 4
typedef struct {
    float re[MODES], im[MODES], rr[MODES], ri[MODES], amp[MODES];
    int n, wait, age, attack, music;
    float dry, wet, trem;
} Struck;
static Struck struck[VOICES];

static Struck *strike(int wait, float dry, float wet, int music) {
    Struck *v = struck;
    for (Struck *q = struck; q < struck + VOICES; q++) {
        if (!q->n) { v = q; break; }
        if (q->age > v->age) v = q;
    }
    memset(v, 0, sizeof *v);
    v->wait = wait; v->dry = dry; v->wet = wet; v->music = music;
    return v;
}
static void mode(Struck *v, float f, float t60, float amp) {
    if (v->n >= MODES || f > 15000) return;
    int i = v->n++;
    float w = TAU * f / FS, p = TAU * rnd(), d = powf(10, -3 / (t60 * FS));
    v->re[i] = cosf(p); v->im[i] = sinf(p); v->rr[i] = cosf(w) * d; v->ri[i] = sinf(w) * d; v->amp[i] = amp;
}

static void epiano(float note, float loud, int wait) {
    static const float R[6] = {1, 2, 3, 4, 5, 13.4f}, A[6] = {1, .34f, .16f, .06f, .03f, .06f};
    Struck *v = strike(wait, 0.8f, 0.5f, 1);
    float f = hz(note), high = powf(262 / f, 0.5f);
    for (int i = 0; i < 6; i++) mode(v, f * R[i] * (1 + 0.0008f * hiss()), high * (i == 5 ? 0.3f : 2.2f / (1 + 0.6f * i)), loud * A[i] * 0.22f);
    v->attack = 100; v->trem = 0.12f;
}
static void marimba(float note, float loud, int wait) {
    static const float R[4] = {1, 3.98f, 9.2f, 16}, A[4] = {1, .28f, .09f, .03f};
    Struck *v = strike(wait, 0.9f, 0.45f, 1);
    float f = hz(note), high = powf(262 / f, 0.7f);
    for (int i = 0; i < 4; i++) mode(v, f * R[i], high * 0.75f / (1 + 1.2f * i), loud * A[i] * 0.34f);
    v->attack = 30;
}
static void bell(float note, float loud, int wait, float t, int music) {
    static const float R[6] = {1, 2.0f, 2.99f, 4.1f, 5.43f, 6.8f}, A[6] = {1, .42f, .20f, .10f, .04f, .02f};
    Struck *v = strike(wait, 0.7f, 0.7f, music);
    float f = hz(note);
    for (int i = 0; i < 6; i++) mode(v, f * R[i] * (1 + 0.001f * hiss()), t / (1 + 0.55f * i), loud * A[i] * 0.16f);
    v->attack = 40;
}
// Sheet metal: many tones that have nothing to do with each other
static void metal(float loud, float low, float high, float t, int wait) {
    Struck *v = strike(wait, 0.85f, 0.35f, 0);
    for (int i = 0; i < MODES; i++) {
        float u = (i + rnd()) / MODES, f = low * powf(high / low, u);
        mode(v, f, t * (0.4f + 0.9f * rnd()) * powf(low / f, 0.35f), loud * 0.14f * (0.35f + rnd()) * powf(low / f, 0.25f));
    }
    v->attack = 24;
}
static void glass(float loud, int wait) {
    Struck *v = strike(wait, 0.7f, 0.5f, 0);
    float f = 1700 + 2300 * rnd();
    for (int i = 0; i < 4; i++) mode(v, f * (1 + i * (0.38f + 0.3f * rnd())), 0.05f + 0.16f * rnd(), loud * 0.10f / (1 + 0.5f * i));
}

static void struck_block(Struck *v) {
    int from = v->wait;
    if (from >= B) { v->wait -= B; return; }
    v->wait = 0;
    float y[B] = {0};
    int len = B - from;
    for (int g = 0; g < v->n; g += 4) {      // four at a time, which the compiler makes one of
        float *re = v->re + g, *im = v->im + g, *rr = v->rr + g, *ri = v->ri + g, *a = v->amp + g;
        for (int i = from; i < B; i++) {
            float s = 0;
            for (int k = 0; k < 4; k++) {
                float t = re[k] * rr[k] - im[k] * ri[k];
                im[k] = re[k] * ri[k] + im[k] * rr[k]; re[k] = t;
                s += t * a[k];
            }
            y[i] += s;
        }
    }
    float e = 0;
    for (int i = 0; i < v->n; i++) e = fmaxf(e, v->amp[i] * hypotf(v->re[i], v->im[i]));
    float t0 = 1 + v->trem * sinf(TAU * 5.2f * v->age / FS), *dry = v->music ? mus_dry : buf_dry, *wet = v->music ? mus_wet : buf_wet;
    for (int i = from; i < B; i++) {
        int a = v->age + i - from;
        float s = y[i] * t0 * (a < v->attack ? (float)a / v->attack : 1);
        dry[i] += s * v->dry; wet[i] += s * v->wet;
    }
    v->age += len;
    if (e < 1e-5f) v->n = 0;
}

// Noise that comes and goes: crunches, cymbals, splashes, wind of a passing thing
typedef struct { float loud, up, down, f0, f1, q, dry, wet; int age, len, wait, high, music; Svf s; } Puff;
#define PUFFS 28
static Puff puffs[PUFFS];
static void puff(float loud, float up, float down, float f0, float f1, float q, int wait, float wet, int high, int music) {
    Puff *p = puffs;
    for (Puff *v = puffs; v < puffs + PUFFS; v++) { if (!v->len) { p = v; break; } if (v->age > p->age) p = v; }
    *p = (Puff){loud, up, down, f0, f1, q, 1, wet, 0, (int)((up + down * 5) * FS), wait, high, music, {0, 0}};
}
static void puff_block(Puff *p) {
    int from = p->wait;
    if (from >= B) { p->wait -= B; return; }
    p->wait = 0;
    float *dry = p->music ? mus_dry : buf_dry, *wet = p->music ? mus_wet : buf_wet;
    for (int at = from; at < B; at += 96) {
        float t = (float)p->age / FS, e = t < p->up ? t / p->up : expf(-(t - p->up) / p->down), t1 = t + 96.f / FS;
        float e1 = t1 < p->up ? t1 / p->up : expf(-(t1 - p->up) / p->down), u = clampf(t / (p->up + p->down * 2), 0, 1);
        Cut c = cut(p->f0 * powf(p->f1 / p->f0, u), p->q);
        int n = B - at < 96 ? B - at : 96;
        for (int i = 0; i < n; i++) {
            float x = hiss(), y = p->high ? above(&p->s, &c, x) : p->q > 0.8f ? around(&p->s, &c, x) * 1.6f : below(&p->s, &c, x);
            y *= p->loud * (e + (e1 - e) * i / 96);
            dry[at + i] += y; wet[at + i] += y * p->wet;
        }
        p->age += n;
    }
    if (p->age >= p->len) p->len = 0;
}

// A drum skin: a sine that falls to its pitch
typedef struct { float loud, f, fall, tf, down, click, drive, ph; int on, age, wait, music; } Drum;
#define DRUMS 12
static Drum drums[DRUMS];
static void drum(float loud, float f, float fall, float tf, float down, float click, float drive, int wait, int music) {
    Drum *d = drums;
    for (Drum *v = drums; v < drums + DRUMS; v++) { if (!v->on) { d = v; break; } if (v->age > d->age) d = v; }
    *d = (Drum){loud, f, fall, tf, down, click, drive, 0, 1, 0, wait, music};
}
static void drum_block(Drum *d) {
    int from = d->wait;
    if (from >= B) { d->wait -= B; return; }
    d->wait = 0;
    float *dry = d->music ? mus_dry : buf_dry, *wet = d->music ? mus_wet : buf_wet;
    float t = (float)d->age / FS, fall = expf(-t / d->tf), kf = expf(-1 / (d->tf * FS)), e = expf(-t / d->down), ke = expf(-1 / (d->down * FS));
    for (int i = from; i < B; i++, d->age++) {
        d->ph += (d->f + d->fall * fall) / FS;
        if (d->ph >= 1) d->ph -= 1;
        float a = d->age < 48 ? d->age / 48.f : 1, y = soft(sinf(TAU * d->ph) * d->drive) * e * a;
        if (d->age < 200) y += d->click * hiss() * (1 - d->age / 200.f);
        y *= d->loud;
        fall *= kf; e *= ke;
        dry[i] += y; wet[i] += y * 0.12f;
    }
    if (e < 1e-4f) d->on = 0;
}

// ---------------------------------------------------------------- the room

#define CH 8
#define DL (1 << 13)
typedef struct { float d[CH][DL], lp[CH], hp, hx; int len[CH], at; float g[CH]; } Room;
static Room room[2];                         // the music's; the road's: short, but a gallery is a gallery
static void room_init(Room *r, float shortest, float rt) {
    for (int c = 0; c < CH; c++) {
        float s = shortest * powf(2.3f, (c + 0.4f * rnd()) / CH);
        r->len[c] = (int)(s * FS) | 1;
        r->g[c] = powf(10, -3 * s / rt);
    }
}
static void room_block(Room *r, const float *in, float *out, float loud, float damp) {
    static const float SIGN[CH] = {1, -1, 1, 1, -1, 1, -1, -1};
    for (int i = 0; i < B; i++) {
        float x[CH], y = 0;
        for (int c = 0; c < CH; c++) {
            float v = r->d[c][(r->at - r->len[c]) & (DL - 1)];
            r->lp[c] += damp * (v - r->lp[c]);
            x[c] = r->lp[c] * r->g[c];
            y += v * SIGN[c];
        }
        for (int h = 1; h < CH; h *= 2)      // everything into everything
            for (int c = 0; c < CH; c += 2 * h)
                for (int k = c; k < c + h; k++) { float a = x[k], b = x[k + h]; x[k] = a + b; x[k + h] = a - b; }
        for (int c = 0; c < CH; c++) r->d[c][r->at] = x[c] * 0.35355339f + in[i] * SIGN[(c * 3 + 1) % CH];
        r->at = (r->at + 1) & (DL - 1);
        y *= 0.35f;
        r->hp = 0.98f * (r->hp + y - r->hx); r->hx = y;     // no rumble
        out[i] += r->hp * loud;
    }
}

// ---------------------------------------------------------------- the car

#define PIPE 1024
static struct {
    float rpm, thr, v, new_, slip, turbo, spool, shut, wind, gust, rough, wet, tunnel, scrape, spin;
    double turn;                             // of the crankshaft, 0..1 over two rounds
    struct { float y1, y2, d[PIPE], lp; int at; Svf body[3]; } pipe[2];
    float late[8], dc, dx, lid1, lid2;
    float ph[6], pebble, kerb;
    Svf air, gale[2], sq[3], road, hum, blow;
} E;

static void car_block(const Msg *m) {
    float dt = (float)B / FS, r0 = E.rpm, t0 = E.thr;
    glide(&E.rpm, m->rpm, 0.030f);
    if (m->shifted) E.shut = 0.09f;
    E.shut = fmaxf(0, E.shut - dt);
    float was = E.thr, load = E.shut > 0 ? 0 : clampf(m->throttle, 0, 1);
    if (m->air > 0.1f || m->fly > 0) load = fmaxf(load, 0.5f);              // the wheels are free: it howls
    glide(&E.thr, load, 0.035f);
    glide(&E.v, m->speed, 0.10f);
    glide(&E.tunnel, m->tunnel, 0.25f);
    float shy = powf(clampf(E.rpm / 7500, 0, 1.1f), 0.8f), loud;
    // An engine is the first thing to tire the ear. So it is in front when it
    // has something to say (the foot goes down, a gear changes) and steps back
    // when it only runs on, the further the faster: there the wind has the word.
    E.new_ = fminf(1, E.new_ + fabsf(E.rpm - r0) / 1100 + fabsf(E.thr - t0) * 0.5f) * expf(-dt / 2.5f);
    loud = (0.125f + 0.055f * E.thr) * (0.50f + 0.50f * E.new_) * (1 - 0.25f * clampf(E.v / 70, 0, 1));

    // --- eight cylinders. Which of the two pipes each one fires into goes
    // left right left right right left right left: no pipe gets its pulses
    // evenly, and that is the burble. Its tone lies at halves of the
    // crankshaft's speed, an octave and more under the firing itself.
    // It turns slower than the needle says: 8000 on the dial sound like 5000.
    static const char SIDE[8] = {0, 1, 0, 1, 1, 0, 1, 0};
    static const float LONG[2] = {0.0074f, 0.0066f};                        // there and back, seconds
    Cut body[3] = {cut(170 + 90 * shy, 1.1f), cut(410 + 170 * shy, 1.3f), cut(860 + 260 * shy, 1.2f)};
    float g1 = 0.9f, g2 = 0.75f + 0.35f * E.thr, g3 = 0.22f + 0.38f * E.thr, dirt = 0.03f + 0.09f * E.thr;
    float tau = 0.00105f - 0.00035f * E.thr, k = expf(-1 / (tau * FS)), drive = 1.0f + 0.9f * E.thr;
    float lid = 1 - expf(-TAU * (850 + 900 * E.thr + 350 * shy) / FS);      // foot off: it closes its mouth
    float pops = m->throttle < 0.12f && E.rpm > 3300 && m->speed > 12 ? 9.f / FS : 0;
    for (int i = 0; i < B; i++) {
        float u = (float)i / B, rpm = 350 + 0.58f * (r0 + (E.rpm - r0) * u), thr = t0 + (E.thr - t0) * u, y = 0, fire[2] = {0, 0};
        double a = E.turn;
        E.turn += rpm / 120 / FS;
        for (int c = 0; c < 8; c++) {
            double at = (c + 0.5 + E.late[c]) / 8;
            if (a >= at || E.turn < at) continue;
            fire[(int)SIDE[c]] += (0.84f + 0.04f * (c * 3 % 5) + 0.07f * hiss()) * (0.50f + 0.50f * thr);       // no two alike
            E.late[c] = 0.035f * hiss();                                    // nor quite on time
        }
        if (E.turn >= 1) E.turn -= 1;
        for (int p = 0; p < 2; p++) {
            if (pops > 0 && rnd() < pops) fire[p] += 0.8f + 1.4f * rnd();   // what burns late burns in the pipe
            // the valve opens: a pulse with a round top
            float *y1 = &E.pipe[p].y1, *y2 = &E.pipe[p].y2;
            *y1 = *y1 * k + fire[p] * (1 - k) * 9; *y2 = *y2 * k + *y1 * (1 - k) * 3;
            float x = *y2 * (1 + dirt * 3 * hiss());                        // it hisses only while it blows
            // the pipe: what comes back from its open end is upside down and duller
            int at = E.pipe[p].at, len = (int)(LONG[p] * FS);
            float back = E.pipe[p].d[(at - len) & (PIPE - 1)];
            E.pipe[p].lp += 0.22f * (back - E.pipe[p].lp);
            float o = x - 0.55f * E.pipe[p].lp;
            E.pipe[p].d[at] = o; E.pipe[p].at = (at + 1) & (PIPE - 1);
            float b0 = around(&E.pipe[p].body[0], &body[0], o), b1 = around(&E.pipe[p].body[1], &body[1], o), b2 = around(&E.pipe[p].body[2], &body[2], o);
            y += (0.25f * o + g1 * b0 + g2 * b1 + g3 * b2) * (p ? 0.90f : 1);
        }
        E.dc = 0.992f * (E.dc + y - E.dx); E.dx = y;
        // the silencer, after all that makes overtones
        E.lid1 += lid * (soft(E.dc * drive) - E.lid1); E.lid2 += lid * (E.lid1 - E.lid2);
        y = !sound_solo || sound_solo & 2 ? E.lid2 * loud * 1.5f : 0;
        buf_dry[i] += y; buf_wet[i] += y * (0.08f + 0.8f * E.tunnel);
    }

    // --- the turbo: a breath, never a whistle (a tone that stays is what gets on the nerves),
    // a sigh when the foot comes off, and on a boost a roar
    float want = m->turbo > 0 ? 1 : 0.62f * m->throttle * shy, s0 = E.spool;
    glide(&E.spool, want, want > E.spool ? 0.28f : 0.10f);
    if ((was > 0.55f && load < 0.2f && s0 > 0.3f)) puff(0.12f * s0, 0.014f, 0.11f, 1900, 600, 1.0f, 0, 0.2f, 0, 0);
    float b0 = E.turbo;
    glide(&E.turbo, m->turbo > 0, m->turbo > 0 ? 0.05f : 0.20f);
    Cut air = cut(320 + 560 * E.spool, 0.8f);
    float sq0 = E.slip;
    // --- the tyres
    float dry_ = 1 - 0.85f * fmaxf(m->wet, m->snow), up = m->air > 0 || m->fly > 0;
    glide(&E.slip, !up && m->speed > 5 && m->surface == ASPHALT ? clampf((m->slip - 0.95f) * 0.9f, 0, 1) * dry_ : 0, 0.045f);
    float sf = 430 + 2.6f * fminf(E.v, 60) + 55 * E.slip + 28 * sinf(E.gust * 9), sn = 0;
    Cut c0 = cut(sf * 1.5f, 3.5f), c1 = cut(sf * 2.4f, 3.5f);
    glide(&E.wet, !up ? fmaxf(m->wet, 0.4f * m->snow) * clampf(E.v / 45, 0, 1) : 0, 0.1f);
    glide(&E.rough, !up && m->surface != ASPHALT ? clampf(E.v / 30, 0, 1) * (m->surface == GRASS ? 1 : 0.7f) : 0, 0.03f);
    // --- the wind over the open roof
    E.gust += dt * (0.8f + 0.5f * rnd());
    float blow = clampf(E.v / 80, 0, 1.2f), gust = 0.8f + 0.2f * sinf(E.gust * 2.1f) * sinf(E.gust * 0.73f);
    float w0 = E.wind;
    glide(&E.wind, blow * blow * gust * (1 - 0.3f * E.tunnel) * 0.16f, 0.15f);
    Cut gale = cut(300 + 520 * blow, 0.7f), hush = cut(1100 + 700 * blow, 0.8f), road = cut(m->surface == GRASS ? 420 : 750, 1.1f), splash = cut(1300, 0.45f), hum = cut(260 + 3 * E.v, 1.2f);
    glide(&E.scrape, m->scrape > 0.1f ? 1 : 0, 0.05f);
    glide(&E.spin, m->spin, 0.05f);
    int fxs = !sound_solo || sound_solo & 4;
    for (int i = 0; i < B; i++) {
        float u = (float)i / B, n = hiss(), y = 0;
        float roar = b0 + (E.turbo - b0) * u;
        if (!sound_solo || sound_solo & 2) y += around(&E.air, &air, n) * (0.03f * E.spool * E.spool + 0.34f * roar);
        if (fxs) {
            float sq = sq0 + (E.slip - sq0) * u;
            if (sq > 0.002f) {
                sn += 0.02f * (hiss() - sn);                                // rubber: it sticks and lets go, never twice the same way
                float f = sf * (1 + 0.5f * sn) / FS, t = 0.5f * saw(&E.ph[1], f) + 0.4f * saw(&E.ph[2], f * 1.337f);
                float r = around(&E.sq[0], &c0, t + 0.6f * n) + 0.45f * around(&E.sq[1], &c1, t + 0.8f * n);
                y += soft(r * 1.5f) * sq * 0.20f;
            }
            float w = w0 + (E.wind - w0) * u;
            y += below(&E.gale[0], &gale, n) * w * 1.9f + around(&E.gale[1], &hush, n) * w * 0.55f;
            y += around(&E.hum, &hum, hiss()) * 0.10f * blow * !up;           // tyres on tar
            if (E.wet > 0.01f) y += around(&E.blow, &splash, n) * E.wet * 0.13f;
            if (E.rough > 0.01f) {
                // stones and tufts, the denser the faster
                if (rnd() < (40 + 9 * E.v) / FS) E.pebble = 2 * hiss();
                E.pebble *= 0.93f;
                E.kerb += E.v / 1.1f / FS; if (E.kerb >= 1) E.kerb -= 1;
                float thud = m->surface == SHOULDER ? 1.6f * expf(-E.kerb * 9) * sinf(TAU * 95 / fmaxf(E.v / 1.1f, 1) * E.kerb) : 0;
                y += (around(&E.road, &road, E.pebble * 1.5f + 0.25f * n) * 0.48f + thud * 0.24f) * E.rough;
            }
            if (E.scrape > 0.01f) y += soft(3 * around(&E.sq[2], &c1, n + 0.7f * saw(&E.ph[3], 311.f / FS))) * 0.16f * E.scrape;
            if (E.spin > 0.05f) {                                             // whoosh, whoosh: over and over
                E.ph[4] += E.spin / FS; if (E.ph[4] >= 1) E.ph[4] -= 1;
                float z = 0.5f - 0.5f * cosf(TAU * E.ph[4]);
                y += E.gale[0].b * z * z * 0.7f;
            }
        }
        buf_dry[i] += y; buf_wet[i] += y * (0.08f + 0.6f * E.tunnel);
    }
}

// ---------------------------------------------------------------- the others

static struct { int id, kind, horn_on; float loud, tone, d, near, horn, ph[4]; Svf s[2], h; } O[OTHERS];

static void others_block(const Msg *m) {
    for (int k = 0; k < OTHERS; k++) {
        // the same car stays in the same place here as long as it is near
        const Near *n = NULL;
        for (int j = 0; j < OTHERS && O[k].id >= 0; j++) if (m->other[j].id == O[k].id) n = &m->other[j];
        if (!n && O[k].loud < 1e-3f) {
            O[k].id = -1;
            for (int j = 0; j < OTHERS && !n; j++) {
                int taken = m->other[j].id < 0;
                for (int q = 0; q < OTHERS; q++) taken |= O[q].id == m->other[j].id;
                if (!taken) n = &m->other[j], O[k].id = n->id, O[k].kind = n->kind, O[k].tone = 0, O[k].horn = 0, O[k].horn_on = 0;
            }
        }
        if (O[k].id < 0) continue;
        int big = O[k].kind == TRUCK || O[k].kind == COACH || O[k].kind == TRACTOR;
        float shift = O[k].tone > 0 ? O[k].tone : 1, l0 = O[k].loud, want = 0;
        if (n) {
            float t = 343 / (343 - clampf(n->closing, -150, 150));          // Doppler
            shift = O[k].tone == 0 ? t : shift + (t - shift) * 0.35f;
            want = (big ? 1.7f : 1) * clampf((n->v + 0.4f * fabsf(n->closing)) / 38, 0.25f, 2.2f) / (1 + n->dist * n->dist / 55);
            if (n->oncoming && n->across && n->closing > 25 && n->dist < n->closing * 1.7f && !O[k].horn_on) O[k].horn = big ? 1.1f : 0.75f, O[k].horn_on = 1;
            if (!n->oncoming && m->near && n->dist < 9 && !O[k].horn_on) O[k].horn = 0.45f, O[k].horn_on = 1;       // that was close
            O[k].near = 1 / (1 + n->dist / 14);
        }
        O[k].tone = shift;
        glide(&O[k].loud, want, n ? 0.022f : 0.10f);
        float h0 = O[k].horn > 0 ? fminf(1, O[k].horn * 12) : 0;
        O[k].horn = fmaxf(0, O[k].horn - (float)B / FS);
        float h1 = O[k].horn > 0 ? fminf(1, O[k].horn * 12) : 0, tall = big ? 1 : 1.7f;
        float f = (big ? 44 : 74) * (0.8f + 0.06f * (O[k].id % 7)) * shift / FS, ha = (big ? 185 : 330) * shift / FS, hb = (big ? 220 : 392) * shift / FS;
        Cut air = cut(clampf((big ? 380 : 540) * shift * shift, 100, 2600), 0.8f), mot = cut(380 * tall * shift, 0.9f), hc = cut(1150 * shift, 0.8f);
        for (int i = 0; i < B; i++) {
            float l = l0 + (O[k].loud - l0) * i / B, y = (around(&O[k].s[0], &air, hiss()) * 2.1f + below(&O[k].s[1], &mot, saw(&O[k].ph[0], f) + 0.6f * saw(&O[k].ph[1], f * 2.01f)) * 0.55f) * l * 0.31f;
            if (h0 + h1 > 0) {
                float h = h0 + (h1 - h0) * i / B;
                y += below(&O[k].h, &hc, soft(1.6f * (saw(&O[k].ph[2], ha) + saw(&O[k].ph[3], hb)))) * h * O[k].near * 0.30f;
            }
            buf_dry[i] += y; buf_wet[i] += y * 0.22f;
        }
    }
}

// ---------------------------------------------------------------- hits

static float duck;                           // how much the music gives way

static void crash(float v) {
    float a = clampf(v / 22, 0.55f, 1.15f);
    drum(0.75f * a, 46, 170, 0.045f, 0.20f, 0.6f, 2.6f, 0, 0);
    metal(0.95f * a, 130, 2300, 0.70f, 0);
    metal(0.62f * a, 240, 3600, 0.38f, 1500 + rnd() * 1500);
    metal(0.45f * a, 110, 1800, 0.9f, 5200 + rnd() * 3000);
    puff(0.80f * a, 0.002f, 0.085f, 3300, 420, 0.6f, 0, 0.3f, 0, 0);
    for (int i = 0; i < 4; i++) puff(0.38f * a * (0.5f + rnd()), 0.002f, 0.030f + 0.02f * rnd(), 1700 + 1400 * rnd(), 500, 0.9f, (int)((0.03f + 0.05f * i + 0.04f * rnd()) * FS), 0.25f, 0, 0);
    for (int i = 0; i < 9; i++) glass(0.6f * a * (0.4f + 0.7f * rnd()), (int)((0.04f + 0.9f * rnd() * rnd()) * FS));
    duck = 1;
}
static void bump(float v, int what) {
    float a = clampf(0.25f + v / 14, 0, 1);
    drum(0.55f * a, 62, 120, 0.030f, 0.11f, 0.4f, 1.8f, 0, 0);
    puff(0.40f * a, 0.002f, 0.040f, 2200, 400, 0.6f, 0, 0.2f, 0, 0);
    if (what != HIT_TREE) metal(0.55f * a, what == HIT_RAIL ? 300 : 170, what == HIT_RAIL ? 3000 : 2200, what == HIT_RAIL ? 0.55f : 0.28f, 0);
    if (v > 7) for (int i = 0; i < 3; i++) glass(0.35f * a * rnd(), (int)((0.03f + 0.3f * rnd()) * FS));
    duck = fmaxf(duck, 0.5f * a);
}
static void touchdown(float v, int hard) {
    float a = clampf(v / 7, 0.2f, 1);
    drum(0.6f * a, 52, 90, 0.03f, 0.12f, 0.25f, 1.7f, 0, 0);
    puff(0.26f * a, 0.003f, 0.06f, 1500, 350, 0.6f, 0, 0.15f, 0, 0);
    if (hard) {                              // on its wheels again, and what has come loose
        metal(0.6f, 200, 3000, 0.35f, 300);
        metal(0.3f, 300, 4200, 0.25f, 9000); drum(0.3f, 60, 70, 0.03f, 0.09f, 0.2f, 1.5f, 8800, 0);
        metal(0.16f, 700, 5600, 0.5f, 15500);
    }
}

// ---------------------------------------------------------------- the passenger's voice

// It reads the bubble by the letter, and not by the book: English as heard
// from the back seat. Vowels are three formants (after Peterson and Barney's
// women; a man's lie a sixth lower), and everything glides from one sound into the next.
enum { AH, AE, EH, EE, IH, AW, UU, OO, UH, ER_, V_N, V_L, V_R, V_W };
static const float FORM[14][3] = {{850, 1220, 2810}, {860, 2050, 2850}, {610, 2330, 2990}, {310, 2790, 3310}, {430, 2480, 3070}, {590, 920, 2710}, {470, 1160, 2680},
    {370, 950, 2670}, {760, 1400, 2780}, {500, 1640, 1960}, {280, 1250, 2500}, {380, 1150, 2900}, {340, 1250, 1750}, {310, 750, 2400}};
static const float FAMP[14][3] = {{1, .60f, .22f}, {1, .50f, .26f}, {1, .42f, .28f}, {1, .30f, .30f}, {1, .36f, .28f}, {1, .62f, .10f}, {1, .40f, .12f},
    {1, .38f, .08f}, {1, .55f, .20f}, {1, .50f, .34f}, {.6f, .10f, .06f}, {.7f, .25f, .10f}, {.7f, .35f, .25f}, {.7f, .25f, .04f}};
typedef struct { signed char from, to; float len, tone, noise, nf; int stress, end; } Sound;       // tone, noise: how loud each is; nf: where the noise lies
#define SOUNDS 72
static struct {
    Sound s[SOUNDS];
    int n, at, style, ask, him;
    float t, all, done, f[3], a[3], tone, noise, nf, pitch, ph, jit, vib, loud, base;
    Svf form[4], fric;
    float tilt;
} V = {.f = {700, 1300, 2800}, .a = {1, .5f, .2f}, .nf = 3000};

static void sound_(int from, int to, float len, float tone, float noise, float nf) {
    if (V.n < SOUNDS) V.s[V.n++] = (Sound){from, to, len, tone, noise, nf, 0, 0};
}
static int vowel_(char c) { return c == 'A' || c == 'E' || c == 'I' || c == 'O' || c == 'U'; }

static void read_word(const char *w, int n) {
    int first = V.n, vowels = 0;
    for (int i = 0; i < n; i++) vowels += vowel_(w[i]) && !(i && vowel_(w[i - 1]));
#define IS(s) (n == (int)strlen(s) && !strncmp(w, s, n))
#define AT(s) (i + (int)strlen(s) <= n && !strncmp(w + i, s, strlen(s)))
    if (IS("I") || IS("EYE")) { sound_(AH, IH, .17f, 1, 0, 0); goto end; }
    if (IS("THE")) { sound_(V_L, UH, .05f, .5f, .10f, 5000); sound_(UH, UH, .06f, .9f, 0, 0); goto end; }
    if (IS("ARE") || IS("OUR")) { sound_(AH, ER_, .15f, 1, 0, 0); goto end; }
    if (IS("WE") || IS("HE") || IS("ME") || IS("SHE")) vowels = 9;             // (its e is said)
    for (int i = 0; i < n; i++) {
        char c = w[i];
        if (vowel_(c) || (c == 'Y' && i > 0 && !vowel_(w[i + 1 < n ? i + 1 : i]))) {
            int same = 1;
            while (i + same < n && w[i + same] == c) same++;                    // AAAAAH, WHEEE
            float more = same > 2 ? 0.10f * (same - 1) : 0;
            int a = UH, b = UH, eat = same;
            float len = .10f;
            int magic = i + 2 == n - 1 && w[n - 1] == 'E' && !vowel_(w[i + 1]) && vowels == 2;      // GATE, TIME, ROPE
            if (c == 'O' && same >= 2) a = b = OO, len = .13f;
            else if (c == 'E' && same >= 2) a = b = EE, len = .13f;
            else if (AT("EA") || AT("IE")) a = b = EE, len = .12f, eat = 2;
            else if (AT("IGH")) a = AH, b = IH, len = .15f, eat = 3;
            else if (AT("OU") || AT("OW")) { a = AH; b = UU; len = .15f; eat = 2; if (n == 3 && w[0] == 'Y') a = b = OO; }
            else if (AT("AI") || AT("AY") || AT("EY")) a = EH, b = IH, len = .15f, eat = 2;
            else if (AT("OA")) a = AW, b = UU, len = .15f, eat = 2;
            else if (AT("ER") || AT("IR") || AT("UR")) a = b = ER_, len = .11f, eat = 2;
            else if (AT("AR") || AT("OR")) a = c == 'A' ? AH : AW, b = ER_, len = .14f, eat = 2;
            else if (AT("ALL")) a = b = AW, len = .13f, eat = 1;
            else if (c == 'E' && i == n - 1 && vowels > 1 && vowels < 9) { continue; }              // not said
            else if (c == 'A') a = magic ? EH : same > 2 || n == 1 ? AH : AE, b = magic ? IH : a, len = magic ? .15f : .11f;
            else if (c == 'E') a = b = i == n - 1 ? EE : EH;
            else if (c == 'I') a = magic ? AH : IH, b = IH, len = magic ? .16f : .08f;
            else if (c == 'O') a = AW, b = magic || i == n - 1 || same > 2 ? UU : AW, len = .13f;
            else if (c == 'U') a = b = UH;
            else if (c == 'Y') { if (vowels) a = b = EE; else a = AH, b = IH, len = .17f; }
            sound_(a, b, len + more, 1, 0, 0);
            i += eat - 1;
            continue;
        }
        if (i && w[i - 1] == c && c != 'H') continue;                             // LL is one L
        if (AT("TH")) sound_(V_L, V_L, .055f, .4f, .10f, 5200), i++;
        else if (AT("SH")) sound_(IH, IH, .09f, 0, .55f, 2700), i++;
        else if (AT("CH")) sound_(IH, IH, .04f, 0, 0, 2700), sound_(IH, IH, .06f, 0, .6f, 2900), i++;
        else if (AT("CK") || AT("NG")) { if (c == 'N') sound_(V_N, V_N, .07f, .6f, 0, 0); else sound_(UH, UH, .045f, 0, 0, 1800), sound_(UH, UH, .02f, 0, .55f, 1900); i++; }
        else if (AT("WH")) sound_(V_W, V_W, .05f, .7f, .06f, 900), i++;
        else if (c == 'M' || c == 'N') sound_(V_N, V_N, .065f, .65f, 0, 0);
        else if (c == 'L') sound_(V_L, V_L, .055f, .75f, 0, 0);
        else if (c == 'R') sound_(V_R, V_R, .055f, .75f, 0, 0);
        else if (c == 'W' || c == 'U') sound_(V_W, V_W, .05f, .7f, 0, 0);
        else if (c == 'Y' || c == 'J') sound_(EE, EE, .045f, .7f, c == 'J' ? .25f : 0, 2800);
        else if (c == 'S' || c == 'Z' || c == 'X') sound_(IH, IH, .085f, c == 'Z' ? .3f : 0, .42f, 6200);
        else if (c == 'F' || c == 'V') sound_(UH, UH, .065f, c == 'V' ? .4f : 0, .16f, 4200);
        else if (c == 'H') { if (i < n - 1) sound_(UH, UH, .05f, .1f, .22f, 1500); }
        else if (c == 'B' || c == 'D' || c == 'G') sound_(V_N, V_N, .04f, .16f, 0, 0), sound_(UH, UH, .014f, .5f, .25f, c == 'B' ? 700 : c == 'D' ? 3400 : 1900);
        else if (c == 'P' || c == 'T' || c == 'K' || c == 'C' || c == 'Q') sound_(UH, UH, .048f, 0, 0, 0), sound_(UH, UH, .024f, 0, .6f, c == 'P' ? 900 : c == 'T' ? 4300 : 2000);
    }
end:
    for (int i = first; i < V.n; i++) if (V.s[i].tone >= 1) { V.s[i].stress = 1; break; }
}

static void speak(const char *line, int style) {
    V.n = V.at = 0; V.t = 0; V.him = style >> 2 & 1; V.style = style &= 3; V.ask = 0; V.done = 0;
    char w[40];
    int n = 0;
    for (const char *p = line;; p++) {
        if (*p >= 'A' && *p <= 'Z') { if (n < 39) w[n++] = *p; continue; }
        if (*p == '\'') continue;
        if (n) read_word(w, n), n = 0;
        if (*p == '.' || *p == '!' || *p == '?' || *p == ',') {
            if (V.n) { for (int i = V.n - 1; i >= 0; i--) if (V.s[i].tone >= 1) { V.s[i].len *= 1.55f; V.s[i].end = 1; break; } }
            sound_(UH, UH, .13f, 0, 0, 0);
            if (*p == '?') V.ask = 1;
        }
        if (!*p) break;
    }
    static const float FAST[4] = {1, .88f, 1.25f, .98f}, HIGH[2][4] = {{254, 318, 540, 312}, {122, 158, 300, 150}};
    V.all = 0;
    for (int i = 0; i < V.n; i++) V.s[i].len *= FAST[style], V.all += V.s[i].len;
    V.base = HIGH[V.him][style];
    if (V.pitch < V.base * 0.6f || V.pitch > V.base * 1.7f) V.pitch = V.base;
}

static void voice_block(void) {
    if (V.at >= V.n && V.tone + V.noise < 0.002f) return;
    const float sub = 80;
    for (int at = 0; at < B; at += 80) {
        Sound *s = V.at < V.n ? &V.s[V.at] : NULL;
        float dt = sub / FS, tone = 0, noise = 0, nf = V.nf, up = 1;
        const float *f = V.f, *a = V.a;
        float ff[3], fa[3];
        if (s) {
            float u = smooth(0.15f, 0.85f, V.t / s->len);
            for (int i = 0; i < 3; i++) ff[i] = mixf(FORM[(int)s->from][i], FORM[(int)s->to][i], u) * (V.him ? 0.84f : 1.04f), fa[i] = mixf(FAMP[(int)s->from][i], FAMP[(int)s->to][i], u);
            f = ff; a = fa; tone = s->tone; noise = s->noise; if (noise > 0) nf = s->nf;
            float way = V.done / fmaxf(V.all, 0.1f);
            up = 1.10f - 0.22f * way + (s->stress ? (V.style == SAY_ANGRY ? 0.26f : 0.13f) : 0);
            if (s->end) up += V.ask ? 0.45f * u : V.style == SAY_ANGRY ? 0.18f - 0.45f * u : V.style == SAY_HAPPY ? 0.35f * sinf(PI * u) : -0.12f * u;
            if (V.style == SAY_SCREAM) up = 0.85f + 0.45f * sinf(PI * clampf(way * 1.2f, 0, 1)) + 0.05f * sinf(V.vib * 1.7f);
            V.t += dt; V.done += dt;
            if (V.t >= s->len) V.t = 0, V.at++;
        }
        float k = 1 - expf(-dt / (tone > V.tone ? 0.008f : 0.013f)), kf = 1 - expf(-dt / 0.020f), t0 = V.tone, n0 = V.noise, p0 = V.pitch;
        V.tone += (tone - V.tone) * k; V.noise += (noise - V.noise) * k * 1.2f; V.nf += (nf - V.nf) * 0.6f;
        for (int i = 0; i < 3; i++) V.f[i] += (f[i] - V.f[i]) * kf, V.a[i] += (a[i] - V.a[i]) * kf;
        V.vib += dt * TAU * 5.6f; V.jit += 0.3f * (hiss() - V.jit);
        V.pitch += (V.base * up * (1 + (V.style == SAY_SCREAM ? 0.035f : 0.012f) * sinf(V.vib) + 0.02f * V.jit) - V.pitch) * (1 - expf(-dt / 0.030f));
        Cut c[4] = {cut(fmaxf(V.f[0], V.pitch * 0.95f), fmaxf(V.f[0], V.pitch) / 95), cut(V.f[1], V.f[1] / 120), cut(V.f[2], V.f[2] / 190), cut(V.him ? 3300 : 4300, 14)}, fr = cut(V.nf, 1.3f);
        float press = V.style == SAY_SCREAM ? 0.75f : V.style == SAY_ANGRY ? 0.55f : 0.38f;      // the harder the brighter
        for (int i = 0; i < 80; i++) {
            float u = i / sub, t = t0 + (V.tone - t0) * u, n = n0 + (V.noise - n0) * u, h = hiss();
            float g = saw(&V.ph, (p0 + (V.pitch - p0) * u) / FS);
            V.tilt += press * (g - V.tilt);
            float x = V.tilt * t + h * 0.05f * t, y = 0;
            y += around(&V.form[0], &c[0], x) * V.a[0] - around(&V.form[1], &c[1], x) * V.a[1] * 1.25f + around(&V.form[2], &c[2], x) * V.a[2] * 1.5f - around(&V.form[3], &c[3], x) * 0.12f;
            y = soft(y * 1.7f) * 0.64f + around(&V.fric, &fr, h) * n * 0.42f;
            y *= V.style == SAY_CALM ? 0.85f : V.style == SAY_SCREAM ? 0.78f : 1;
            buf_dry[at + i] += y; buf_wet[at + i] += y * 0.18f;
        }
    }
}

// ---------------------------------------------------------------- the music: its instruments

typedef struct { int saws; float detune, sub, f, env, tenv, q, attack, release, gain, wet, vib, pump; } Patch;
static const Patch BASS = {2, 5, .55f, 230, 1500, .11f, 1.5f, .003f, .035f, .30f, .02f, 0, .45f}, BRASS = {3, 13, 0, 480, 1900, .16f, .8f, .012f, .09f, .066f, .30f, 0, .25f},
    PAD = {3, 17, 0, 640, 300, .9f, .7f, .22f, .55f, .034f, .45f, 0, .65f}, LEAD = {2, 9, .35f, 1300, 1500, .30f, .8f, .016f, .14f, .150f, .42f, 1, .10f},
    PLUCK = {1, 0, 0, 700, 2100, .07f, 1.2f, .003f, .05f, .085f, .45f, 0, .15f};
typedef struct { const Patch *p; float note, loud, ph[4], slide; int age, len, wait; Svf s; } Syn;
#define SYNS 32
static Syn syn[SYNS];
static float pump, bright = 1;               // the kick pushes the rest down; 0..1 how open the filters are

static void play_(const Patch *p, float note, float loud, int len, int wait) {
    Syn *s = syn;
    for (Syn *q = syn; q < syn + SYNS; q++) { if (!q->p) { s = q; break; } if (q->age > s->age) s = q; }
    *s = (Syn){p, note, loud, {rnd(), rnd(), rnd(), 0}, 0, 0, len, wait, {0, 0}};
}
static void syn_block(Syn *s, const float *push) {
    const Patch *p = s->p;
    int from = s->wait;
    if (from >= B) { s->wait -= B; return; }
    s->wait = 0;
    int out = (int)(p->release * 5 * FS);
    for (int at = from; at < B; at += 60) {
        int n = B - at < 60 ? B - at : 60;
        float t = (float)s->age / FS, vib = p->vib * 0.16f * smooth(0.18f, 0.45f, t) * sinf(TAU * 5.4f * t), inc[3];
        for (int k = 0; k < p->saws; k++) inc[k] = hz(s->note + vib + p->detune * 0.01f * (k - 0.5f * (p->saws - 1))) / FS;
        Cut c = cut((p->f + p->env * expf(-t / p->tenv)) * (0.45f + 0.75f * bright) * powf(2, (s->note - 60) / 36), p->q);
        float si = hz(s->note) / FS;
#define ENV(a) (((a) < p->attack * FS ? (a) / (p->attack * FS) : 1) * ((a) > s->len ? expf(-((a) - s->len) / (p->release * FS)) : 1))
        float e0 = ENV((float)s->age), e1 = ENV((float)(s->age + n));
        for (int i = 0; i < n; i++) {
            float y = 0;
            for (int k = 0; k < p->saws; k++) y += saw(&s->ph[k], inc[k]);
            if (p->sub > 0) { s->ph[3] += si; if (s->ph[3] >= 1) s->ph[3] -= 1; y += p->sub * 2 * sinf(TAU * s->ph[3]); }
            y = below(&s->s, &c, y);
            if (p == &BASS) y = soft(y * 1.5f);                             // overtones: the small speaker has no lows
            y *= s->loud * p->gain * (e0 + (e1 - e0) * i / n) * (1 - p->pump * push[at + i]);
            mus_dry[at + i] += y; mus_wet[at + i] += y * p->wet;
        }
        s->age += n;
    }
    if (s->age > s->len + out) s->p = NULL;
}

// ---------------------------------------------------------------- the music: the tunes

// Sixteen bars each, eight and eight. A melody is steps of a sixteenth: where
// in the bar, which note, how long. (They are written an octave above where
// they sound: up there they were pretty for a minute.) The chords: a bass note and four above.
typedef struct { signed char bar, at, note, len; } Mel;
typedef struct {
    signed char chord[16][5];
    const Mel *mel;
    const char *bass, *comp, *kick, *snare, *hat, *perc;    // a bar: r root, o an octave up, 5 a fifth, 7 the octave's neighbour; x X: soft, loud
    int lead;                                               // 0 synth and marimba, 1 marimba, 2 synth, 3 electric piano
    int arp;
} Tune;

static const Mel DAY[] = {
    {0,0,78,3},{0,3,81,3},{0,6,83,4},{0,10,81,2},{0,12,78,4}, {1,0,79,3},{1,3,78,3},{1,6,76,6},{1,14,74,2}, {2,0,76,3},{2,3,78,3},{2,6,81,4},{2,10,78,2},{2,12,76,4},
    {3,0,78,3},{3,3,76,3},{3,6,74,8}, {4,0,79,3},{4,3,78,3},{4,6,79,4},{4,10,81,2},{4,12,83,4}, {5,0,85,3},{5,3,83,3},{5,6,81,6},{5,14,79,2}, {6,0,78,10},{6,12,76,2},{6,14,78,2},
    {7,0,81,8},{7,10,83,2},{7,12,84,4},
    {8,0,81,6},{8,6,79,2},{8,8,77,4},{8,12,74,4}, {9,0,76,6},{9,6,77,2},{9,8,79,8}, {10,0,84,6},{10,6,81,2},{10,8,79,4},{10,12,76,4}, {11,0,77,6},{11,6,76,2},{11,8,74,8},
    {12,0,81,3},{12,3,82,3},{12,6,81,2},{12,8,77,4},{12,12,81,4}, {13,0,82,3},{13,3,84,3},{13,6,86,10}, {14,0,88,4},{14,4,86,4},{14,8,84,4},{14,12,83,4}, {15,0,81,12},{15,14,81,2}, {-1,0,0,0}};
static const Mel GOLD[] = {
    {0,0,76,4},{0,6,79,2},{0,8,83,6},{0,14,81,2}, {1,0,78,6},{1,6,79,2},{1,8,74,8}, {2,0,76,4},{2,6,72,2},{2,8,76,6},{2,14,78,2}, {3,0,79,3},{3,3,78,3},{3,6,76,4},{3,12,74,4},
    {4,0,78,4},{4,6,81,2},{4,8,83,6},{4,14,81,2}, {5,0,80,6},{5,6,83,2},{5,8,86,8}, {6,0,84,4},{6,4,83,2},{6,6,81,4},{6,10,79,2},{6,12,76,4}, {7,0,78,10},
    {8,0,79,6},{8,6,82,2},{8,8,86,8}, {9,0,84,6},{9,6,81,2},{9,8,77,8}, {10,0,83,6},{10,6,81,2},{10,8,79,4},{10,12,74,4}, {11,0,76,4},{11,4,79,12},
    {12,0,79,3},{12,3,82,3},{12,6,86,4},{12,10,87,2},{12,12,86,4}, {13,0,84,3},{13,3,81,3},{13,6,84,10}, {14,0,83,4},{14,4,81,4},{14,8,79,4},{14,12,76,4}, {15,0,78,12}, {-1,0,0,0}};
static const Mel PINK[] = {
    {0,0,78,6},{0,6,74,2},{0,8,71,6},{0,14,73,2}, {1,0,74,6},{1,6,71,2},{1,8,79,8}, {2,0,78,6},{2,6,76,2},{2,8,74,6},{2,14,76,2}, {3,0,73,12},{3,12,71,2},{3,14,73,2},
    {4,0,78,6},{4,6,81,2},{4,8,83,6},{4,14,81,2}, {5,0,79,6},{5,6,78,2},{5,8,74,8}, {6,0,76,6},{6,6,79,2},{6,8,83,4},{6,12,81,4}, {7,0,82,6},{7,6,78,10},
    {8,0,83,6},{8,6,81,2},{8,8,79,4},{8,12,78,4}, {9,0,76,4},{9,4,81,12}, {10,0,86,6},{10,6,85,2},{10,8,83,4},{10,12,81,4}, {11,0,78,14},
    {12,0,83,6},{12,6,85,2},{12,8,86,8}, {13,0,85,6},{13,6,81,2},{13,8,88,8}, {14,0,83,8},{14,8,85,8}, {15,0,82,8},{15,8,78,6}, {-1,0,0,0}};
static const Mel NIGHT[] = {
    {0,4,71,4},{0,8,76,4},{0,12,78,4}, {1,0,79,10},{1,12,78,4}, {2,0,76,6},{2,6,74,2},{2,8,71,8}, {3,8,72,4},{3,12,74,4}, {4,0,76,10},{4,12,74,4}, {5,0,72,6},{5,6,74,2},{5,8,76,8},
    {6,0,79,6},{6,6,78,2},{6,8,76,4},{6,12,74,4}, {7,0,75,8},{7,8,78,6},
    {8,0,83,6},{8,6,79,2},{8,8,76,8}, {9,0,81,6},{9,6,78,2},{9,8,74,8}, {10,0,79,6},{10,6,83,2},{10,8,88,8}, {11,0,86,6},{11,6,83,2},{11,8,79,8},
    {12,0,83,6},{12,6,84,2},{12,8,88,4},{12,12,86,4}, {13,0,81,12},{13,12,83,4}, {14,0,83,6},{14,6,81,2},{14,8,78,8}, {15,0,75,12}, {-1,0,0,0}};

static const Tune TUNES[4] = {
    // the day, D major: the road that goes on for ever
    {{{43,59,62,66,69},{45,55,61,64,66},{42,57,61,64,69},{47,57,59,62,66},{40,55,59,62,66},{45,55,59,61,66},{38,57,61,64,66},{38,57,60,64,66},
      {46,57,60,62,65},{48,55,58,62,64},{45,55,60,64,67},{38,53,57,60,64},{46,57,60,62,65},{48,58,62,64,67},{45,57,62,64,67},{38,57,62,66,69}}, DAY,
     "r..r..o...r.o.5.", "x..x..x...x.X...", "X.....x.X.x.....", "....X.......X..x", "x.X.x.X.x.X.x.Xx", "..x..xx...x..x.x", 0, 0},
    // the gold before the evening, G major, softer
    {{{48,59,62,64,67},{47,57,59,62,66},{45,55,60,62,64},{38,60,64,66,71},{47,57,59,62,66},{40,56,59,62,65},{45,55,60,62,64},{38,60,64,66,71},
      {39,58,62,65,67},{41,57,60,62,67},{43,59,62,66,69},{43,57,59,62,64},{39,58,62,65,67},{41,57,60,64,67},{38,55,60,64,67},{38,57,60,64,66}}, GOLD,
     "r.....5.r...o.5.", "..x...X...x..x..", "X.......X.....x.", "....x.......X...", "x...x.x.x...x.xx", "x..x..x...x.x...", 1, 0},
    // pink, B minor: neon comes on
    {{{47,59,62,66,73},{43,59,62,67,71},{38,57,62,66,69},{45,57,61,64,69},{47,59,62,66,71},{43,55,59,62,71},{40,55,59,64,67},{42,58,61,64,66},
      {43,59,62,66,71},{45,57,61,64,69},{47,59,62,66,71},{45,59,62,66,69},{43,59,62,67,71},{45,61,64,69,73},{42,59,61,66,71},{42,58,61,66,70}}, PINK,
     "r.rrr.orr.rrr.or", "x.....x...x.....", "X...X...X...X...", "....X.......X...", "..X...X...X...Xx", "................", 2, 1},
    // the night, E minor: headlights
    {{{40,55,59,62,66},{40,55,59,62,64},{48,55,59,64,67},{48,55,59,64,66},{45,55,60,64,67},{45,55,57,60,64},{48,55,59,64,67},{47,57,63,66,69},
      {48,55,59,64,67},{50,57,62,66,69},{40,55,59,64,67},{43,55,59,62,66},{48,55,59,64,67},{50,57,62,66,69},{47,59,64,66,69},{47,57,59,63,66}}, NIGHT,
     "r..r..r.r..r..o.", "x...............", "X.......X..x....", "....X.......X...", "x.x.x.x.x.x.x.x.", ".......x......x.", 3, 1}};

#define STEP (FS * 60 / 128 / 4)             // a sixteenth at 128 beats a minute: 5625 samples
static struct { int tune, want, step, left, go, phase, fever; float x, force; float echo[STEP * 3]; int e; float elp; } M = {.left = 1};

static float loud_(char c) { return c == 'X' ? 1 : c == 'x' ? 0.55f : 0; }

static void step_(int wait) {
    const Tune *t = &TUNES[M.tune];
    int bar = M.step / 16 % 32, k = M.step % 16, part = bar / 8, b = part == 2 ? 8 + bar % 8 : bar % 8;       // A A B and a break of A
    const signed char *c = t->chord[b];
    float x = M.x;
    int run = M.phase == DRIVING, last = bar % 8 == 7;
    if (!run) {                              // engines are running, nobody drives: the first chord, and a hat that waits
        c = t->chord[0];
        if (k == 0) for (int i = 1; i < 5; i++) play_(&PAD, c[i], 0.9f, STEP * 15, wait);
        if (k % 4 == 0) puff(0.032f, 0.001f, 0.02f, 6000, 6000, 0.7f, wait, 0.1f, 1, 1);
        M.step = (M.step + 1) % 16;
        return;
    }
    // drums
    int fill = last && k >= 8, quiet = part == 3 && bar % 8 < 4;
    float kick = loud_(t->kick[k]), snare = loud_(t->snare[k]), hat = loud_(t->hat[k]);
    if (quiet) kick *= k == 0, snare = 0;
    if (kick > 0 && !(fill && part == 3)) drum(0.62f * kick, 50, 150, 0.022f, 0.14f, 0.25f, 1.9f, wait, 1), pump = fmaxf(pump, kick);
    if (snare > 0) { drum(0.26f * snare, 185, 90, 0.02f, 0.07f, 0.3f, 1.4f, wait, 1); puff(0.21f * snare, 0.001f, 0.055f, 1900, 1500, 0.6f, wait, 0.7f, 1, 1); }
    if (fill && k % 2 == 0) drum(0.36f, 175 - 12 * (k - 8), 60, 0.03f, 0.11f, 0.15f, 1.6f, wait, 1);
    if (part == 3 && bar % 8 >= 6) puff(0.05f + 0.012f * k, 0.001f, 0.035f, 3000, 2400, 0.6f, wait, 0.5f, 1, 1);
    if (hat > 0) puff((0.026f + 0.026f * x) * hat, 0.001f, t->hat[k] == 'X' && k % 4 == 2 ? 0.050f : 0.014f, 6200, 6200, 0.7f, wait, 0.08f, 1, 1);
    if (loud_(t->perc[k]) > 0) {             // conga, high and low
        float hi = k % 3 ? 1 : 0;
        drum(0.17f, hi ? 330 : 215, 60, 0.008f, hi ? 0.055f : 0.09f, 0.10f, 1.2f, wait, 1);
    }
    if (M.step % 128 == 0) puff(0.075f, 0.002f, 0.40f, 3600, 5000, 0.5f, wait, 0.4f, 1, 1);
    // bass and chords
    char g = t->bass[k];
    if (g != '.' && !(quiet && k % 8)) play_(&BASS, c[0] + (g == 'o' ? 12 : g == '5' ? 7 : g == '7' ? 10 : 0), k == 0 ? 1 : 0.85f, STEP * 13 / 10, wait);
    if (k == 0) for (int i = 1; i < 5; i++) play_(&PAD, c[i], quiet ? 1.2f : 0.85f, STEP * 15, wait);
    float comp = loud_(t->comp[k]);
    if (comp > 0 && !quiet) for (int i = 1; i < 5; i++) {
        if (M.tune == 0 && part != 0) play_(&BRASS, c[i], comp, STEP * (k == 12 ? 2 : 1), wait);
        else epiano(c[i], comp * 0.55f, wait + i * 90);
    }
    if (t->arp || M.fever || part == 3) {
        static const int UPDOWN[8] = {1, 2, 3, 4, 3, 2, 4, 3};
        float a = t->arp ? 0.8f : 0.6f;
        play_(&PLUCK, c[UPDOWN[k % 8]] + (M.fever && k % 4 == 3 ? 12 : 0), a * (0.55f + 0.45f * x) * (k % 4 ? 0.75f : 1), STEP * 6 / 10, wait);
    }
    // the melody
    if (part < 3) for (const Mel *m = t->mel; m->bar >= 0; m++) {
        if (m->bar != b || m->at != k) continue;
        int len = m->len * STEP - STEP / 4, note = m->note - 12;
        float l = 0.62f + 0.38f * x;
        if (t->lead == 0 || t->lead == 2) play_(&LEAD, note, l, len, wait);
        if (t->lead == 0) marimba(note, 0.42f * l, wait);
        if (t->lead == 1) { marimba(note, 0.95f * l, wait); if (part) marimba(m->note, 0.22f * l, wait); play_(&LEAD, note, 0.40f * l, len, wait); }
        if (t->lead == 3) { epiano(note, 0.95f * l, wait); bell(m->note, 0.22f * l, wait, 0.8f, 1); }
        if (part == 1 && t->lead != 3) {     // the second time not alone: a third or so below, from the chord
            int h = 0;
            for (int i = 1; i < 5; i++) if (c[i] < note - 2 && c[i] > h) h = c[i];
            if (h > note - 10) play_(&LEAD, h, 0.40f * l, len, wait);
        }
    }
    M.step++;
    if (M.step % 128 == 0 && M.want != M.tune) M.tune = M.want, M.step = 0;     // the hour has changed: at the end of the eight
    M.step %= 512;
}

static void music_make(float *out) {
    memset(mus_dry, 0, sizeof mus_dry); memset(mus_wet, 0, sizeof mus_wet);
    static float push[B];
    float p0 = pump;
    if (M.go) M.go = 0, M.step = 0, M.left = 0, M.tune = M.want;
    for (int at = M.left; ; at += STEP) {
        if (at >= B) { M.left = at - B; break; }
        step_(at);
    }
    for (int i = 0; i < B; i++) push[i] = p0 * expf(-(float)i / (0.085f * FS));
    pump = p0 == pump ? p0 * expf(-(float)B / (0.085f * FS)) : pump;
    for (int i = 0; i < SYNS; i++) if (syn[i].p) syn_block(&syn[i], push);
    for (int i = 0; i < VOICES; i++) if (struck[i].n && struck[i].music) struck_block(&struck[i]);
    for (int i = 0; i < PUFFS; i++) if (puffs[i].len && puffs[i].music) puff_block(&puffs[i]);
    for (int i = 0; i < DRUMS; i++) if (drums[i].on && drums[i].music) drum_block(&drums[i]);
    for (int i = 0; i < B; i++) {            // an echo three sixteenths later, duller each time
        float e = M.echo[M.e];
        M.elp += 0.35f * (e - M.elp);
        M.echo[M.e] = mus_wet[i] * 0.55f + M.elp * 0.42f;
        if (++M.e == STEP * 3) M.e = 0;
        out[i] = mus_dry[i] + M.elp * 0.8f;
        mus_wet[i] += M.elp * 0.4f;
    }
    room_block(&room[0], mus_wet, out, 0.55f, 0.5f);
}

// The music as it is heard: on a tape that can be slowed down.
#define TAPE 4096
static float tape[TAPE];
static long tape_w;
static double tape_r;
static float tape_v = 1, dull = 1;
static Svf lid;

static void music_block(const Msg *m, float *out) {
    float quick = clampf(m->speed / 52, 0, 1);
    M.phase = m->h.phase == AT_START ? AT_START : DRIVING;
    M.fever = m->h.fever;
    M.want = (int)clampf(m->h.grade + 0.5f, 0, 3);
    M.force = fmaxf(0, M.force - (float)B / FS / 7);
    glide(&M.x, fmaxf(quick, fminf(1, 2 * M.force)), 0.5f);
    float up = m->fly > 0, v0 = tape_v;
    glide(&bright, 0.25f + 0.75f * M.x + (m->turbo > 0 ? 0.35f : 0) + 0.15f * M.fever, 0.25f);
    glide(&tape_v, m->h.phase == OVER ? 0 : up ? 0.30f : 1, m->h.phase == OVER ? 0.55f : up ? 0.16f : 0.22f);
    glide(&dull, m->h.phase == OVER ? 0.15f : up ? 0 : 0.35f + 0.65f * M.x, up ? 0.06f : 0.25f);
    Cut c = cut(420 * powf(40, dull), 0.8f);
    for (int i = 0; i < B; i++) {
        float v = v0 + (tape_v - v0) * i / B;
        if (tape_r + 2 >= tape_w) {
            float b[B];
            music_make(b);
            for (int j = 0; j < B; j++) tape[(tape_w + j) & (TAPE - 1)] = b[j];
            tape_w += B;
        }
        long a = (long)tape_r;
        float f = tape_r - a, y = tape[a & (TAPE - 1)] * (1 - f) + tape[(a + 1) & (TAPE - 1)] * f;
        tape_r += v;
        out[i] = below(&lid, &c, y) * (m->h.phase == OVER ? clampf(tape_v * 4, 0, 1) : 1);
    }
}

// ---------------------------------------------------------------- all of it

static void chord_bells(int n, int up, float loud, int apart, float t) {        // in the key of the bar that plays
    const signed char *c = TUNES[M.tune].chord[(M.step / 128 % 4 == 2 ? 8 : 0) + M.step / 16 % 8];
    for (int i = 0; i < n; i++) bell(c[1 + i % 4] + 12 * (i / 4) + up, loud, i * apart, t, 0);
}

static void begins(const Msg *m) {           // what starts with this message
    static float was_charge;
    for (int i = 0; i < 2; i++) switch (m->h.fx[i]) {
        case FX_BIP: bell(62 + m->h.pitch[i], 0.8f, 0, 0.35f, 0); marimba(62 + m->h.pitch[i], 0.8f, 0); break;
        case FX_GO: bell(74, 1.1f, 0, 0.9f, 0); puff(0.12f, 0.002f, 0.4f, 3600, 5000, 0.5f, 0, 0.4f, 1, 0); M.go = 1; M.force = 1; break;
        case FX_GATE: chord_bells(6, 0, 1.0f, STEP / 2, 1.1f); break;
        case FX_LOVE: chord_bells(8, 0, 0.9f, STEP / 3, 0.9f); break;
        case FX_LOST: for (int k = 0; k < 5; k++) bell(67 - (int[]){0, 2, 5, 9, 12}[k], 1.2f, k * STEP * 2, 1.2f, 0); break;
        case FX_THUNDER:
            puff(0.75f, 0.004f, 0.09f, 3800, 500, 0.6f, 0, 0.9f, 0, 0);
            for (int k = 0; k < 4; k++) puff(0.55f - 0.1f * k, 0.06f, 0.35f + 0.1f * k, 420, 160, 0.7f, (int)((0.05f + 0.45f * k + 0.2f * rnd()) * FS), 0.9f, 0, 0);
            break;
        case FX_SWAP:                        // over the seats: cloth, a knee, and down on the leather
            puff(0.30f, 0.10f, 0.12f, 500, 1500, 0.8f, 0, 0.1f, 0, 0);
            drum(0.40f, 90, 60, 0.02f, 0.06f, 0.3f, 1.4f, (int)(0.42f * FS), 0);
            drum(0.55f, 68, 70, 0.03f, 0.09f, 0.3f, 1.6f, (int)(0.90f * FS), 0); drum(0.35f, 80, 60, 0.03f, 0.07f, 0.3f, 1.5f, (int)(1.02f * FS), 0);
            break;
        case FX_RUSTLE: puff(0.30f, 0.02f, 0.09f, 3600, 2200, 0.7f, 0, 0.1f, 1, 0); break;
    }
    if (m->h.line[0]) speak(m->h.line, m->h.style & 7);
    if (m->crashed) crash(m->hit);
    else if (m->hit > 1.2f && m->what != HIT_BUSH) bump(m->hit, m->what);
    if (m->land > 1.2f) touchdown(m->land, 0);
    if (m->shifted > 0) drum(0.13f, 120, 60, 0.01f, 0.03f, 0.3f, 1.2f, 0, 0);
    if (m->kick) { puff(0.30f, 0.16f, 0.16f, 450, 2600, 0.9f, 0, 0.4f, 0, 0); drum(0.45f, 55, 130, 0.05f, 0.18f, 0.1f, 2, 0, 0); }
    if (m->near) puff(0.20f, 0.05f, 0.07f, 1900, 600, 0.9f, 0, 0.2f, 0, 0);
    static const float AT[3] = {0.75f, 1.3f, 2.2f};
    for (int k = 0; k < 3; k++) if (was_charge < AT[k] && m->charge >= AT[k]) bell(62 + 5 * k, 0.7f, 0, 0.3f, 0), bell(69 + 5 * k, 0.7f, STEP / 2, 0.4f, 0);
    was_charge = m->charge;
}

static float vol, squash = 1;
static Svf low_, shelf_;

void sound_init(void) {
    room_init(&room[0], 0.031f, 1.5f);
    room_init(&room[1], 0.024f, 0.9f);
}

static void make(float to, float *out) {
    static float mus[B];
    static int flew;
    unsigned p = __atomic_load_n(&put_, __ATOMIC_ACQUIRE);
    int news = 0;
    while (got_ != p) {
        now_ = ring[got_ % RING];
        __atomic_store_n(&got_, got_ + 1, __ATOMIC_RELEASE);
        begins(&now_);
        news = 1;
    }
    if (news) heard_at = clock_();
    const Msg *m = &now_;
    if (flew && m->fly <= 0) touchdown(7, 1);
    flew = m->fly > 0;
    memset(buf_dry, 0, sizeof buf_dry); memset(buf_wet, 0, sizeof buf_wet);
#define ON(bit) (!sound_solo || sound_solo & (bit))
    if (ON(1)) music_block(m, mus); else memset(mus, 0, sizeof mus);
    if (ON(2 | 4)) car_block(m);
    if (ON(8)) others_block(m);
    if (ON(16 | 64)) {
        for (int i = 0; i < VOICES; i++) if (struck[i].n && !struck[i].music) struck_block(&struck[i]);
        for (int i = 0; i < PUFFS; i++) if (puffs[i].len && !puffs[i].music) puff_block(&puffs[i]);
        for (int i = 0; i < DRUMS; i++) if (drums[i].on && !drums[i].music) drum_block(&drums[i]);
    }
    if (ON(32)) voice_block();
    room_block(&room[1], buf_wet, buf_dry, 0.55f, 0.6f);
    duck *= expf(-(float)B / FS / 0.45f);
    static float give = 1;
    float g0 = give;
    glide(&give, 1 - 0.55f * fminf(duck, 1) - 0.22f * clampf(V.tone + V.noise, 0, 1), 0.06f);
    float v1 = vol + (to - vol) * (to < vol ? 0.10f : 0.05f), peak = 0;
    // The ear hears best from 2000 to 5000 Hz, and a phone's speaker is loudest
    // there: what lies up there is turned down for good.
    Cut lc = cut(80, 0.7f), sh = cut(2300, 0.6f);
    for (int i = 0; i < B; i++) {
        float u = (float)i / B, x = buf_dry[i] * 0.95f + mus[i] * 0.90f * (g0 + (give - g0) * u);
        x = above(&low_, &lc, x);
        out[i] = (x - 0.45f * above(&shelf_, &sh, x)) * 1.08f;
        peak = fmaxf(peak, fabsf(out[i]));
    }
    // never too loud: what would go over is turned down as a whole, the rest is rounded off
    float s0 = squash, want = peak > 0.85f ? 0.85f / peak : 1;
    squash = want < squash ? want + 0.35f * (squash - want) : squash + (want - squash) * 0.03f;
    for (int i = 0; i < B; i++) {
        float u = (float)i / B;
        out[i] = clampf(soft(out[i] * (s0 + (squash - s0) * u)) * 1.12f, -1, 1) * (vol + (v1 - vol) * u);
    }
    vol = v1;
}
void sound_make(float *out) { vol = 1; make(1, out); }

// ---------------------------------------------------------------- the speaker

#define STALE_S 0.3                          // no word from the game: paused, or left
#define FREE_S 1.2                           // ... and the speaker is for others

#ifdef __linux__
// Opens it: its fd, -1 if somebody else has it, -2 for no such thing.
static int speaker(const char *dev) {
    int fd = open(dev, O_RDWR | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) return errno == EAGAIN || errno == EBUSY ? -1 : -2;
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) & ~O_NONBLOCK);
    struct snd_pcm_hw_params h;
    memset(&h, 0, sizeof h);
    memset(h.masks, 0xff, sizeof h.masks);
    for (unsigned i = 0; i < sizeof h.intervals / sizeof *h.intervals; i++) h.intervals[i].max = ~0u;
    h.rmask = h.info = ~0u;
#define MASK(p, v) do { struct snd_mask *m = &h.masks[p - SNDRV_PCM_HW_PARAM_FIRST_MASK]; memset(m, 0, sizeof *m); m->bits[(v) / 32] = 1u << (v) % 32; } while (0)
#define RANGE(p, a, b) do { struct snd_interval *x = &h.intervals[p - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL]; memset(x, 0, sizeof *x); x->min = a; x->max = b; x->integer = 1; } while (0)
    MASK(SNDRV_PCM_HW_PARAM_ACCESS, SNDRV_PCM_ACCESS_RW_INTERLEAVED);
    MASK(SNDRV_PCM_HW_PARAM_FORMAT, SNDRV_PCM_FORMAT_S16_LE);
    RANGE(SNDRV_PCM_HW_PARAM_CHANNELS, 2, 2);
    RANGE(SNDRV_PCM_HW_PARAM_RATE, FS, FS);
    RANGE(SNDRV_PCM_HW_PARAM_PERIOD_SIZE, 480, 1024);
    RANGE(SNDRV_PCM_HW_PARAM_PERIODS, 4, 6);
    if (ioctl(fd, SNDRV_PCM_IOCTL_HW_PARAMS, &h) < 0) { perror("sound: hw_params"); close(fd); return -2; }
    unsigned size = h.intervals[SNDRV_PCM_HW_PARAM_BUFFER_SIZE - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL].min;
    unsigned period = h.intervals[SNDRV_PCM_HW_PARAM_PERIOD_SIZE - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL].min;
    struct snd_pcm_sw_params s;
    memset(&s, 0, sizeof s);
    s.period_step = 1; s.avail_min = period; s.start_threshold = size - period; s.stop_threshold = size; s.boundary = size;
    while (s.boundary * 2 <= (snd_pcm_uframes_t)(~0UL >> 1)) s.boundary *= 2;
    if (ioctl(fd, SNDRV_PCM_IOCTL_SW_PARAMS, &s) < 0 || ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0) { perror("sound: sw_params"); close(fd); return -2; }
    fprintf(stderr, "sound: %s, %u samples in %u\n", dev, size, period);
    return fd;
}

static int late;
static int play(int fd, const int16_t *s, int n) {
    while (n > 0) {
        struct snd_xferi x = {.buf = (void *)s, .frames = n};
        if (ioctl(fd, SNDRV_PCM_IOCTL_WRITEI_FRAMES, &x) < 0) {
            if (errno == EINTR) continue;
            if ((errno != EPIPE && errno != ESTRPIPE) || ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0) return -1;
            late++;
            continue;
        }
        if (x.result <= 0) return -1;
        s += 2 * x.result; n -= x.result;
    }
    return 0;
}

static void *player(void *dev) {
    setpriority(PRIO_PROCESS, syscall(SYS_gettid), -12);                    // (on Linux a thread has its own)
#ifdef __aarch64__
    uint64_t f;
    __asm__("mrs %0, fpcr" : "=r"(f));
    __asm__("msr fpcr, %0" : : "r"(f | 1 << 24));                           // the tiniest numbers are zero: they would be slow
#endif
    static float y[B];
    static int16_t s[2 * B];
    int out = -1;
    long made = 0;
    double busy = 0, worst = 0;
    for (;;) {
        double t = clock_();
        if (__atomic_load_n(&put_, __ATOMIC_ACQUIRE) != got_) heard_at = t;
        int silent = t - heard_at > STALE_S || now_.h.gain <= 0;
        if (out >= 0 && t - heard_at > FREE_S) { close(out); out = -1; vol = 0; }
        if (out < 0) {
            unsigned p = __atomic_load_n(&put_, __ATOMIC_ACQUIRE);          // what is said now is too old by the time it opens
            if (got_ != p) now_ = ring[(p - 1) % RING], __atomic_store_n(&got_, p, __ATOMIC_RELEASE);
            if (t - heard_at > STALE_S || now_.h.gain <= 0) { usleep(5000); continue; }
            out = speaker(dev);
            if (out == -2) { fprintf(stderr, "sound: no speaker (%s)\n", (char *)dev); return NULL; }
            if (out < 0) { usleep(100000); continue; }      // somebody else's for now
            vol = 0;
        }
        make(silent ? 0 : now_.h.gain, y);
        for (int i = 0; i < B; i++) s[2 * i] = s[2 * i + 1] = (int16_t)lrintf(y[i] * 32000);
        t = clock_() - t;
        busy += t; worst = fmax(worst, t);
        if (play(out, s, B) < 0) { perror("sound"); close(out); out = -1; usleep(300000); }
        if (++made % 1000 == 0) { fprintf(stderr, "sound: %.1f %% of a core, the slowest 10 ms took %.1f, late %d\n", busy * 10, worst * 1000, late); busy = worst = 0; }
    }
}

void sound_start(const char *dev) {
    pthread_t t;
    sound_init();
    pthread_create(&t, NULL, player, strdup(dev));
    pthread_detach(t);
}
#else
void sound_start(const char *dev) { (void)dev; }
#endif
