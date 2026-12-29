// The kernels for points that a float or a double tells apart.
#include <arm_neon.h>
#include <math.h>
#include <string.h>

#include "fractal.h"

// Where four (two) points of the list lie, and which of them there are.
static inline void at_f(const plane_t *v, const uint32_t *p, float32x4_t *x, float32x4_t *y, uint32x4_t *there)
{
    uint32x4_t q = vld1q_u32(p);
    float32x4_t i = vcvtq_f32_u32(q & vdupq_n_u32(0xFFFF)), j = vcvtq_f32_u32(q >> 16);
    *there = q != vdupq_n_u32(NOBODY);
    *x = vdupq_n_f32(v->ox) + i * (float)v->dxr + j * (float)v->dyr;
    *y = vdupq_n_f32(v->oy) + i * (float)v->dxi + j * (float)v->dyi;
}

static inline void at_d(const plane_t *v, const uint32_t *p, float64x2_t *x, float64x2_t *y, uint64x2_t *there)
{
    uint64x2_t q = vmovl_u32(vld1_u32(p));
    float64x2_t i = vcvtq_f64_u64(q & vdupq_n_u64(0xFFFF)), j = vcvtq_f64_u64(q >> 16);
    *there = q != vdupq_n_u64(NOBODY);
    *x = vdupq_n_f64(v->ox) + i * v->dxr + j * v->dyr;
    *y = vdupq_n_f64(v->oy) + i * v->dxi + j * v->dyi;
}

// Their results to place g on; not of those that are still there.
static inline void result_f(feed_t *f, int g, const uint32_t *p, uint32x4_t n, float32x4_t r, uint32x4_t there)
{
    vst1q_u32(f->p + g, vld1q_u32(p) | there);
    vst1q_s32(f->cnt + g, vreinterpretq_s32_u32(n));
    vst1q_f32(f->r2 + g, r);
}

static inline void result_d(feed_t *f, int g, const uint32_t *p, uint64x2_t n, float64x2_t r, uint64x2_t there)
{
    vst1_u32(f->p + g, vld1_u32(p) | vmovn_u64(there));
    vst1_s32(f->cnt + g, vreinterpret_s32_u32(vmovn_u64(n)));
    vst1_f32(f->r2 + g, vcvt_f32_f64(r));
}

#define S_MANDELBROT(x, y, cx, cy) y = cy + (x + x) * y; x = x2 - y2 + cx
#define S_SHIP(x, y, cx, cy)       y = cy + VABS((x + x) * y); x = x2 - y2 + cx
#define S_TRICORN(x, y, cx, cy)    y = cy - (x + x) * y; x = x2 - y2 + cx
#define S_CELTIC(x, y, cx, cy)     y = cy + (x + x) * y; x = VABS(x2 - y2) + cx
#define S_CUBIC(x, y, cx, cy)      y = cy + (x2 + x2 + x2 - y2) * y; x = cx + (x2 - (y2 + y2 + y2)) * x

#define NAME mandelbrot_f
#define STEP S_MANDELBROT
#define DBL 0
#define CARDIOID 1
#include "lanes.h"
#define NAME ship_f
#define STEP S_SHIP
#define CARDIOID 0
#include "lanes.h"
#define NAME tricorn_f
#define STEP S_TRICORN
#define CARDIOID 0
#include "lanes.h"
#define NAME celtic_f
#define STEP S_CELTIC
#define CARDIOID 0
#include "lanes.h"
#define NAME cubic_f
#define STEP S_CUBIC
#define CARDIOID 0
#include "lanes.h"
#undef DBL
#define DBL 1
#define NAME mandelbrot_d
#define STEP S_MANDELBROT
#define CARDIOID 1
#include "lanes.h"
#define NAME ship_d
#define STEP S_SHIP
#define CARDIOID 0
#include "lanes.h"
#define NAME tricorn_d
#define STEP S_TRICORN
#define CARDIOID 0
#include "lanes.h"
#define NAME celtic_d
#define STEP S_CELTIC
#define CARDIOID 0
#include "lanes.h"
#define NAME cubic_d
#define STEP S_CUBIC
#define CARDIOID 0
#include "lanes.h"

