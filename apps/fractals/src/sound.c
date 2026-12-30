// The flights' sound: a program of its own that composes, makes and plays it.
//
//   sound --serve FIFO DEVICE    play what the app writes to FIFO (struct say, one
//                                a frame). DEVICE is the speaker, /dev/snd/pcm...;
//                                any other file gets the samples, for tests
//   sound --render LINES SECONDS OUT     a flight from a file, as fast as it goes
//                                (a line: flight stage lz name; 30 a second)
//
// The music is a melody that contains itself, as the picture does: the infinity
// series (Per Noergaard), s(0) = 0, s(2n) = -s(n), s(2n+1) = s(n) + 1. In it
// s(4n) = s(n): every fourth note is the same melody again, four times slower.
// It is played on many levels at once, each four times slower than the one below, and
// the zoom moves along them: far glitter slows down, comes near and is the
// melody, sinks to long low tones, while the next glitter is there already.
// The notes start on the audio's own time, not on the picture's frames.
//
// The voices are sums of decaying sine waves (electric piano, wood, celesta,
// gong), the long tones loops made by one inverse FFT (PADsynth, P. Nasca), the
// room is four steps of diffusion and eight long delays (after G. Luff).
#include <arm_neon.h>
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <poll.h>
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

#define FS 48000
#define B 480               // samples made at a time: 10 ms
#define PI 3.14159265358979f

// What the app says, once a frame. Nothing for STALE_S: the sound fades; for
// GONE_S, or the FIFO has no writer any more: the program ends.
struct say {
    uint32_t magic;
    int32_t flight, stage;  // stage: main.py's, 5 is the user's own flight
    int32_t name;           // 0: no place here; 1: the end of a flight; else a number of its own
    float lz;               // the display's height is e**lz in the plane
    float gain;             // the volume, 0..1
};
#define MAGIC 0x444e4f53
#define STALE_S 1.5
#define GONE_S 5.0
enum { STILL, IN, THERE, WAIT, OUT, OWN };

typedef struct { uint32_t s; } Rng;
static float rnd(Rng *r) {
    r->s ^= r->s << 13; r->s ^= r->s >> 17; r->s ^= r->s << 5;
    return (r->s >> 8) * (1.f / 16777216.f);
}
static Rng R = {12345};
static float hz(float m) { return 440 * powf(2, (m - 69) / 12); }
static float smooth(float u) { return u <= 0 ? 0 : u >= 1 ? 1 : u * u * (3 - 2 * u); }

static float dry[B + 8], wet[B + 8];        // the block in the making

// --- struck tones ----------------------------------------------------------------

#define VOICES 40
#define MODES 20                            // a multiple of 4
typedef struct {
    float re[MODES], im[MODES], rr[MODES], ri[MODES], amp[MODES];
    int groups;                             // of 4 modes still sounding; 0: free
    int wait;                               // samples until it starts
    int age, attack;
    float near, fnear, trem;                // how much of it is close by
    float knock, k1, k2;                    // a hammer's noise
    char kind;
    float note, loud;
} Voice;
static Voice voice[VOICES];

static Voice *free_voice(void) {
    Voice *old = voice;
    for (Voice *v = voice; v < voice + VOICES; v++) {
        if (!v->groups) return v;
        if (v->age - v->wait > old->age - old->wait) old = v;
    }
    return old;
}

static void mode(Voice *v, int i, float f, float t60, float amp) {
    float w = 2 * PI * f / FS, p = 2 * PI * rnd(&R), d = powf(10, -3 / (t60 * FS));
    v->re[i] = cosf(p); v->im[i] = sinf(p);
    v->rr[i] = cosf(w) * d; v->ri[i] = sinf(w) * d;
    v->amp[i] = amp;
}

