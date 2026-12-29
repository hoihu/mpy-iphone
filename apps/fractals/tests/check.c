// Checks the engine's arithmetic: every kernel against the exact way, at places
// found by zooming in on each fractal's edge, down to 1e-250. check.sh runs it.
//   check            right or not
//   check bench      how fast each kernel is (on the phone); bench deep: and far in
//   check at FORMULA JULIA ZOOM    prints a place that deep, for main.py's tests
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "fractal.h"

static const char *names[] = {"mandelbrot", "ship", "tricorn", "celtic", "cubic", "newton"};
static atomic_int never;
static uint16_t idx[1 << 20];
static deep_t *deep;

static double now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

void plane_ready(plane_t *v)
{
    v->dxr = v->ar; v->dxi = v->ai;
    v->dyr = -v->sig * v->ai; v->dyi = v->sig * v->ar;
    double x = 0.5 - v->w / 2.0, y = 0.5 - v->h / 2.0;
    v->ox = big_double(&v->re) + x * v->dxr + y * v->dyr;
    v->oy = big_double(&v->im) + x * v->dxi + y * v->dyi;
}

typedef struct { const plane_t *v; const uint32_t *list; int left; } src_t;
static int more(feed_t *f)
{
    src_t *s = f->ctx;
    int n = s->left > 1000 ? 1000 : s->left;
    memcpy(f->in, s->list, n * 4);
    s->list += n; s->left -= n;
    f->at = 0; f->n = n;
    return n > 0;
}

// idx of n points with kernel how (0 float, 1 double, 2 deep); returns seconds
static double run(const plane_t *v, const uint32_t *list, int n, int how, feed_t *f)
{
    src_t s = {v, list, n};
    memset(f, 0, sizeof *f);
    f->more = more; f->ctx = &s; f->stop = &never; f->idx = idx; f->stride = v->w; f->formula = v->formula; f->limit = v->maxit / 2;
    if (how == 2)
        deep_ready(deep, v);
    double t = now();
    if (how == 2)
        deep_run(deep, v, f);
    else
        kernel_run(v, f, how);
    feed_flush(f);
    return now() - t;
}

static int up(const void *a, const void *b) { return *(const int *)a - *(const int *)b; }

static void place(plane_t *v, int formula, int julia, double step)
{
    static const double c[5][2] = {{-0.7436, 0.1318}, {-1.62, -0.03}, {0.4, 0.65}, {-0.9, 0.25}, {0.4, 0.9}};
    memset(v, 0, sizeof *v);
    v->formula = formula; v->julia = julia; v->w = v->h = 48; v->sig = -1; v->maxit = 400;
    v->cx = c[formula][0]; v->cy = c[formula][1];
    // zoom in on whatever is most intricate, 8 times a step
    double a = 3.5 / 48;
    for (;; a /= 8) {
        v->ar = a * 0.8; v->ai = a * 0.6;
        plane_ready(v);
        if (a <= step)
            break;
        static uint32_t list[48 * 48];
        static feed_t f;
        int n = 0;
        for (int y = 0; y < 48; y++)
            for (int x = 0; x < 48; x++)
                list[n++] = x | y << 16;
        static int cnt[48 * 48];
        for (;;) {          // counts, by way of one point at a time
            int best = -1, at = 0, stay = 0, want, order[48 * 48], m = 0;
            for (int i = 0; i < n; i += 1) {
                run(v, list + i, 1, a > 1e-3 ? 0 : a > 1e-9 ? 1 : 2, &f);
                cnt[i] = f.unknown || idx[(list[i] >> 16) * 48 + (list[i] & 0xFFFF)] >= IDX_UNKNOWN ? -1 : f.top;
                stay += cnt[i] < 0;
            }
            for (int i = 0; i < n; i++)
                if (cnt[i] >= 0)
                    order[m++] = cnt[i];
            qsort(order, m, sizeof(int), up);
            want = m ? order[m * 85 / 100] + 1 : 0;
            for (int y = 8; y < 40; y++)
                for (int x = 8; x < 40; x++) {
                    int c = cnt[y * 48 + x];
                    // intricate, but not the very edge, where the last digit decides
                    if (c > best && c < want)
                        best = c, at = x | y << 16;
                }
            if (best > v->maxit / 2 || (stay > n / 2 && v->maxit < 60000)) {
                v->maxit *= 2;
                continue;
            }
            double px = (at & 0xFFFF) + 0.5 - 24, py = v->sig * ((at >> 16) + 0.5 - 24);
            big_t t;
            big_from_double(&t, v->ar * px - v->ai * py); big_add(&v->re, &v->re, &t);
            big_from_double(&t, v->ar * py + v->ai * px); big_add(&v->im, &v->im, &t);
            break;
        }
    }
}

