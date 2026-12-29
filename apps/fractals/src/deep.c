// Points closer together than double can tell apart.
//
// One orbit, the reference, is worked out exactly (some hundred bits). Every
// point of the picture only follows its distance d from that orbit, which is
// a small number, and small numbers a double holds to 16 digits however small
// they are: with z = Z + d, z*z + c becomes d -> (2 Z + d) d + dc.
//
// Two things make it right and fast:
//  - Where a point comes nearer to 0 than it is to the reference, it starts
//    over at the reference's own start (which is at 0) with d = z. So there
//    are no glitches, and any reference will do.
//  - As long as d is tiny, a whole run of steps is one linear map:
//    d -> M d + N dc. Those are worked out beforehand for runs of 2, 4, 8 ...
//    steps, with the size of d up to which they hold (r).
#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "fractal.h"

// --- exact numbers -----------------------------------------------------------
// Only the upper `n` limbs of a number are used where a function takes n.

static int cmp_mag(const big_t *a, const big_t *b)
{
    for (int i = LIMBS - 1; i >= 0; i--)
        if (a->m[i] != b->m[i])
            return a->m[i] < b->m[i] ? -1 : 1;
    return 0;
}

static void add_signed(big_t *r, const big_t *a, const big_t *b, int bneg)
{
    big_t t;
    if (a->neg == bneg) {
        unsigned __int128 c = 0;
        for (int i = 0; i < LIMBS; i++) {
            c += (unsigned __int128)a->m[i] + b->m[i];
            t.m[i] = (uint64_t)c;
            c >>= 64;
        }
        t.neg = a->neg;
    } else {
        int s = cmp_mag(a, b);
        const big_t *g = s < 0 ? b : a, *l = s < 0 ? a : b;
        uint64_t borrow = 0;
        for (int i = 0; i < LIMBS; i++) {
            unsigned __int128 d = (unsigned __int128)g->m[i] - l->m[i] - borrow;
            t.m[i] = (uint64_t)d;
            borrow = (uint64_t)(d >> 64) & 1;
        }
        t.neg = s < 0 ? bneg : a->neg;
        if (!s)
            t.neg = 0;
    }
    *r = t;
}

void big_add(big_t *r, const big_t *a, const big_t *b) { add_signed(r, a, b, b->neg); }
static void big_sub(big_t *r, const big_t *a, const big_t *b) { add_signed(r, a, b, !b->neg); }

static void big_mul(big_t *r, const big_t *a, const big_t *b, int n)
{
    uint64_t t[2 * LIMBS] = {0};
    const uint64_t *x = a->m + LIMBS - n, *y = b->m + LIMBS - n;
    for (int i = 0; i < n; i++) {
        uint64_t c = 0;
        for (int j = 0; j < n; j++) {
            unsigned __int128 p = (unsigned __int128)x[i] * y[j] + t[i + j] + c;
            t[i + j] = (uint64_t)p;
            c = (uint64_t)(p >> 64);
        }
        t[i + n] = c;
    }
    big_t q;
    memset(&q, 0, sizeof q);
    memcpy(q.m + LIMBS - n, t + n - 1, n * 8);      // n - 1 of the 2n - 2 fraction limbs go
    q.neg = a->neg != b->neg;
    *r = q;
}

double big_double(const big_t *a)
{
    int i = LIMBS - 1;
    while (i > 0 && !a->m[i])
        i--;
    double d = (double)a->m[i];
    if (i > 0)
        d += ldexp((double)a->m[i - 1], -64);
    d = ldexp(d, 64 * (i - FRAC));
    return a->neg ? -d : d;
}

void big_from_double(big_t *r, double d)
{
    memset(r, 0, sizeof *r);
    r->neg = d < 0;
    d = fabs(d);
    for (int i = LIMBS - 1; i >= 0 && d > 0; i--) {
        uint64_t w = (uint64_t)d;
        r->m[i] = w;
        d = ldexp(d - (double)w, 64);
    }
}

static void big_chop(big_t *a, int n)
{
    memset(a->m, 0, (LIMBS - n) * 8);
}

// z -> f(z) + c
static void big_step(int formula, big_t *x, big_t *y, const big_t *cx, const big_t *cy, int n)
{
    big_t x2, y2, xy, t;
    big_mul(&x2, x, x, n);
    big_mul(&y2, y, y, n);
    if (formula == CUBIC) {
        big_add(&t, &x2, &x2); big_add(&t, &t, &x2); big_sub(&t, &t, &y2);      // 3 x2 - y2
        big_mul(&xy, &t, y, n);
        big_add(&t, &y2, &y2); big_add(&t, &t, &y2); big_sub(&t, &x2, &t);      // x2 - 3 y2
        big_mul(&t, &t, x, n);
        big_add(x, &t, cx);
        big_add(y, &xy, cy);
        return;
    }
    big_mul(&xy, x, y, n);
    big_add(&xy, &xy, &xy);
    big_sub(&t, &x2, &y2);
    if (formula == SHIP)
        xy.neg = 0;
    if (formula == TRICORN)
        xy.neg = !xy.neg;
    if (formula == CELTIC)
        t.neg = 0;
    big_add(x, &t, cx);
    big_add(y, &xy, cy);
}

