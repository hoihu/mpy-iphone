// The Fractals engine: what its parts share.
#ifndef FRACTAL_H
#define FRACTAL_H
#include <stdatomic.h>
#include <stdint.h>

enum { MANDELBROT, SHIP, TRICORN, CELTIC, CUBIC, NEWTON, FORMULAS };

#define BAILOUT 1024.0f     // |z|^2 beyond which an orbit is gone (32 for a smooth count)

// What became of a point: the number of iterations it stayed, or
#define INSIDE (-1)         // it never leaves (it goes round in circles)
#define UNKNOWN (-2)        // it was still there at the iteration limit

// A colour position (idx): where in the palette, 0..0xFFEF, or
#define IDX_INSIDE 0xFFFF
#define IDX_UNKNOWN 0xFFFE
#define IDX_HOLE 0xFFFD     // nothing known here yet
#define IDX_TOP 0xFFEF

// Exact numbers: sign and magnitude, 1 limb before the point, up to FRAC after it.
#define FRAC 17
#define LIMBS (FRAC + 1)
typedef struct { uint64_t m[LIMBS]; int neg; } big_t;       // m[LIMBS - 1]: the whole part

// A picture's place in the plane. Its middle is C; pixel (x, y) lies at
// C + A * ((x - w/2) + i * sig * (y - h/2)), the pixel's own middle that is.
typedef struct {
    int formula, julia, w, h, maxit;
    int quick;              // for a picture on the move: deep.c may be less exact
    double ar, ai, sig;
    double cx, cy;          // Julia sets: c. Newton: its step factor
    big_t re, im;           // C
    // worked out from them:
    double ox, oy;          // the first pixel, from 0
    double dxr, dxi, dyr, dyi;
    double sub_x, sub_y;    // moved by this part of a pixel
} plane_t;

void plane_ready(plane_t *v);

static inline void plane_at(const plane_t *v, uint32_t p, double *x, double *y)
{
    double i = p & 0xFFFF, j = p >> 16;
    *x = v->ox + i * v->dxr + j * v->dyr;
    *y = v->oy + i * v->dxi + j * v->dyi;
}

// The points a thread works on (x | y << 16) and what comes out.
#define NOBODY 0xFFFFFFFFu
#define BATCH 256
typedef struct feed {
    uint32_t in[1024];
    int n, at;
    int (*more)(struct feed *);     // fill in[], n and at; 0: no more
    void *ctx;
    int unit;
    atomic_int *stop;
    // done, not yet written
    uint32_t p[BATCH + 16];
    int32_t cnt[BATCH + 16];
    float r2[BATCH + 16];
    int got;
    uint16_t *idx;
    int stride, formula;
    // totals
    int64_t its, points;
    int unknown, late, top;         // at the limit; left in the last half before it; the highest count
    int limit;
} feed_t;

static inline int feed_next(feed_t *f, uint32_t *p)
{
    if (f->at == f->n && !f->more(f))
        return 0;
    *p = f->in[f->at++];
    return 1;
}

void feed_flush(feed_t *f);     // counts to colour positions, into idx

static inline void feed_put(feed_t *f, uint32_t p, int cnt, float r2)
{
    int g = f->got;
    f->p[g] = p;
    f->cnt[g] = cnt;
    f->r2[g] = r2;
    if (++f->got >= BATCH)
        feed_flush(f);
}

// kernels.c: the points of f, in float or double
void kernel_run(const plane_t *v, feed_t *f, int dbl);
int kernel_fits(const plane_t *v);      // 0: float is enough, 1: double, 2: neither

// deep.c: points too close together for double
typedef struct deep deep_t;
deep_t *deep_new(void);
void deep_ready(deep_t *d, const plane_t *v);       // before deep_run; not while one runs
void deep_run(const deep_t *d, const plane_t *v, feed_t *f);
void deep_slow(const plane_t *v, uint32_t p, int *cnt, double *r2);     // the exact way, for tests
double big_double(const big_t *a);
void big_add(big_t *r, const big_t *a, const big_t *b);
void big_from_double(big_t *r, double d);
#endif