int main(int argc, char **argv)
{
    deep = deep_new();
    static feed_t f;
    if (argc > 1 && !strcmp(argv[1], "bench")) {
        static uint32_t list[1 << 19];
        int n = 0;
        for (int y = 0; y < 700; y++)
            for (int x = 0; x < 700; x++)
                list[n++] = x | y << 16;
        for (int formula = 0; formula < FORMULAS; formula++)
            for (int how = 0; how < 2 + (formula < NEWTON); how++) {
                plane_t v;
                memset(&v, 0, sizeof v);
                v.formula = formula; v.w = v.h = 700; v.sig = -1; v.ar = 4.2 / 700; v.maxit = formula == NEWTON ? 64 : 200;
                v.cx = formula == NEWTON ? 1 : 0;
                plane_ready(&v);
                double t = 9;
                for (int k = 0; k < 8; k++)         // (the clock needs a while to go up)
                    t = fmin(t, run(&v, list, how == 2 ? n / 4 : n, how, &f));
                printf("%-11s %-6s %7.1f ms, %5.0f M iterations a second, %5.1f a point\n", names[formula], how == 2 ? "deep" : how ? "double" : "float",
                       t * 1e3, f.its / t / 1e6, (double)f.its / f.points);
                fflush(stdout);
            }
        for (int formula = 0; formula < 5 && argc > 2; formula++)
            for (double s = 1e-13; s > 1e-60; s *= 1e-23) {
                plane_t v;
                place(&v, formula, 0, s);
                v.ar *= 48 / 200.0; v.ai *= 48 / 200.0; v.w = v.h = 200;
                plane_ready(&v);
                for (int y = 0; y < 200; y++)
                    for (int x = 0; x < 200; x++)
                        list[y * 200 + x] = x | y << 16;
                double t0 = now();
                deep_ready(deep, &v);
                t0 = now() - t0;
                double t = run(&v, list, 40000, 2, &f);
                printf("%-11s deep %.0e  %6.2f us a point, %4.0f steps, limit %d, top %d; reference %.1f ms\n", names[formula], s, t / 40000 * 1e6, (double)f.its / f.points, v.maxit, f.top, t0 * 1e3);
                fflush(stdout);
            }
        return 0;
    }
    if (argc > 4 && !strcmp(argv[1], "at")) {
        plane_t v;
        place(&v, atoi(argv[2]), atoi(argv[3]), atof(argv[4]));
        for (int k = 0; k < 2; k++) {
            const big_t *b = k ? &v.im : &v.re;
            printf("%s", b->neg ? "-" : "");
            for (int i = LIMBS - 1; i >= 0; i--)
                printf("%016llx", (unsigned long long)b->m[i]);
            printf("\n");
        }
        printf("%d\n", v.maxit);
        return 0;
    }
    int bad = 0;
    static const double steps[] = {1e-2, 1e-4, 1e-8, 1e-12, 1e-15, 1e-30, 1e-80, 1e-250};
    for (int formula = 0; formula < 5; formula++)
        for (int julia = 0; julia < 2; julia++)
            for (int s = 0; s < 8; s++) {
                if (argc > 1 && atoi(argv[1]) != formula)
                    continue;
                plane_t v;
                place(&v, formula, julia, steps[s]);
                int first = kernel_fits(&v);
                for (int how = first; how <= 2; how++) {
                    int n = s > 5 ? 16 : 60, wrong = 0, out = 0, worst = 0, noise = 0;
                    unsigned seed = 7;
                    for (int i = 0; i < n; i++) {
                        seed = seed * 1103515245 + 12345;
                        uint32_t p = (seed >> 8) % 48 | (seed >> 16) % 48 << 16;
                        int cnt, got;
                        double r2;
                        deep_slow(&v, p, &cnt, &r2);
                        run(&v, &p, 1, how, &f);
                        got = idx[(p >> 16) * 48 + (p & 0xFFFF)] >= IDX_UNKNOWN ? -1 : f.top;
                        if (cnt == UNKNOWN)
                            cnt = -1;
                        out += cnt >= 0;
                        // the colour, from the exact count
                        feed_t g = f;
                        g.got = 0;
                        uint16_t is = idx[(p >> 16) * 48 + (p & 0xFFFF)];
                        feed_put(&g, p, cnt < 0 ? UNKNOWN : cnt, (float)r2);
                        feed_flush(&g);
                        uint16_t want = idx[(p >> 16) * 48 + (p & 0xFFFF)];
                        int off = (is >= IDX_UNKNOWN) != (want >= IDX_UNKNOWN) ? 65536 : is >= IDX_UNKNOWN ? 0 : abs((int16_t)(is - want));
                        if (off > 400) {
                            // noise? where a thousandth of a pixel changes the exact count, any is right
                            plane_t w = v;
                            int c2, c3;
                            double r;
                            w.sub_x = 1e-3;
                            deep_slow(&w, p, &c2, &r);
                            w.sub_x = 0; w.sub_y = -1e-3;
                            deep_slow(&w, p, &c3, &r);
                            c2 = c2 == UNKNOWN ? -1 : c2;
                            c3 = c3 == UNKNOWN ? -1 : c3;
                            if (c2 != cnt || c3 != cnt) {
                                noise++;
                                continue;
                            }
                        }
                        worst = off > worst ? off : worst;
                        if (off > 400 && getenv("SHOW"))
                            printf("    point %d,%d exact %d r2 %g, here %d (%04x want %04x)\n", p & 0xFFFF, p >> 16, cnt, r2, got, is, want);
                        wrong += off > 400;     // more than one part in 160 of the palette
                        (void)got;
                    }
                    int ok = wrong <= (how == 2 ? 0 : n / 20);     // (one at the very edge of float's or double's digits)
                    bad += !ok;
                    printf("%s %-10s %-5s step %.0e %-6s limit %6d: %2d of %2d leave, %d wrong, worst %d, %d noise\n", ok ? "ok  " : "FAIL", names[formula], julia ? "julia" : "map",
                           steps[s], how == 2 ? "deep" : how ? "double" : "float", v.maxit, out, n, wrong, worst, noise);
                    fflush(stdout);
                }
            }
    printf(bad ? "%d failed\n" : "all good\n", bad);
    return bad != 0;
}