// --- a reference orbit ---------------------------------------------------------

typedef struct { double x, y; } pt_t;
typedef struct { double m[4], n[4]; } run_t;    // rows of the matrices for d and dc
#define LEVELS 20

typedef struct {
    big_t cx, cy, x, y;     // c, and z where the orbit ends so far
    pt_t *z;
    int len, cap, gone;     // points in z; it has left
    int limbs;
    // runs[l][i]: 2^l steps from point 1 + i 2^l on
    run_t *run[LEVELS + 1];
    double *r[LEVELS + 1];
    int count[LEVELS + 1], levels;
    int built;              // len when they were made
    double dcmax;           // for |dc| up to this
} orbit_t;

struct deep {
    orbit_t zero, mid;      // from 0; Julia sets: from the reference point too
    big_t re, im;           // the reference point
    int formula, julia, limbs, valid;
    double jx, jy;
    double dx, dy;          // from there to the picture's middle
};

deep_t *deep_new(void) { return calloc(1, sizeof(deep_t)); }

static void orbit_start(orbit_t *o, const big_t *x, const big_t *y, const big_t *cx, const big_t *cy, int limbs)
{
    o->x = *x; o->y = *y; o->cx = *cx; o->cy = *cy;
    big_chop(&o->x, limbs); big_chop(&o->y, limbs);
    big_chop(&o->cx, limbs); big_chop(&o->cy, limbs);
    o->limbs = limbs;
    o->gone = o->built = o->levels = 0;
    if (!o->cap)
        o->z = malloc((o->cap = 4096) * sizeof(pt_t));
    o->z[0] = (pt_t){big_double(&o->x), big_double(&o->y)};
    o->len = 1;
}

// Go on until it leaves or has n points.
static void orbit_extend(orbit_t *o, int formula, int n)
{
    while (o->len < n && !o->gone) {
        big_step(formula, &o->x, &o->y, &o->cx, &o->cy, o->limbs);
        pt_t p = {big_double(&o->x), big_double(&o->y)};
        if (o->len == o->cap)
            o->z = realloc(o->z, (o->cap *= 2) * sizeof(pt_t));
        o->z[o->len++] = p;
        o->gone = p.x * p.x + p.y * p.y > BAILOUT;
    }
}

static double norm(const double *m) { return sqrt(m[0] * m[0] + m[1] * m[1] + m[2] * m[2] + m[3] * m[3]); }

static void mat_mul(double *r, const double *a, const double *b)
{
    r[0] = a[0] * b[0] + a[1] * b[2]; r[1] = a[0] * b[1] + a[1] * b[3];
    r[2] = a[2] * b[0] + a[3] * b[2]; r[3] = a[2] * b[1] + a[3] * b[3];
}

// One step near Z as a linear map; returns the size of d it holds for.
#define FINE 3e-8
#define QUICK 0.01          // on the move a hundred times that: twice as fast, and a few points wrong
static double jacobian(int formula, pt_t z, double *m)
{
    double x = 2 * z.x, y = 2 * z.y, a = fabs(z.x), b = fabs(z.y), size = hypot(z.x, z.y), r = 2 * size * FINE;
    switch (formula) {
    case TRICORN:
        m[0] = x; m[1] = -y; m[2] = -y; m[3] = -x;
        break;
    case SHIP: {            // folded along both axes
        double s = (z.x < 0) != (z.y < 0) ? -1 : 1;
        m[0] = x; m[1] = -y; m[2] = s * y; m[3] = s * x;
        r = fmin(r, 0.5 * fmin(a, b));
        break;
    }
    case CELTIC: {          // folded along both diagonals
        double s = a < b ? -1 : 1;
        m[0] = s * x; m[1] = -s * y; m[2] = y; m[3] = x;
        r = fmin(r, 0.35 * fabs(a - b));
        break;
    }
    case CUBIC:
        m[0] = m[3] = 3 * (z.x * z.x - z.y * z.y);
        m[2] = 6 * z.x * z.y; m[1] = -m[2];
        r = size * FINE;
        break;
    default:
        m[0] = x; m[1] = -y; m[2] = y; m[3] = x;
    }
    return r;
}