// kind: e electric piano, m wood, c celesta, g gong
static void strike(char kind, float note, float loud, float near, int wait) {
    // the same tone from two levels at once: one is enough, the louder
    if (kind != 'g')
        for (Voice *v = voice; v < voice + VOICES; v++)
            if (v->groups && v->kind != 'g' && v->note == note && v->age < FS * 6 / 100) {
                if (loud > v->loud) {
                    for (int i = 0; i < v->groups * 4; i++) v->amp[i] *= loud / v->loud;
                    v->loud = loud;
                }
                return;
            }
    static const float RE[7] = {1, 2, 3, 4, 5, 6, 13.4f}, AE[7] = {1, .30f, .17f, .05f, .03f, .012f, .05f};
    static const float RM[4] = {1, 3.98f, 9.2f, 16}, AM[4] = {1, .20f, .05f, .012f};
    static const float RC[4] = {1, 2.99f, 6.1f, 9.8f}, AC[4] = {1, .22f, .07f, .02f};
    static const float RG[9] = {1, 1.498f, 2.003f, 2.52f, 2.996f, 3.77f, 4.52f, 5.31f, 6.75f};
    Voice *v = free_voice();
    memset(v, 0, sizeof *v);
    v->kind = kind; v->note = note; v->loud = loud; v->wait = wait;
    float f0 = hz(note);
    int n = 0;
    if (kind == 'g') {                      // (near is its length here)
        for (int k = 0; k < 9; k++)
            for (int s = 0; s < 2; s++)
                mode(v, n++, f0 * RG[k] * (1 + (s ? 1 : -1) * .0011f * (1 + rnd(&R))), near / (1 + .28f * k), loud * .06f / (1 + .45f * k));
        v->near = .35f; v->fnear = 1.1f;
    } else {
        int K = kind == 'e' ? 7 : 4;
        float high = powf(262 / f0, kind == 'm' ? .7f : .5f);
        for (int i = 0; i < K; i++) {
            const int k = i + 1;
            float fr = f0 * (kind == 'c' ? RC : kind == 'm' ? RM : RE)[i];
            if (fr > 11000) break;
            float a = kind == 'c' ? AC[i] : kind == 'm' ? AM[i] : AE[i] * (k == 7 ? loud * 1.2f : powf(loud * 1.7f, .35f * i));
            float t = high * (kind == 'c' ? 3.6f / (k * k * .6f + .4f) : kind == 'm' ? 1.5f / (k * k * .7f + .3f) : k == 7 ? .5f : 7 / (1 + .5f * i));
            for (int s = 0; s < 2; s++)     // two strings, a little apart: one dies away sooner
                mode(v, n++, fr * (1 + (s ? 1 : -1) * .00025f * (1 + .6f * rnd(&R))), t * (s ? 1.25f : .65f),
                     a * (s ? .42f : .58f) * loud * (kind == 'c' ? .13f : kind == 'm' ? .26f : .24f));
        }
        v->near = .75f * near; v->fnear = 1.35f - .75f * near;
        v->attack = FS / 250;
        v->trem = kind == 'e' ? .10f : 0;
        v->knock = kind == 'm' ? .35f * loud * near : 0;
    }
    v->groups = (n + 3) / 4;
}

static void voice_block(Voice *v) {
    int from = v->wait;
    if (from >= B) { v->wait -= B; return; }
    v->wait = 0;
    float y[B] = {0};
    int len = B - from;
    for (int g = 0; g < v->groups; g++) {
        int m = g * 4;
        float32x4_t re = vld1q_f32(v->re + m), im = vld1q_f32(v->im + m), rr = vld1q_f32(v->rr + m), ri = vld1q_f32(v->ri + m);
        float a0[4], da[4];                 // a gong's tones swell one after the other
        for (int i = 0; i < 4; i++) {
            float at = (.05f + .16f * ((m + i) / 2)) * FS;
            float u = v->kind == 'g' ? smooth(v->age / at) : 1, w = v->kind == 'g' ? smooth((v->age + len) / at) : 1;
            a0[i] = v->amp[m + i] * u; da[i] = v->amp[m + i] * (w - u) / len;
        }
        float32x4_t a = vld1q_f32(a0), d = vld1q_f32(da);
        for (int i = from; i < B; i++) {
            float32x4_t t = vmlsq_f32(vmulq_f32(re, rr), im, ri);
            im = vmlaq_f32(vmulq_f32(re, ri), im, rr);
            re = t;
            y[i] += vaddvq_f32(vmulq_f32(im, a));
            a = vaddq_f32(a, d);
        }
        vst1q_f32(v->re + m, re); vst1q_f32(v->im + m, im);
    }
    // the groups that have died away make room
    for (int g = v->groups - 1; g >= 0; g--) {
        float e = 0;
        for (int i = g * 4; i < g * 4 + 4; i++) e += v->amp[i] * v->amp[i] * (v->re[i] * v->re[i] + v->im[i] * v->im[i]);
        if (e < 1e-10f && v->kind != 'g') {
            int l = --v->groups;
            if (l != g)
                for (int i = 0; i < 4; i++) {
#define MOVE(x) v->x[g * 4 + i] = v->x[l * 4 + i]
                    MOVE(re); MOVE(im); MOVE(rr); MOVE(ri); MOVE(amp);
                }
        } else if (v->kind == 'g' && e < 1e-10f && g == v->groups - 1 && v->age > 2 * FS) {
            v->groups--;                    // (their order says when they swell)
        }
    }
    float t0 = 1 + v->trem * sinf(2 * PI * 4.1f * v->age / FS), t1 = 1 + v->trem * sinf(2 * PI * 4.1f * (v->age + len) / FS);
    float dt = (t1 - t0) / len;
    for (int i = from; i < B; i++) {
        int a = v->age + i - from;
        float s = y[i] * (t0 + dt * (i - from));
        if (a < v->attack) s *= smooth((float)a / v->attack);
        dry[i] += s * v->near; wet[i] += s * v->fnear;
    }
    if (v->knock > 0 && v->age < 4800)
        for (int i = from; i < B; i++) {
            int a = v->age + i - from;
            v->k1 += .035f * (rnd(&R) - .5f - v->k1); v->k2 += .035f * (v->k1 - v->k2);
            dry[i] += v->k2 * v->knock * expf(-a / 700.f) * (a < 120 ? a / 120.f : 1);
        }
    v->age += len;
}

