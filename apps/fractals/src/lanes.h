// One escape-time kernel, 12 (float) or 6 (double) points at a time in NEON
// registers. Included by kernels.c once per formula and number type, with
//   NAME   the function       DBL    0: float, 1: double
//   STEP   z -> f(z) + c on vectors x, y, given x2 = x*x and y2 = y*y
//   CARDIOID   1: points of the Mandelbrot set's two big parts are not worked out
// Most points are gone after a few steps: all take the first ones batch by
// batch. Those still there then go through lanes: one whose point is done takes
// the next at once, so a slow point holds up nobody but itself.
#if DBL
#define V float64x2_t
#define M uint64x2_t
#define real double
#define mask_t uint64_t
#define DUPM vdupq_n_u64
#define AT at_d
#define COUNT(m) (int)vaddvq_u64(m)
#define RESULT result_d
#define PER 2
#define LD vld1q_f64
#define ST vst1q_f64
#define LDM vld1q_u64
#define STM vst1q_u64
#define SEL vbslq_f64
#define AND vandq_u64
#define SUBM vsubq_u64
#define DUP vdupq_n_f64
#define VABS vabsq_f64
#define EPS 4e-15
#else
#define V float32x4_t
#define M uint32x4_t
#define real float
#define mask_t uint32_t
#define DUPM vdupq_n_u32
#define AT at_f
#define COUNT(m) (int)vaddvq_u32(m)
#define RESULT result_f
#define PER 4
#define LD vld1q_f32
#define ST vst1q_f32
#define LDM vld1q_u32
#define STM vst1q_u32
#define SEL vbslq_f32
#define AND vandq_u32
#define SUBM vsubq_u32
#define DUP vdupq_n_f32
#define VABS vabsq_f32
#define EPS 6e-7f
#endif
#define K 3                 // vectors side by side: their steps overlap in the pipeline
#define LANES (K * PER)
#define BLOCK 8             // iterations between two looks at who is done
#define START 8             // blocks of the first round, while enough points are left
#define FEW (LANES / 3)     // so many lanes are free before they are filled again
#define ALIGNED __attribute__((aligned(16)))
#define PASTE_(a, b) a##b
#define PASTE(a, b) PASTE_(a, b)
#define QUEUE PASTE(NAME, _queue)
#define FIRST PASTE(NAME, _first)

typedef struct {            // the points that are still there after the first round
    real x[LANES], y[LANES], cx[LANES], cy[LANES];
    uint32_t p[LANES];
    int ran[LANES];         // steps so far
    int n;
} QUEUE;

#define STEPS() \
    for (int k = 0; k < K; k++) { \
        V x2 = x[k] * x[k], y2 = y[k] * y[k], rr = x2 + y2; \
        r[k] = SEL(a[k], rr, r[k]);         /* up to and with the first one outside */ \
        a[k] = AND(a[k], (M)(rr <= far)); \
        n[k] = SUBM(n[k], a[k]); \
        STEP(x[k], y[k], cx[k], cy[k]); \
    }

// The first round for up to LANES points. 0: there are none left.
static inline int FIRST(const plane_t *v, feed_t *f, QUEUE *q, int64_t *its)
{
    uint32_t P[LANES];
    int got = 0;
    if (f->n - f->at >= LANES) {
        memcpy(P, f->in + f->at, sizeof P);
        f->at += LANES;
        got = LANES;
    } else {
        while (got < LANES && feed_next(f, &P[got]))
            got++;
        if (!got)
            return 0;
        for (int i = got; i < LANES; i++)
            P[i] = NOBODY;
    }
    const V far = DUP(BAILOUT);
    V x[K], y[K], r[K], cx[K], cy[K];
    M a[K], n[K], in[K];
#pragma GCC unroll 3
    for (int k = 0; k < K; k++) {
        AT(v, P + k * PER, &x[k], &y[k], &a[k]);
        cx[k] = v->julia ? DUP(v->cx) : x[k];
        cy[k] = v->julia ? DUP(v->cy) : y[k];
        r[k] = DUP(0);
        n[k] = in[k] = (M)(DUP(0) > DUP(1));
        if (CARDIOID && !v->julia) {
            V y2 = y[k] * y[k], w = x[k] - DUP(0.25f), g = w * w + y2, u = x[k] + DUP(1);
            in[k] = AND(a[k], (M)(g * (g + w) < y2 * DUP(0.25f)) | (M)(u * u + y2 < DUP(0.0625f)));
            a[k] = a[k] & ~in[k];
        }
    }
    int ran = 0;
    for (int s = 0; s < START; s++) {
#pragma GCC unroll 8
        for (int b = 0; b < BLOCK; b++)
#pragma GCC unroll 3
            STEPS()
        *its += BLOCK * LANES;
        ran += BLOCK;
        if (COUNT(SUBM(SUBM(SUBM((M)DUPM(0), a[0]), a[1]), a[2])) <= FEW)
            break;
    }
    // everyone's result; nobody's for those still there
    int g = f->got;
#pragma GCC unroll 3
    for (int k = 0; k < K; k++) {
        RESULT(f, g + k * PER, P + k * PER, n[k] | in[k], r[k], a[k]);
        if (vgetq_lane_u64((uint64x2_t)a[k], 0) | vgetq_lane_u64((uint64x2_t)a[k], 1)) {
            real X[PER] ALIGNED, Y[PER] ALIGNED, CX[PER] ALIGNED, CY[PER] ALIGNED;
            mask_t A[PER] ALIGNED;
            ST(X, x[k]); ST(Y, y[k]); ST(CX, cx[k]); ST(CY, cy[k]); STM(A, a[k]);
            for (int i = 0; i < PER; i++)
                if (A[i]) {
                    int e = q->n++;
                    q->x[e] = X[i]; q->y[e] = Y[i]; q->cx[e] = CX[i]; q->cy[e] = CY[i];
                    q->p[e] = P[k * PER + i];
                    q->ran[e] = ran;
                }
        }
    }
    f->got = g + LANES;
    if (f->got > BATCH - LANES)
        feed_flush(f);
    return 1;
}