static void orbit_runs(orbit_t *o, int formula, double dcmax)
{
    if (o->built == o->len && dcmax <= o->dcmax && dcmax > o->dcmax / 64)
        return;
    o->built = o->len;
    o->dcmax = dcmax *= 2;
    int steps = o->len - 2;     // steps from point 1 on
    o->levels = 0;
    for (int l = 1; l <= LEVELS && steps >> l > 0; l++) {
        int n = steps >> l;
        o->run[l] = realloc(o->run[l], n * sizeof(run_t));
        o->r[l] = realloc(o->r[l], n * sizeof(double));
        o->count[l] = n;
        o->levels = l;
        for (int i = 0; i < n; i++) {
            run_t a, b, *q = &o->run[l][i];
            double ra, rb;
            if (l == 1) {
                ra = jacobian(formula, o->z[1 + 2 * i], a.m);
                rb = jacobian(formula, o->z[2 + 2 * i], b.m);
                a.n[0] = a.n[3] = b.n[0] = b.n[3] = 1;
                a.n[1] = a.n[2] = b.n[1] = b.n[2] = 0;
            } else {
                a = o->run[l - 1][2 * i];
                b = o->run[l - 1][2 * i + 1];
                ra = o->r[l - 1][2 * i];
                rb = o->r[l - 1][2 * i + 1];
            }
            mat_mul(q->m, b.m, a.m);
            mat_mul(q->n, b.m, a.n);
            for (int k = 0; k < 4; k++)
                q->n[k] += b.n[k];
            double r = (rb - norm(a.n) * dcmax) / norm(a.m);
            r = r > 0 ? fmin(ra, r) : 0;        // (NaN: 0)
            o->r[l][i] = r;
        }
    }
}

void deep_ready(deep_t *d, const plane_t *v)
{
    double step = hypot(v->ar, v->ai), reach = 0.5 * hypot(v->w, v->h) * step, dx = 0, dy = 0;
    // the digits that tell two pixels apart, and 128 bits more
    int limbs = 1 + (int)ceil((128 - log2(step)) / 64);
    limbs = limbs > LIMBS ? LIMBS : limbs;
    int fresh = !d->valid || d->formula != v->formula || d->julia != v->julia || d->limbs < limbs
                || (v->julia && (d->jx != v->cx || d->jy != v->cy));
    if (!fresh) {
        big_t t;
        big_sub(&t, &v->re, &d->re);
        dx = big_double(&t);
        big_sub(&t, &v->im, &d->im);
        dy = big_double(&t);
        // an old reference does until it is some hundred pictures away
        fresh = fabs(dx) + fabs(dy) > 300 * reach;
    }
    if (fresh) {
        limbs = limbs + 1 > LIMBS ? LIMBS : limbs + 1;      // some depth to spare
        big_t zero, jx, jy;
        memset(&zero, 0, sizeof zero);
        d->re = v->re; d->im = v->im;
        d->formula = v->formula; d->julia = v->julia; d->limbs = limbs;
        d->jx = v->cx; d->jy = v->cy;
        d->valid = 1;
        dx = dy = 0;
        if (v->julia) {
            big_from_double(&jx, v->cx);
            big_from_double(&jy, v->cy);
            orbit_start(&d->mid, &v->re, &v->im, &jx, &jy, limbs);
            orbit_start(&d->zero, &zero, &zero, &jx, &jy, limbs);
        } else {
            orbit_start(&d->zero, &zero, &zero, &v->re, &v->im, limbs);
        }
    }
    int n = v->maxit + 4;
    orbit_extend(&d->zero, v->formula, n);
    orbit_runs(&d->zero, v->formula, v->julia ? 0 : fabs(dx) + fabs(dy) + reach);
    if (v->julia) {
        orbit_extend(&d->mid, v->formula, n);
        orbit_runs(&d->mid, v->formula, 0);
    }
    d->dx = dx;
    d->dy = dy;
}

// |c + d| - |c|, without losing d
static inline double fold(double c, double d)
{
    return c >= 0 ? (c + d >= 0 ? d : -d - 2 * c) : (c + d > 0 ? d + 2 * c : -d);
}