// --- long tones -------------------------------------------------------------------

// Each harmonic is a band of frequencies with random phases; one inverse FFT makes
// a loop without a seam of them. There is one for every three semitones, in
// half as many samples as the speaker's. They are made while the music
// has begun already: a tone whose loop is not there yet is left out.
#define N (1 << 17)
#define P_LOW 51
#define P_STEP 3
#define P_N 13
static float *loops[P_N][2];                // dark, bright

typedef struct { float r, i; } Cx;
static void fft(Cx *a, const Cx *w, int n) {
    for (int i = 1, j = 0; i < n; i++) {
        int b = n >> 1;
        for (; j & b; b >>= 1) j ^= b;
        j ^= b;
        if (i < j) { Cx t = a[i]; a[i] = a[j]; a[j] = t; }
    }
    for (int l = 2; l <= n; l <<= 1)
        for (int i = 0, h = l / 2, s = n / l; i < n; i += l)
            for (int k = 0; k < h; k++) {
                Cx u = a[i + k], q = a[i + k + h], c = w[k * s];
                float vr = q.r * c.r - q.i * c.i, vi = q.r * c.i + q.i * c.r;
                a[i + k] = (Cx){u.r + vr, u.i + vi}; a[i + k + h] = (Cx){u.r - vr, u.i - vi};
            }
}
static float form(float f, float c, float w) { float x = (f - c) / w; return expf(-x * x); }

static void make_loop(float note, int bright, float **to, const Cx *w, Rng *r) {
    const float fs = FS / 2;
    float *amp = calloc(N / 2, sizeof *amp), f0 = hz(note);
    for (int k = 1; k * f0 < 9000 && k < 60; k++) {
        float f = k * f0, a;
        if (bright) a = powf(k, -.75f) * (.16f + .8f * form(f, 560, 210) + .95f * form(f, 1050, 260) + .42f * form(f, 2500, 450) + .22f * form(f, 3300, 500));
        else a = powf(k, -2.2f) / (1 + powf(f / 1100, 4));
        float bw = (powf(2, (bright ? 36.f : 20.f) / 1200) - 1) * f0 * powf(k, .92f), s = bw / 2 * N / fs, c = f * N / fs;
        for (int i = (int)(c - 4 * s); i <= c + 4 * s; i++)
            if (i > 0 && i < N / 2) { float x = (i - c) / s; amp[i] += a * expf(-x * x) / sqrtf(s); }
    }
    Cx *sp = calloc(N, sizeof *sp);
    for (int i = 1; i < N / 2; i++)
        if (amp[i] > 0) { float p = rnd(r) * 2 * PI; sp[i] = (Cx){amp[i] * cosf(p), amp[i] * sinf(p)}; }
    fft(sp, w, N);
    float *t = malloc((N + 1) * sizeof *t);
    double e = 0;
    for (int i = 0; i < N; i++) e += sp[i].r * sp[i].r;
    float g = .2f / sqrt(e / N);
    for (int i = 0; i < N; i++) t[i] = sp[i].r * g;
    t[N] = t[0];
    free(sp); free(amp);
    __atomic_store_n(to, t, __ATOMIC_RELEASE);
}