// Newton's method on z^3 = 1, its step times the complex factor c:
// z -> z - c (z - 1/z^2) / 3. The count is a colour position already: a third
// of the palette for each root, and how fast it was reached.
#define NEWTON_KERNEL(NAME, V, M, real, PER, LD, ST, DUP, MAX, SEL, LDM, STM, uintr) \
static void NAME(const plane_t *v, feed_t *f) \
{ \
    enum { K = 4, L = K * PER }; \
    real X[L], Y[L], D[L], E[L]; \
    uintr A[L]; \
    uint32_t P[L]; \
    int N[L], live = 0, turns = 0; \
    const V ar = DUP(v->cx / 3), ai = DUP(v->cy / 3), tiny = DUP(1e-9f), eps = DUP(1.5e-5f); \
    for (int i = 0; i < L; i++) \
        P[i] = NOBODY, A[i] = 0, X[i] = 1, Y[i] = 0, D[i] = E[i] = 1; \
    for (;;) { \
        for (int i = 0; i < L; i++) { \
            if (A[i] && N[i] < v->maxit) \
                continue; \
            if (P[i] != NOBODY) { \
                live--; \
                if (A[i]) { \
                    feed_put(f, P[i], INSIDE, 0); \
                } else { \
                    float a = log2f((float)D[i] + 1e-30f), b = log2f((float)E[i] + 1e-30f), e = -16.0246f; \
                    float part = b > a ? (e - a) / (b - a) : 0; \
                    int root = X[i] > 0 ? 0 : Y[i] > 0 ? 1 : 2; \
                    feed_put(f, P[i], N[i], root + (part < 0 ? 0 : part > 0.999f ? 0.999f : part)); \
                } \
                P[i] = NOBODY; A[i] = 0; \
            } \
            uint32_t p; \
            if (*f->stop || !feed_next(f, &p)) \
                continue; \
            double x, y; \
            plane_at(v, p, &x, &y); \
            P[i] = p; X[i] = x; Y[i] = y; D[i] = E[i] = 1e10f; A[i] = ~(uintr)0; N[i] = 0; \
            live++; \
        } \
        if (!live || (*f->stop && ++turns > 2)) \
            break; \
        for (int k = 0; k < K; k++) { \
            V x = LD(X + k * PER), y = LD(Y + k * PER), d = LD(D + k * PER), e = LD(E + k * PER); \
            M a = LDM(A + k * PER); \
            for (int b = 0; b < 2; b++) { \
                V wr = x * x - y * y, wi = (x + x) * y, q = DUP(1) / MAX(wr * wr + wi * wi, tiny); \
                V fr = x - wr * q, fi = y + wi * q; \
                V sr = ar * fr - ai * fi, si = ar * fi + ai * fr, s = sr * sr + si * si; \
                x = SEL(a, x - sr, x); y = SEL(a, y - si, y); \
                e = SEL(a, d, e); d = SEL(a, s, d); \
                uintr was[PER]; STM(was, a); \
                for (int i = 0; i < PER; i++) \
                    N[k * PER + i] += was[i] & 1; \
                a &= (M)(s >= eps); \
            } \
            ST(X + k * PER, x); ST(Y + k * PER, y); ST(D + k * PER, d); ST(E + k * PER, e); STM(A + k * PER, a); \
        } \
        f->its += 2 * live; \
    } \
}
NEWTON_KERNEL(newton_f, float32x4_t, uint32x4_t, float, 4, vld1q_f32, vst1q_f32, vdupq_n_f32, vmaxq_f32, vbslq_f32, vld1q_u32, vst1q_u32, uint32_t)
NEWTON_KERNEL(newton_d, float64x2_t, uint64x2_t, double, 2, vld1q_f64, vst1q_f64, vdupq_n_f64, vmaxq_f64, vbslq_f64, vld1q_u64, vst1q_u64, uint64_t)

int kernel_fits(const plane_t *v)
{
    double a = hypot(v->ar, v->ai);
    return a > 2e-5 ? 0 : a > 3e-14 || v->formula == NEWTON ? 1 : 2;
}

void kernel_run(const plane_t *v, feed_t *f, int dbl)
{
    static void (*const k[2][FORMULAS])(const plane_t *, feed_t *) = {
        {mandelbrot_f, ship_f, tricorn_f, celtic_f, cubic_f, newton_f},
        {mandelbrot_d, ship_d, tricorn_d, celtic_d, cubic_d, newton_d},
    };
    k[dbl][v->formula](v, f);
}