static inline __attribute__((always_inline)) void deep_points(const deep_t *D, const plane_t *v, feed_t *f, const int formula)
{
    const int maxit = v->maxit, julia = v->julia;
    const double strict = v->quick ? QUICK : 1;
    // the picture's first point, from the reference
    const double wx = 0.5 + v->sub_x - v->w / 2.0, wy = v->sig * (0.5 + v->sub_y - v->h / 2.0);
    const double ox = D->dx + v->ar * wx - v->ai * wy, oy = D->dy + v->ar * wy + v->ai * wx;
    uint32_t p;
    int64_t steps = 0;
    while (!*f->stop && feed_next(f, &p)) {
        double i = p & 0xFFFF, j = p >> 16;
        double dcx = ox + i * v->dxr + j * v->dyr, dcy = oy + i * v->dxi + j * v->dyi;
        double dx, dy, zx, zy, r2 = 0;
        const orbit_t *o = &D->zero;
        int m = 0, n = 0, out = UNKNOWN;
        if (julia) {
            o = &D->mid;
            dx = dcx; dy = dcy;
            dcx = dcy = 0;
        } else {
            dx = dcx; dy = dcy;     // the first step: from 0 to c
            m = 1;
        }
        while (n < maxit) {
            const pt_t *Z = &o->z[m];
            zx = Z->x + dx; zy = Z->y + dy;
            r2 = zx * zx + zy * zy;
            double size = fabs(dx) + fabs(dy);
            if (r2 > BAILOUT) {
                out = n;
                break;
            }
            if (fabs(zx) + fabs(zy) < size || m >= o->len - 1) {
                o = &D->zero;       // nearer to 0 than to the reference
                m = 0;
                dx = zx; dy = zy;
                size = fabs(dx) + fabs(dy);
                Z = &o->z[0];
            }
            steps++;
            size *= strict;
            int at = m - 1, l = 0;
            if (m && !(at & 1) && at >> 1 < o->count[1] && o->levels && size < o->r[1][at >> 1]) {
                l = 1;
                while (l < o->levels && !(at & ((2 << l) - 1)) && at >> (l + 1) < o->count[l + 1]
                       && size < o->r[l + 1][at >> (l + 1)])
                    l++;
                const run_t *q = &o->run[l][at >> l];
                double nx = q->m[0] * dx + q->m[1] * dy + q->n[0] * dcx + q->n[1] * dcy;
                dy = q->m[2] * dx + q->m[3] * dy + q->n[2] * dcx + q->n[3] * dcy;
                dx = nx;
                m += 1 << l;
                n += 1 << l;
                continue;
            }
            double X = Z->x, Y = Z->y, a = X + X + dx, b = Y + Y + dy, nx, ny;
            switch (formula) {
            case TRICORN:
                nx = a * dx - b * dy;
                ny = -(a * dy + b * dx);
                break;
            case SHIP:
                nx = a * dx - b * dy;
                ny = 2 * fold(X * Y, X * dy + dx * (Y + dy));
                break;
            case CELTIC:
                nx = fold((X - Y) * (X + Y), a * dx - b * dy);
                ny = a * dy + b * dx;
                break;
            case CUBIC: {           // (3 Z^2 + 3 Z d + d^2) d
                double p1 = 3 * X + dx, q1 = 3 * Y + dy;
                double u = 3 * (X - Y) * (X + Y) + (p1 * dx - q1 * dy), w = 6 * X * Y + (p1 * dy + q1 * dx);
                nx = u * dx - w * dy;
                ny = u * dy + w * dx;
                break;
            }
            default:
                nx = a * dx - b * dy;
                ny = a * dy + b * dx;
            }
            dx = nx + dcx;
            dy = ny + dcy;
            m++;
            n++;
        }
        feed_put(f, p, out, (float)r2);
    }
    f->its += steps;
}

void deep_run(const deep_t *d, const plane_t *v, feed_t *f)
{
    switch (v->formula) {
    case SHIP: deep_points(d, v, f, SHIP); break;
    case TRICORN: deep_points(d, v, f, TRICORN); break;
    case CELTIC: deep_points(d, v, f, CELTIC); break;
    case CUBIC: deep_points(d, v, f, CUBIC); break;
    default: deep_points(d, v, f, MANDELBROT);
    }
}

void deep_slow(const plane_t *v, uint32_t p, int *cnt, double *r2)
{
    double wx = (p & 0xFFFF) + 0.5 + v->sub_x - v->w / 2.0, wy = v->sig * ((p >> 16) + 0.5 + v->sub_y - v->h / 2.0);
    big_t x, y, cx, cy, t;
    big_from_double(&t, v->ar * wx - v->ai * wy);
    big_add(&x, &v->re, &t);
    big_from_double(&t, v->ar * wy + v->ai * wx);
    big_add(&y, &v->im, &t);
    cx = x; cy = y;
    if (v->julia) {
        big_from_double(&cx, v->cx);
        big_from_double(&cy, v->cy);
    }
    for (int n = 0; n < v->maxit; n++) {
        double a = big_double(&x), b = big_double(&y);
        *r2 = a * a + b * b;
        if (*r2 > BAILOUT) {
            *cnt = n;
            return;
        }
        big_step(v->formula, &x, &y, &cx, &cy, LIMBS);
    }
    *cnt = UNKNOWN;
}