static void *make_loops(void *arg) {
#ifdef __linux__
    if (arg) setpriority(PRIO_PROCESS, syscall(SYS_gettid), 15);     // (on Linux a thread has its own)
#endif
    (void)arg;
    Cx *w = malloc(N / 2 * sizeof *w);
    for (int k = 0; k < N / 2; k++) { double a = 2 * M_PI * k / N; w[k] = (Cx){cos(a), sin(a)}; }
    Rng r = {777};
    for (int i = 0; i < P_N; i++)
        for (int b = 0; b < 2; b++) make_loop(P_LOW + P_STEP * i, b, &loops[i][b], w, &r);
    free(w);
    return NULL;
}

#define PADS 12
typedef struct {
    const float *t[2];
    double p[2];
    float step, loud, bright, w1, w2, r1, r2;
    int age, len;                           // len 0: free
} Pad;
static Pad pad[PADS];

static void swell(float note, float loud, float seconds, float bright) {
    int i = (int)lroundf((note - P_LOW) / P_STEP);
    i = i < 0 ? 0 : i >= P_N ? P_N - 1 : i;
    Pad *p = NULL;
    for (Pad *q = pad; q < pad + PADS; q++) if (!q->len) p = q;
    if (!p) return;
    p->t[0] = __atomic_load_n(&loops[i][0], __ATOMIC_ACQUIRE);
    p->t[1] = __atomic_load_n(&loops[i][1], __ATOMIC_ACQUIRE);
    if (!p->t[0] || !p->t[1]) return;
    p->step = .5f * powf(2, (note - (P_LOW + P_STEP * i)) / 12);
    p->p[0] = rnd(&R) * (N - 1); p->p[1] = rnd(&R) * (N - 1);
    p->w1 = .07f + .06f * rnd(&R); p->w2 = .11f + .09f * rnd(&R); p->r1 = rnd(&R) * 6.28f; p->r2 = rnd(&R) * 6.28f;
    p->loud = loud; p->bright = bright; p->age = 0; p->len = (int)(seconds * FS);
}

static void pad_block(Pad *p) {
    float g[2][2];                          // of the dark and the bright loop, at the block's ends
    for (int e = 0; e < 2; e++) {
        int a = p->age + e * B;
        float x = (float)a / p->len, t = (float)a / FS;
        float s = x >= 1 ? 0 : x < .42f ? .5f - .5f * cosf(x / .42f * PI) : .5f + .5f * cosf((x - .42f) / .58f * PI);
        float br = p->bright * s * (.75f + .25f * sinf(2 * PI * p->w2 * t + p->r2));
        g[0][e] = s * p->loud * (1 - .6f * br); g[1][e] = s * p->loud * br;
    }
    float st = p->step * (1 + .0011f * sinf(2 * PI * p->w1 * p->age / FS + p->r1));
    for (int k = 0; k < 2; k++) {
        const float *t = p->t[k];
        double q = p->p[k];
        float a = g[k][0], d = (g[k][1] - g[k][0]) / B;
        for (int i = 0; i < B; i++) {
            q += st;
            if (q >= N) q -= N;
            int j = (int)q;
            float f = q - j, y = (t[j] + (t[j + 1] - t[j]) * f) * a;
            a += d;
            dry[i] += y * .26f; wet[i] += y * .55f;
        }
        p->p[k] = q;
    }
    p->age += B;
    if (p->age >= p->len) p->len = 0;
}

// --- the room ----------------------------------------------------------------------

#define CH 8
#define DL (1 << 13)
#define DM (DL - 1)
#define FL (1 << 14)
#define FM (FL - 1)
static float db[4][DL][CH], fb[FL][CH];     // (a sample's eight channels lie together)
static int dd[4][CH], fd[CH], perm[4][CH], wp;
static float sg[4][CH], fg[CH], lp[CH], hp[CH], modp[CH], modo[CH];
#define ECHO (FS * 417 / 1000)
static float echo_[ECHO];
static int ep;
static float e_lp, hp1, hx;

static void room_init(float rt) {
    static const float ms[4] = {23, 47, 89, 167};
    Rng r = {4242};
    for (int s = 0; s < 4; s++) {
        for (int c = 0; c < CH; c++) { dd[s][c] = (int)((c + rnd(&r)) * ms[s] / CH * FS / 1000) + 1; sg[s][c] = rnd(&r) < .5f ? -1 : 1; perm[s][c] = c; }
        for (int c = CH - 1; c > 0; c--) { int j = (int)(rnd(&r) * (c + 1)), t = perm[s][c]; perm[s][c] = perm[s][j]; perm[s][j] = t; }
    }
    for (int c = 0; c < CH; c++) {
        float d = .103f * powf(2.05f, (c + .35f * rnd(&r)) / CH);
        fd[c] = (int)(d * FS) | 1; fg[c] = powf(10, -3 * d / rt); modp[c] = rnd(&r) * 6.28f;
    }
}