// log2 of positive floats, to about 1e-4
static inline float32x4_t log2_v(float32x4_t a)
{
    int32x4_t i = vreinterpretq_s32_f32(a);
    float32x4_t e = vcvtq_f32_s32(vsubq_s32(vshrq_n_s32(i, 23), vdupq_n_s32(127)));
    float32x4_t m = vreinterpretq_f32_s32(vorrq_s32(vandq_s32(i, vdupq_n_s32(0x7FFFFF)), vdupq_n_s32(0x3F800000)));
    // least squares over 1..2, exact at both ends
    float32x4_t p = vdupq_n_f32(-0.0803073f);
    p = p * m + 0.6382299f;
    p = p * m - 2.1076127f;
    p = p * m + 4.0598380f;
    p = p * m - 2.5101479f;
    return e + p;
}

// The palette position of a (smooth) count n: 110/1024 of the palette times
// sqrt(n - 3), steep at first, so the far field has colour, and flatter the
// deeper it gets.
void feed_flush(feed_t *f)
{
    int n = f->got;
    f->got = 0;
    if (f->formula == NEWTON) {
        f->points += n;
        for (int i = 0; i < n; i++) {
            uint32_t p = f->p[i];
            int v = IDX_INSIDE;
            if (f->cnt[i] >= 0) {
                int root = (int)f->r2[i];
                float part = f->r2[i] - root;
                v = (int)(65536.0f * (root / 3.0f + (f->cnt[i] - part) / 64)) & 0xFFFF;
                v = v > IDX_TOP ? IDX_TOP : v;
            }
            f->idx[(p >> 16) * f->stride + (p & 0xFFFF)] = v;
        }
        return;
    }
    while (n & 3)                   // round up to whole vectors
        f->p[n++] = NOBODY;
    const float per = f->formula == CUBIC ? 0.6309298f : 1.0f, base = f->formula == CUBIC ? 5.0f : 6.0f;
    uint32x4_t points = vdupq_n_u32(0), unknown = points, late = points;
    int32x4_t top = vdupq_n_s32(0), limit = vdupq_n_s32(f->limit);
    for (int i = 0; i < n; i += 4) {
        int32x4_t c = vld1q_s32(f->cnt + i);
        float32x4_t r = vmaxq_f32(vld1q_f32(f->r2 + i), vdupq_n_f32(4.0f));
        float32x4_t s = vcvtq_f32_s32(c) + (vdupq_n_f32(base - 3) - log2_v(log2_v(r)) * per);
        float32x4_t pos = vsqrtq_f32(vmaxq_f32(s, vdupq_n_f32(0))) * (110.0f / 1024);
        pos = (pos - vrndmq_f32(pos)) * 65536.0f;
        int32x4_t q = vminq_s32(vcvtq_s32_f32(pos), vdupq_n_s32(IDX_TOP));
        // INSIDE and UNKNOWN: 0xFFFF and 0xFFFE
        q = vbslq_s32(vcltq_s32(c, vdupq_n_s32(0)), vaddq_s32(c, vdupq_n_s32(0x10000)), q);
        uint32x4_t p = vld1q_u32(f->p + i), here = p != vdupq_n_u32(NOBODY);
        points = points - here;
        unknown = unknown - (here & (c == vdupq_n_s32(UNKNOWN)));
        c = vreinterpretq_s32_u32(vreinterpretq_u32_s32(c) & here);
        late = late - (c > limit);
        top = vmaxq_s32(top, c);
        uint32x4_t to = (p >> 16) * (uint32_t)f->stride + (p & 0xFFFF);
        to = vbslq_u32(here, to, vdupq_n_u32(NOBODY));
        uint64x2_t two = vreinterpretq_u64_u32(to);
        uint64_t t0 = vgetq_lane_u64(two, 0), t1 = vgetq_lane_u64(two, 1);
        uint64x2_t qq = vreinterpretq_u64_s32(q);
        uint64_t q0 = vgetq_lane_u64(qq, 0), q1 = vgetq_lane_u64(qq, 1);
        uint32_t o;
        if ((o = (uint32_t)t0) != NOBODY) f->idx[o] = (uint16_t)q0;
        if ((o = (uint32_t)(t0 >> 32)) != NOBODY) f->idx[o] = (uint16_t)(q0 >> 32);
        if ((o = (uint32_t)t1) != NOBODY) f->idx[o] = (uint16_t)q1;
        if ((o = (uint32_t)(t1 >> 32)) != NOBODY) f->idx[o] = (uint16_t)(q1 >> 32);
    }
    f->points += vaddvq_u32(points);
    f->unknown += vaddvq_u32(unknown);
    f->late += vaddvq_u32(late);
    int t = vmaxvq_s32(top);
    f->top = t > f->top ? t : f->top;
}