static void NAME(const plane_t *v, feed_t *f)
{
    real X[LANES] ALIGNED, Y[LANES] ALIGNED, CX[LANES] ALIGNED, CY[LANES] ALIGNED;
    real R[LANES] ALIGNED;                      // |z|^2 where it left
    real SX[LANES] ALIGNED, SY[LANES] ALIGNED;  // z some time ago
    mask_t A[LANES] ALIGNED, N[LANES] ALIGNED;
    uint32_t P[LANES];
    const mask_t maxit = v->maxit;
    int live = 0;
    // An orbit is seen to go in circles if it is back, at the end of a block,
    // where it was at some time since z was last kept. So that has to go back as
    // far as a round is long, times up to BLOCK; but the longer, the later it
    // is seen. Hence in turn: 32 blocks, 64, 128 ... and 32 again.
    const unsigned farthest = maxit / BLOCK / 4;
    unsigned blocks = 0, gap = 32, keep = 32;
    int64_t its = 0;
    QUEUE q;
    q.n = 0;

    // the next point into lane i; an empty lane goes on for nobody
#define TAKE(i) do { \
        while (!q.n && FIRST(v, f, &q, &its)) \
            ; \
        A[i] = ~(mask_t)0; R[i] = 0; SX[i] = SY[i] = 9e9f; \
        if (q.n) { \
            int e_ = --q.n; \
            P[i] = q.p[e_]; X[i] = q.x[e_]; Y[i] = q.y[e_]; CX[i] = q.cx[e_]; CY[i] = q.cy[e_]; \
            N[i] = q.ran[e_]; \
            live++; \
        } else { \
            P[i] = NOBODY; X[i] = Y[i] = CX[i] = CY[i] = 0; N[i] = 0; \
        } \
    } while (0)

    for (int i = 0; i < LANES; i++)
        TAKE(i);
    while (live) {
        V x[K], y[K], r[K], cx[K], cy[K], sx[K], sy[K];
        M a[K], n[K];
        int out;
        const V far = DUP(BAILOUT), eps = DUP(EPS);
        const M most = DUPM(maxit);
#pragma GCC unroll 3
        for (int k = 0; k < K; k++) {
            x[k] = LD(X + k * PER); y[k] = LD(Y + k * PER); r[k] = LD(R + k * PER);
            cx[k] = LD(CX + k * PER); cy[k] = LD(CY + k * PER);
            sx[k] = LD(SX + k * PER); sy[k] = LD(SY + k * PER);
            a[k] = LDM(A + k * PER); n[k] = LDM(N + k * PER);
        }
        int turns = 0;
        do {                // until somebody is done
#pragma GCC unroll 8
            for (int b = 0; b < BLOCK; b++)
#pragma GCC unroll 3
                STEPS()
            turns++;
            blocks++;
            // An orbit that comes back to where it was goes round for ever.
            M free = (M)DUPM(0);
#pragma GCC unroll 3
            for (int k = 0; k < K; k++)
                free = SUBM(free, ~a[k] | (M)(n[k] >= most) | (M)(VABS(x[k] - sx[k]) + VABS(y[k] - sy[k]) < eps));
            out = COUNT(free);
            if (blocks % 32 == 0 && *f->stop) {
                f->its += its;
                return;             // these points stay what they were
            }
            if (blocks >= keep && !out) {
#pragma GCC unroll 3
                for (int k = 0; k < K; k++)
                    sx[k] = x[k], sy[k] = y[k];
                gap = 2 * gap > farthest ? 32 : 2 * gap;
                keep = blocks + gap;
            }
        } while (out < FEW && (!out || (blocks & 7)));
        its += turns * BLOCK * live;
        M loop[K];
#pragma GCC unroll 3
        for (int k = 0; k < K; k++) {
            ST(X + k * PER, x[k]); ST(Y + k * PER, y[k]); ST(R + k * PER, r[k]);
            ST(SX + k * PER, sx[k]); ST(SY + k * PER, sy[k]);
            STM(A + k * PER, a[k]); STM(N + k * PER, n[k]);
            loop[k] = (M)(VABS(x[k] - sx[k]) + VABS(y[k] - sy[k]) < eps);
        }
        mask_t G[LANES] ALIGNED;
        for (int k = 0; k < K; k++)
            STM(G + k * PER, loop[k]);
        for (int i = 0; i < LANES; i++) {
            if (A[i] && N[i] < maxit && !G[i])
                continue;
            if (P[i] == NOBODY) {
                N[i] = 0;                   // round and round
                SX[i] = SY[i] = 9e9f;
                continue;
            }
            feed_put(f, P[i], !A[i] ? (int)N[i] : N[i] >= maxit ? UNKNOWN : INSIDE, (float)R[i]);
            live--;
            TAKE(i);
        }
    }
    f->its += its;
#undef TAKE
}
#undef NAME
#undef STEP
#undef CARDIOID
#undef V
#undef M
#undef real
#undef mask_t
#undef DUPM
#undef AT
#undef COUNT
#undef FEW
#undef RESULT
#undef STEPS
#undef START
#undef ALIGNED
#undef QUEUE
#undef FIRST
#undef PASTE
#undef PASTE_
#undef PER
#undef LD
#undef ST
#undef LDM
#undef STM
#undef SEL
#undef AND
#undef SUBM
#undef DUP
#undef VABS
#undef EPS
#undef K
#undef LANES
#undef BLOCK