static inline void hadamard(float *x) {
    float32x4_t a = vld1q_f32(x), b = vld1q_f32(x + 4), s, d;
    s = vaddq_f32(a, b); d = vsubq_f32(a, b);
    a = vuzp1q_f32(s, d); b = vuzp2q_f32(s, d); s = vaddq_f32(a, b); d = vsubq_f32(a, b);
    a = vuzp1q_f32(s, d); b = vuzp2q_f32(s, d); s = vaddq_f32(a, b); d = vsubq_f32(a, b);
    vst1q_f32(x, vmulq_n_f32(s, .35355339f)); vst1q_f32(x + 4, vmulq_n_f32(d, .35355339f));
}

static void room_block(float *out) {
    float mo[CH], dm[CH];                   // some of the delays wander: no ringing
    for (int c = 0; c < CH; c++) {
        mo[c] = modo[c];
        if (c % 2 == 0) { modp[c] += (.17f + .05f * c) * 2 * PI * B / FS; if (modp[c] > 2 * PI) modp[c] -= 2 * PI; modo[c] = 14 + 14 * sinf(modp[c]); }
        dm[c] = (modo[c] - mo[c]) / B;
    }
    const float32x4_t damp = vdupq_n_f32(.34f), low = vdupq_n_f32(.011f);
    float32x4_t l0 = vld1q_f32(lp), l1 = vld1q_f32(lp + 4), h0 = vld1q_f32(hp), h1 = vld1q_f32(hp + 4);
    const float32x4_t g0 = vld1q_f32(fg), g1 = vld1q_f32(fg + 4);
    for (int i = 0; i < B; i++) {
        float e = echo_[ep];
        e_lp += .22f * (e - e_lp);
        echo_[ep] = wet[i] * .5f + e_lp * .42f;
        if (++ep == ECHO) ep = 0;
        float x[CH], early = 0, sum = 0;
        for (int c = 0; c < CH; c++) x[c] = (wet[i] * .8f + e_lp * .5f) * .35355339f;
        for (int s = 0; s < 4; s++) {
            vst1q_f32(db[s][wp & DM], vld1q_f32(x)); vst1q_f32(db[s][wp & DM] + 4, vld1q_f32(x + 4));
            for (int c = 0; c < CH; c++) { int p = perm[s][c]; x[c] = db[s][(wp - dd[s][p]) & DM][p] * sg[s][c]; }
            hadamard(x);
            if (s == 2) for (int c = 0; c < CH; c++) early += c & 1 ? -x[c] : x[c];
        }
        float v[CH];
        for (int c = 0; c < CH; c++) {
            float d = fd[c] + mo[c];
            mo[c] += dm[c];
            int k = (int)d;
            float fr = d - k;
            v[c] = fb[(wp - k) & FM][c] * (1 - fr) + fb[(wp - k - 1) & FM][c] * fr;
        }
        float32x4_t v0 = vld1q_f32(v), v1 = vld1q_f32(v + 4);
        l0 = vmlaq_f32(l0, damp, vsubq_f32(v0, l0)); l1 = vmlaq_f32(l1, damp, vsubq_f32(v1, l1));
        h0 = vmlaq_f32(h0, low, vsubq_f32(l0, h0)); h1 = vmlaq_f32(h1, low, vsubq_f32(l1, h1));
        float32x4_t o0 = vmulq_f32(vsubq_f32(l0, h0), g0), o1 = vmulq_f32(vsubq_f32(l1, h1), g1);
        sum = (vaddvq_f32(o0) + vaddvq_f32(o1)) * (2.f / CH);
        float32x4_t q = vdupq_n_f32(sum);
        vst1q_f32(fb[wp], vaddq_f32(vld1q_f32(x), vsubq_f32(o0, q)));
        vst1q_f32(fb[wp] + 4, vaddq_f32(vld1q_f32(x + 4), vsubq_f32(o1, q)));
        float far = v[0] - v[1] + v[2] - v[3] + v[4] - v[5] + v[6] - v[7];
        wp = (wp + 1) & FM;
        float y = dry[i] + (.35f * far + .125f * early) * .95f;
        hp1 = .987f * (hp1 + y - hx);
        hx = y;
        out[i] = hp1;
    }
    vst1q_f32(lp, l0); vst1q_f32(lp + 4, l1); vst1q_f32(hp, h0); vst1q_f32(hp + 4, h1);
}

// --- the music -----------------------------------------------------------------------

// Five tones each; a new scale keeps most of the last one's: the light changes, not the place.
static const int8_t SCALES[7][5] = {
    {0, 3, 5, 7, 10}, {0, 2, 3, 7, 10}, {0, 3, 5, 8, 10}, {0, 3, 5, 7, 9}, {2, 3, 7, 8, 10}, {0, 2, 4, 7, 9}, {0, 2, 5, 7, 10}};
enum { HOME_SC, NEXT_SC, END_SC = 5, UP_SC };
static const int8_t KEYS[8] = {0, 3, -2, 5, -4, 2, -5, 0};      // semitones, by flight
static const double SPLIT[5] = {0, .29, .5, .77, 1};            // where a beat's four parts begin: not quite even, on every level
#define BASE 60
#define T0 1.7                              // a note of level 0 at first, seconds
#define LOW (-13)                           // the levels: a note of level k lasts T0 * 4**(k + s)
#define HIGH 9
#define TOP 3                               // beats are counted on this one; the ones above are even

static struct {
    int flight, stage, name, scale, order;
    double theta, s, t;
    float lz, fade, handful, since;
    long n[HIGH - LOW + 1];                 // the next note of each level
    int on[HIGH - LOW + 1];
} M = {.flight = -1};

static long series(long n) {
    long v = 0;                             // from the highest bit down
    for (int i = 62; i >= 0; i--)
        if (n >> i) v = n >> i & 1 ? v + 1 : -v;
    return v;
}

// When a level's note n begins and how long it lasts, in beats.
static double onset(long n, int level, double *len) {
    if (level > TOP) { *len = ldexp(1, 2 * (level - TOP)); return n * *len; }
    int d = TOP - level;
    double u = n >> 2 * d, w = 1;
    for (int i = d - 1; i >= 0; i--) { int q = n >> 2 * i & 3; u += w * SPLIT[q]; w *= SPLIT[q + 1] - SPLIT[q]; }
    *len = w;
    return u;
}

// The first note of a level that begins after `u`.
static long after(double u, int level) {
    if (level > TOP) return (long)(u / ldexp(1, 2 * (level - TOP))) + 1;
    long n = (long)u;
    u -= n;
    for (int i = level; i < TOP; i++) {
        int q = 3;
        while (q && u < SPLIT[q]) q--;
        u = (u - SPLIT[q]) / (SPLIT[q + 1] - SPLIT[q]);
        n = n * 4 + q;
    }
    return n + 1;
}

static void sing(long n, float dur, int wait) {
    float x = logf(dur / 1.5f) / logf(4), a = x / (x < 0 ? .8f : 1);
    a = expf(-a * a);                       // the near ones loud; the small and the vast faint
    if (a < .09f) return;
    int h = (n ^ n >> 1) & 7;               // rests: the same ones on every level
    if (n % 4 && dur < 2.5f && (h == 3 || h == 6)) return;
    if (dur < .45f && (h == 1 || h == 4 || h == 6 || h == 7 || (int)M.handful % 3 == 1)) return;     // glitter comes in handfuls
    if (n % 4 == 0 && dur < .9f) a *= .55f; // the slower level has this one too
    long deg = series(n), oct = deg >= 0 ? deg / 5 : -((4 - deg) / 5);
    float c = 1 - 8 * x;                    // the slower the lower: more and more of its notes an octave down
    int key = KEYS[M.flight & 7], m = BASE + key + SCALES[M.scale][deg - 5 * oct] + 12 * oct + 12 * (int)floorf(c / 12 + rnd(&R));
    while (m < 53) m += 12;
    while (m > 93) m -= 12;
    float g = M.fade * (dur < 3 ? .62f + .38f * sinf(2 * PI * (M.t / 19 - .12)) : 1) * a * (.82f + .30f * rnd(&R)) * (n % 4 == 0 ? 1.12f : .9f);
    wait += rnd(&R) * .03f * FS;
    if (g < .004f) return;
    if (dur < .42f) strike('c', m < 72 ? m + 12 : m, .36f * g, .05f, wait);
    else if (dur < 1) strike('m', m, .62f * g, .35f, wait);
    else if (dur < 3.4f) strike('e', m, .66f * g, .62f, wait);
    else {
        swell(m, .62f * g, fminf(9, dur * 1.35f), .75f);
        strike('e', m, .40f * g, .3f, wait);
    }
}

static void compose(const struct say *q) {
    const float dt = (float)B / FS;
    M.t += dt;
    if (q->flight != M.flight || (M.stage == OWN) != (q->stage == OWN)) {
        // another flight; the last one's notes ring on
        M.scale = HOME_SC;
        if (q->flight != M.flight || q->stage != OWN) { M.s = M.theta = 0; M.fade = 0; memset(M.on, 0, sizeof M.on); }
        M.flight = q->flight; M.lz = q->lz; M.name = 0; M.since = 0;
        M.stage = q->stage;
    }
    M.since += dt;
    M.handful += dt / 9;
    if (q->name && q->name != M.name) {
        M.scale = q->name == 1 ? END_SC : NEXT_SC + M.order++ % 4;
        M.since = 0;
        int key = KEYS[M.flight & 7];
        strike('g', BASE - 12 + key + SCALES[M.scale][0] + (key < 0 ? 12 : 0), .55f, 9, FS * 15 / 100);
    } else if (M.since > 50 && (q->stage == IN || q->stage == OWN)) {
        M.scale = NEXT_SC + M.order++ % 4;  // a long way without a name: another light all the same
        M.since = 0;
    }
    M.name = q->name;
    if (q->stage == OUT && M.stage != OUT) M.scale = UP_SC;
    M.stage = q->stage;

    float step = (q->lz - M.lz) * (1 - expf(-dt / .08f));       // between the picture's frames
    M.lz += step;
    M.s -= step / (q->stage == OUT ? 9.5f : 13);
    M.s = fmin(9, fmax(-6, M.s));
    float want = q->stage == IN ? 1 : q->stage == STILL ? .75f : q->stage == OUT ? .85f : q->stage == THERE ? .55f
               : q->stage == OWN ? (fabsf(step) > .001f ? .9f : .35f) : .25f;
    M.fade += (want - M.fade) * (1 - expf(-dt / 2.2f));

    double beat = T0 * 64 * pow(4, M.s), move = dt / beat, was = M.theta;
    M.theta += move;
    for (int l = LOW; l <= HIGH; l++) {
        double d = T0 * pow(4, l + M.s);
        int i = l - LOW;
        if (d < .1 || d > 30) { M.on[i] = 0; continue; }
        if (!M.on[i]) { M.on[i] = 1; M.n[i] = was > 0 ? after(was, l) : 0; }
        for (int k = 0;; k++) {
            double len, u = onset(M.n[i], l, &len);
            if (u > M.theta) break;
            if (k > 8) { M.n[i] = after(M.theta, l); break; }
            sing(M.n[i]++, len * beat, u > was ? (int)((u - was) / move * B) : 0);
        }
    }
}

// --- all of it ----------------------------------------------------------------------

#define LEVEL 6.f                           // a flight's loudest places come close to full scale
static float vol;

static void block(const struct say *q, float gain, float *out) {
    memset(dry, 0, sizeof dry); memset(wet, 0, sizeof wet);
    compose(q);
    for (Voice *v = voice; v < voice + VOICES; v++) if (v->groups) voice_block(v);
    for (Pad *p = pad; p < pad + PADS; p++) if (p->len) pad_block(p);
    room_block(out);
    float to = vol + (gain - vol) * (gain < vol ? .08f : .03f), d = (to - vol) / B;
    for (int i = 0; i < B; i++) { out[i] = tanhf(out[i] * LEVEL) * vol; vol += d; }
    vol = to;
}

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

static int render(const char *lines, double seconds, const char *to) {
    FILE *f = fopen(lines, "r"), *o = fopen(to, "wb");
    if (!f || !o) { perror("sound"); return 1; }
    make_loops(NULL);
    struct say q = {.gain = 1};
    char l[256];
    float out[B], peak = 0;
    vol = 1;
    double t0 = now(), worst = 0;
    int voices = 0, pads = 0, frame = -1;
    for (int b = 0; b < seconds * FS / B; b++) {
        for (; frame < (int)(b * (double)B / FS * 30); frame++)
            if (fgets(l, sizeof l, f)) sscanf(l, "%d %d %f %d", &q.flight, &q.stage, &q.lz, &q.name);
        double t = now();
        block(&q, 1, out);
        t = now() - t;
        if (t > worst) worst = t;
        int a = 0, p = 0;
        for (int i = 0; i < VOICES; i++) a += voice[i].groups > 0;
        for (int i = 0; i < PADS; i++) p += pad[i].len > 0;
        if (a > voices) voices = a;
        if (p > pads) pads = p;
        for (int i = 0; i < B; i++) if (fabsf(out[i]) > peak) peak = fabsf(out[i]);
        fwrite(out, sizeof out, 1, o);
    }
    fprintf(stderr, "%.0f s: %.1f %% of a core, longest block %.2f ms of 10; at once %d voices, %d long tones; peak %.2f\n",
            seconds, 100 * (now() - t0) / seconds, worst * 1000, voices, pads, peak);
    return fclose(o);
}

// Opens the speaker: its fd, -1 if somebody else has it, -2 for no such thing.
static int speaker(const char *dev) {
#ifdef __linux__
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
    RANGE(SNDRV_PCM_HW_PARAM_PERIOD_SIZE, 480, 2048);
    RANGE(SNDRV_PCM_HW_PARAM_PERIODS, 4, 8);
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
#else
    (void)dev;
    return -2;
#endif
}

static int late;
static int play(int fd, const int16_t *s, int n) {
#ifdef __linux__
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
#else
    (void)fd; (void)s; (void)n;
#endif
    return 0;
}

static int serve(const char *fifo, const char *dev) {
    int in = open(fifo, O_RDONLY | O_CLOEXEC);      // (waits for the app)
    if (in < 0) { perror(fifo); return 1; }
    fcntl(in, F_SETFL, fcntl(in, F_GETFL) | O_NONBLOCK);
    setpriority(PRIO_PROCESS, 0, -12);
    pthread_t th;
    pthread_create(&th, NULL, make_loops, (void *)1);
    room_init(6.5f);
    int real = !strncmp(dev, "/dev/", 5), out = -1, heard = 0;
    FILE *file = real ? NULL : fopen(dev, "wb");
    if (!real && !file) { perror(dev); return 1; }
    struct say q, x;
    double last = now(), start = last, busy = 0;
    long made = 0;
    static float y[B];
    static int16_t s[2 * B];
    for (;;) {
        ssize_t k;
        double t = now();
        while ((k = read(in, &x, sizeof x)) == sizeof x) if (x.magic == MAGIC) { q = x; heard = 1; last = t; }
        int gone = k == 0 || t - last > GONE_S;
        if (gone && (!heard || vol < 1e-4f || (real && out < 0))) break;
        if (!heard) { usleep(5000); continue; }
        if (real && out < 0) {
            out = speaker(dev);
            if (out == -2) { fprintf(stderr, "sound: no speaker (%s)\n", dev); break; }
            if (out < 0) { usleep(300000); continue; }      // somebody else's for now
            vol = 0;
        }
        double c = now();
        block(&q, gone || t - last > STALE_S ? 0 : q.gain, y);
        for (int i = 0; i < B; i++) s[2 * i] = s[2 * i + 1] = (int16_t)lrintf(y[i] * 32000);
        busy += now() - c;
        made++;
        if (real) {
            if (play(out, s, B) < 0) { perror("sound"); close(out); out = -1; usleep(300000); }
        } else {
            for (int i = 0; i < B; i++) s[i] = s[2 * i];
            fwrite(s, 2, B, file);
            fflush(file);
            double ahead = start + made * (double)B / FS - now();
            if (ahead > 0) usleep(ahead * 1e6);
        }
        if (made % 1000 == 0) { fprintf(stderr, "sound: %ld s, %.1f %% of a core, late %d\n", made / 100, busy * 10, late); busy = 0; }
    }
    if (out >= 0) close(out);
    return 0;
}

int main(int c, char **v) {
#ifdef __aarch64__
    uint64_t f;
    __asm__("mrs %0, fpcr" : "=r"(f));
    __asm__("msr fpcr, %0" : : "r"(f | 1 << 24));           // the tiniest numbers are zero: they would be slow
#endif
    if (c == 4 && !strcmp(v[1], "--serve")) return serve(v[2], v[3]);
    if (c == 5 && !strcmp(v[1], "--render")) { room_init(6.5f); return render(v[2], atof(v[3]), v[4]); }
    fprintf(stderr, "sound --serve FIFO DEVICE | --render LINES SECONDS OUT\n");
    return 2;
}
