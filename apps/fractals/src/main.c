// The Fractals engine: a program that keeps a picture of the whole display
// up to date in a shared file, asked for it by main.py over two FIFOs.
//
//   fractal --serve DIR W H      DIR/ask, DIR/say (FIFOs), DIR/picture (W x H
//                                pixels), DIR/label (W x LABEL_H pixels: words)
//
// Every pixel has a colour position (idx); colours are looked up at the end,
// so they can move without a point being worked out again.
//
// A picture that fits in a frame's time is worked out whole. Others:
//
// - A finger that drags it: the old picture is moved, the strip that comes in
//   is worked out, then the rest again, in turns that reach each of the 8 x 8
//   neighbours.
// - A picture that grows, shrinks or turns: the threads work on whole pictures
//   (keys) of where it will be a moment later. What is shown goes over from
//   one key to the next, both moved and enlarged to the place it is at; and
//   every key has some of the one before it, so that points count for longer
//   than one picture and fine detail does not flicker (key_step, key_add).
// - At rest it is worked out in grids, each finer than the last. Then the
//   iteration limit is raised where that brings out more, then the edges are
//   smoothed with three more points per pixel.
//
// - On the way in, a flight's or a finger's, main.py has a picture of every
//   doubling kept (the film). The way back out is made of these, at any speed,
//   with nothing worked out (film_play). Meanwhile, or while a picture of the film
//   stands still, better ones of what comes next can be made unseen (NEXT).
//
// The threads do all that between the questions, too.
#include <errno.h>
#include <fcntl.h>
#include <arm_neon.h>
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

#include "fractal.h"

#define MAGIC 0x54435246u
enum { FRAME, LABEL, PALETTE, PAUSE, END, FILM, NEXT };
#define LABEL_H 160
#define MAX_W 2048
#define PAL 4096
#define WORKERS 2
#define PHASES 64
#define MAXIT 400000

typedef struct {            // main.py: ASK
    uint32_t magic, cmd;
    uint32_t formula, julia, moving, shift, dissolve;
    uint32_t size;          // PALETTE: how many; FRAME: 2 play the film; FILM: how many of its pictures stay;
                            //   then `shift` - 1 is one to take out, and `dissolve` 1 or 2 puts what is shown now,
                            //   or has been made as NEXT, in at `label` (2: at full size)
    double ar, ai, sig, cx, cy, zoom, budget;
    int32_t reneg, imneg;
    uint64_t re[LIMBS], im[LIMBS];
    int32_t label_y, label;     // where the words are, and how much of them (0 to 256)
} ask_t;

typedef struct {            // main.py: SAY
    uint32_t magic, changed, maxit, how;
    float done, ms, mits, fresh;
} say_t;

static int W, H;
static uint32_t *picture, *label;
static uint16_t *idx, *old, *raw, *layer[3];
static uint32_t pal[PAL], pal_from[PAL], pal_to[PAL];
static double pal_t0 = -10;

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
    double x = 0.5 + v->sub_x - v->w / 2.0, y = 0.5 + v->sub_y - v->h / 2.0;
    v->ox = big_double(&v->re) + x * v->dxr + y * v->dyr;
    v->oy = big_double(&v->im) + x * v->dxi + y * v->dyi;
}

// --- the threads ------------------------------------------------------------------
// Two of them. A `now` job is something the main thread waits for: it works on
// it too, and the others come when they can. The background job is theirs.

typedef struct points points_t;
typedef struct { feed_t f; int end, slice, held, back; points_t *job; } hand_t;     // what a thread is at

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t wake = PTHREAD_COND_INITIALIZER, rest = PTHREAD_COND_INITIALIZER;
static void (*sync_fn)(void *, int);
static void *sync_arg;
static atomic_int sync_open;
static unsigned sync_gen;
static int sync_in;
static hand_t sync_hand[WORKERS + 1], back_hand[WORKERS];

static void together(void (*fn)(void *, int), void *arg)
{
    pthread_mutex_lock(&lock);
    sync_fn = fn;
    sync_arg = arg;
    sync_gen++;
    sync_open = 1;
    pthread_cond_broadcast(&wake);
    pthread_mutex_unlock(&lock);
    fn(arg, WORKERS);
    pthread_mutex_lock(&lock);
    sync_open = 0;
    while (sync_in)
        pthread_cond_wait(&rest, &lock);
    pthread_cond_broadcast(&wake);      // on with what they were called away from
    pthread_mutex_unlock(&lock);
}

// --- jobs of points -----------------------------------------------------------------

enum { ROWS, TURNS, GRID, HOLES, UNKNOWNS, EDGES };       // GRID: TURNS into `raw`
struct points {
    plane_t v;
    int how;                // 0 float, 1 double, 2 deep
    int kind, first;        // TURNS: from this phase on
    int total;
    int guess;
    int half;               // only the upper half, and a little more
    double deadline;        // 0: none
    uint16_t *idx;
    int stride;
    atomic_int next, done;
    atomic_int *stop;
    // totals
    int64_t its, points;
    int unknown, late, top;
    double busy;
};

static deep_t *deep;
static uint8_t phase_x[PHASES], phase_y[PHASES];

static void phases_make(void)
{
    // 8 x 8 cells, coarse to fine: after 1, 4, 16 and 64 of them an even grid is full
    for (int i = 0; i < PHASES; i++) {
        static const uint8_t bx[4] = {0, 1, 1, 0}, by[4] = {0, 1, 0, 1};
        int x = 0, y = 0;
        for (int l = 0, k = i, s = 4; l < 3; l++, k >>= 2, s >>= 1) {
            x += bx[k & 3] * s;
            y += by[k & 3] * s;
        }
        phase_x[i] = x;
        phase_y[i] = y;
    }
}

static inline int inside(uint16_t v) { return v >= IDX_UNKNOWN; }

static int far_apart(uint16_t a, uint16_t b)
{
    if (inside(a) != inside(b))
        return 1;
    return !inside(a) && abs((int16_t)(a - b)) > 500;
}

// The points of one unit of work into the hand; returns how many.
static int unit_fill(points_t *j, feed_t *f, int u)
{
    int n = 0, w = j->v.w, h = j->v.h, s = j->stride;
    switch (j->kind) {
    case ROWS:
        for (int x = 0; x < w; x++)
            f->in[n++] = x | (uint32_t)u << 16;
        break;
    case TURNS:
    case GRID: {
        int rows = (h + 7) / 8, ph = (j->first + u / rows) % PHASES, y = u % rows * 8 + phase_y[ph], x = phase_x[ph];
        if (y >= (j->half ? h / 2 + 8 : h))
            break;
        // a pixel among four of the set's own is one too
        int guess = j->guess && ph >= 16 && y + 2 < h;
        const uint16_t *a = j->idx + (y & ~1) * s, *b = a + 2 * s;
        for (; x < w; x += 8) {
            int q = x & ~1;
            if (guess && q + 2 < w && a[q] == IDX_INSIDE && a[q + 2] == IDX_INSIDE && b[q] == IDX_INSIDE && b[q + 2] == IDX_INSIDE)
                j->idx[y * s + x] = IDX_INSIDE;
            else
                f->in[n++] = x | (uint32_t)y << 16;
        }
        break;
    }
    case HOLES:
        for (int x = 0, y = u * 8; x < w; x += 8)
            if (j->idx[y * s + x] == IDX_HOLE)
                f->in[n++] = x | (uint32_t)y << 16;
        break;
    case UNKNOWNS:
        for (int x = 0; x < w; x++)
            if (j->idx[u * s + x] == IDX_UNKNOWN)
                f->in[n++] = x | (uint32_t)u << 16;
        break;
    case EDGES: {
        const uint16_t *a = idx + u * s;
        uint16_t *out = j->idx + u * s;
        for (int x = 0; x < w; x++) {
            uint16_t c = a[x];
            out[x] = c;
            if ((x > 0 && far_apart(c, a[x - 1])) || (x + 1 < w && far_apart(c, a[x + 1]))
                || (u > 0 && far_apart(c, a[x - s])) || (u + 1 < h && far_apart(c, a[x + s])))
                f->in[n++] = x | (uint32_t)u << 16;
        }
    }
    }
    return n;
}

static int points_more(feed_t *f)
{
    hand_t *h = f->ctx;
    points_t *j = h->job;
    if (*f->stop || (h->back && sync_open))
        return 0;
    if (j->deadline && now() > j->deadline)
        return 0;
    while (f->at == h->end) {
        int u = atomic_fetch_add(&j->next, 1);
        if (u >= j->total)
            return 0;
        h->held++;
        f->at = f->n = 0;
        h->end = unit_fill(j, f, u);
    }
    f->n = f->n + h->slice < h->end ? f->n + h->slice : h->end;
    return 1;
}

// Work on j with this hand until there is no more, or something else is up.
static void points_work(points_t *j, hand_t *h)
{
    feed_t *f = &h->f;
    f->more = points_more;
    f->ctx = h;
    f->stop = j->stop;
    f->idx = j->idx;
    f->stride = j->stride;
    f->formula = j->v.formula;
    f->limit = j->v.maxit / 2;
    f->its = f->points = 0;
    f->unknown = f->late = f->top = 0;
    h->job = j;
    if (!h->slice)
        h->slice = 64;
    double t = now();
    if (j->how == 2)
        deep_run(deep, &j->v, f);
    else
        kernel_run(&j->v, f, j->how);
    feed_flush(f);
    t = now() - t;
    if (f->points) {            // so many as take about 0.3 ms
        double k = 3e-4 * f->points / (t + 1e-9);
        h->slice = k < 16 ? 16 : k > 1024 ? 1024 : (int)k;
    }
    int left = f->at < h->end;          // it was called away in the middle of a unit
    if (*f->stop)
        left = 0, f->at = f->n = h->end = 0;
    pthread_mutex_lock(&lock);
    j->done += h->held - left;
    h->held = left;
    j->its += f->its;
    j->points += f->points;
    j->unknown += f->unknown;
    j->late += f->late;
    j->top = f->top > j->top ? f->top : j->top;
    j->busy += t;
    pthread_mutex_unlock(&lock);
}

static void points_sync(void *arg, int who)
{
    hand_t *h = &sync_hand[who];
    h->f.at = h->f.n = h->end = h->held = 0;
    points_work(arg, h);
    h->f.at = h->f.n = h->end = h->held = 0;
}

static void points_init(points_t *j, const plane_t *v, int kind, int first, int count, uint16_t *to, int stride, atomic_int *stop)
{
    memset(j, 0, sizeof *j);
    j->v = *v;
    j->how = kernel_fits(v);
    j->kind = kind;
    j->first = first;
    j->total = kind == TURNS || kind == GRID ? count * ((v->h + 7) / 8) : kind == HOLES ? (v->h + 7) / 8 : v->h;
    j->idx = to;
    j->stride = stride;
    j->stop = stop;
}

// --- the picture --------------------------------------------------------------------

static plane_t view;            // what idx shows
static int valid;               // it shows something
static int whole;               // every pixel of it is of this view
static int smooth;              // the three layers are ready too
static int smooth_shown;        // and are being shown
static int turn;                // the phase whose turn it is
static int clean;               // no pixel of idx is worse than its neighbours: the rest can go in between
static double grain;            // idx is blended from points so many pixels apart

// An even grid of points, on its own until it is full: then the others are
// blended from it, and it is shown, or, while the picture grows, is the next `key`.
static plane_t raw_view;
static int raw_n, raw_shown;    // so many of its phases are there (1, 4, 16 or 64); and shown
static int raw_on;              // on with the next finer one by itself
static int keyed;                       // the picture is made of keys, and on the move
static int from_keys;                   // or was: idx does not have it yet
static double raw_t0;           // when its first phase began
static double part_ours = 0.5;      // of the workers' time that is theirs while the picture moves
static double rate, rate_x, rate_y, rate_t;     // how fast it grows (e to the rate, a second), and goes
static double rate_r;           // and turns
static int left_unknown, left_late;     // points at the limit in the whole picture, and just before it
static double cost = 2e-8;      // seconds a point takes one thread
static double extra;            // iterations allowed beyond the usual limit
static double zoom;
static points_t back;           // the background job
static int back_prep;           // before it can run: 1 deep has to be made ready, 2 somebody is at it
static plane_t next;             // what is being made unseen
static double next_zoom;
static int next_on;
static int back_on, back_in, back_even;     // it runs; threads on it; it began with phase 0
static int level;               // EDGES: the layer it makes
static atomic_int stop, never;
static int64_t all_its;
static double all_busy;
static unsigned version, shown; // of idx, and of what the picture was coloured from

static int limit(const plane_t *v)
{
    if (v->formula == NEWTON)
        return 96;
    double l = zoom > 1 ? log2(zoom) : 0, n = (v->julia ? 140 : 220) + 60 * l + extra;
    return n > MAXIT ? MAXIT : (int)n;
}

static void learn(const points_t *j)
{
    if (j->points > 500 && j->busy > 0) {
        double c = j->busy / j->points;
        cost += (c > cost ? 0.5 : 0.3) * (c - cost);
        all_its = j->its;
        all_busy = j->busy;
    }
    if (j->v.formula == NEWTON || j->points < 2000 || j->kind == EDGES || j->kind == UNKNOWNS)
        return;
    if (j->unknown && j->late > j->points / 500 + 20 && extra < 3 * (j->v.maxit - extra))
        extra += 0.3 * j->v.maxit;
    else if (j->top < j->v.maxit / 4)
        extra *= 0.8;
    extra = extra > MAXIT ? MAXIT : extra;
}

// The background job is done: what comes next? (with the lock held)
static int back_next(void)
{
    learn(&back);
    if (back.kind == GRID) {
        raw_n = back.first + back.total / ((H + 7) / 8);
        if (!back.first && keyed) {
            double k = back.busy / WORKERS / (now() - raw_t0 + 1e-6);
            part_ours += 0.3 * ((k < 0.2 ? 0.2 : k > 1 ? 1 : k) - part_ours);
        }
        left_unknown += back.unknown;
        left_late += back.late;
        version++;
        if (!raw_on || raw_n == PHASES)
            return 0;
        plane_t v = back.v;
        points_init(&back, &v, GRID, raw_n, raw_n * 3, raw, W, &stop);
        back.guess = 1;
        return 1;
    }
    if (back.kind == TURNS) {
        clean = whole = 1;
        grain = 1;
        version++;
    }
    if (back.kind == TURNS || back.kind == UNKNOWNS) {
        // Points still there at the limit: would they leave a little later?
        // As long as others did shortly before it.
        plane_t v = view;
        if (back.unknown && !next_on && v.formula != NEWTON && v.maxit < MAXIT && extra < 15 * (v.maxit - extra)
            && back.late > W * H / 2000) {
            v.maxit = v.maxit * 2 > MAXIT ? MAXIT : v.maxit * 2;
            extra += v.maxit - view.maxit;
            view = v;
            points_init(&back, &v, UNKNOWNS, 0, 0, idx, W, &stop);
            back_prep = back.how == 2;
            version++;
            return 1;
        }
        level = 0;
    } else if (++level == 3) {
        smooth = 1;
        version++;
        return 0;
    }
    plane_t v = view;
    v.sub_x = level == 1 ? 0 : 0.5;
    v.sub_y = level == 0 ? 0 : 0.5;
    plane_ready(&v);
    points_init(&back, &v, EDGES, 0, 0, layer[level], W, &stop);
    return 1;
}

static void *worker(void *arg)
{
    int me = (int)(intptr_t)arg;
    unsigned seen = 0;
    pthread_mutex_lock(&lock);
    for (;;) {
        if (sync_open && seen != sync_gen) {
            seen = sync_gen;
            sync_in++;
            pthread_mutex_unlock(&lock);
            sync_fn(sync_arg, me);
            pthread_mutex_lock(&lock);
            if (!--sync_in)
                pthread_cond_signal(&rest);
        } else if (back_on && back_prep == 1 && !stop) {
            plane_t v = back.v;
            back_prep = 2;
            back_in++;
            pthread_mutex_unlock(&lock);
            deep_ready(deep, &v);
            pthread_mutex_lock(&lock);
            back_in--;
            back_prep = 0;
            pthread_cond_broadcast(&wake);
            if (!back_in)
                pthread_cond_signal(&rest);
        } else if (back_on && !back_prep && !sync_open && !stop && (back.next < back.total || back_hand[me].held)) {
            back_in++;
            pthread_mutex_unlock(&lock);
            points_work(&back, &back_hand[me]);
            pthread_mutex_lock(&lock);
            back_in--;
            if (!stop && back.done == back.total && !back_in) {
                back_on = back_next();
                pthread_cond_broadcast(&wake);
            }
            if (!back_in)
                pthread_cond_signal(&rest);
        } else {
            pthread_cond_wait(&wake, &lock);
        }
    }
    return NULL;
}

static void back_stop(void)
{
    pthread_mutex_lock(&lock);
    stop = 1;
    while (back_in)
        pthread_cond_wait(&rest, &lock);
    if (back_on && back.kind == GRID)
        learn(&back);
    if (back_on && back.kind == TURNS) {
        learn(&back);
        int n = (int)back.next / ((H + 7) / 8);
        turn = (back.first + n) % PHASES;
    }
    back_on = back_prep = 0;
    for (int i = 0; i < WORKERS; i++)
        back_hand[i].f.at = back_hand[i].f.n = back_hand[i].end = back_hand[i].held = 0;
    stop = 0;
    pthread_mutex_unlock(&lock);
}

static void back_start(int first, int count, int even)
{
    pthread_mutex_lock(&lock);
    points_init(&back, &view, TURNS, first, count, idx, W, &stop);
    back.guess = even;
    back_even = even;
    back_on = 1;
    pthread_cond_broadcast(&wake);
    pthread_mutex_unlock(&lock);
}

// Have the grid `raw` made for v: `count` more phases of it.
static void grid_start(const plane_t *v, int count, int on, int prep)
{
    pthread_mutex_lock(&lock);
    if (!raw_n)
        left_unknown = left_late = 0;
    raw_view = *v;
    raw_on = on;
    raw_t0 = now();
    points_init(&back, v, GRID, raw_n, count, raw, W, &stop);
    back_prep = prep && back.how == 2;
    back.guess = 1;
    back_even = 1;
    back_on = 1;
    pthread_cond_broadcast(&wake);
    pthread_mutex_unlock(&lock);
}

static int cell_of(int phases) { return phases >= 64 ? 1 : phases >= 16 ? 2 : phases >= 4 ? 4 : 8; }

// Jobs of whole rows.
static atomic_int row;

static struct { double x, y, xx, xy, yx, yy; } move;      // pixel (0, 0) comes from (x, y)
static const uint16_t *move_from;

static void do_move(void *arg, int who)
{
    (void)arg; (void)who;
    const int64_t one = 1 << 20, w = (int64_t)W << 20, h = (int64_t)H << 20;
    const uint16_t *old = move_from;
    const int64_t ax = (int64_t)(move.xx * one), ay = (int64_t)(move.xy * one);
    for (int y; (y = atomic_fetch_add(&row, 8)) < H;)
        for (int k = y; k < y + 8 && k < H; k++) {
            int64_t u = (int64_t)((move.x + k * move.yx + 0.5) * one), v = (int64_t)((move.y + k * move.yy + 0.5) * one);
            uint16_t *to = idx + k * W;
            if (ax == one && !ay && v >= 0 && v < h) {      // moved, no more
                int s = (int)(u >> 20);
                for (int x = 0; x < W; x++)
                    to[x] = x + s >= 0 && x + s < W ? old[(v >> 20) * W + x + s] : IDX_HOLE;
                continue;
            }
            for (int x = 0; x < W; x++, u += ax, v += ay)
                to[x] = (uint64_t)u < (uint64_t)w && (uint64_t)v < (uint64_t)h ? old[(v >> 20) * W + (u >> 20)] : IDX_HOLE;
        }
}

// The first pixels of all cells are there: the others are blended from them.
static int fill_cell;
static const uint16_t *blend_from;
static uint16_t *blend_to;

static void spread(uint16_t *restrict r, const uint16_t *restrict a)
{
    int c = fill_cell, l = c == 2 ? 1 : c == 4 ? 2 : 3;
    for (int x = 0; x < W; x += c) {
        uint16_t p = a[x], q = x + c < W ? a[x + c] : p;
        int d = p > IDX_TOP || q > IDX_TOP ? 0 : (int16_t)(q - p);
        for (int i = 0; i < c && x + i < W; i++)
            r[x + i] = i * 2 < c || d ? p + ((d * i) >> l) : q;
    }
}

static void do_blend(void *arg, int who)
{
    (void)arg; (void)who;
    int c = fill_cell, l = c == 2 ? 1 : c == 4 ? 2 : 3;
    uint16_t ra[W], rb[W];
    for (int y; (y = atomic_fetch_add(&row, 8)) < H;) {
        spread(ra, blend_from + y * W);
        for (int k = y; k < y + 8 && k < H; k += c) {
            if (k + c < H)
                spread(rb, blend_from + (k + c) * W);
            else
                memcpy(rb, ra, sizeof rb);
            for (int i = 0; i < c && k + i < H; i++) {
                uint16_t *restrict to = blend_to + (k + i) * W;
                for (int x = 0; x < W; x++) {
                    uint16_t p = ra[x], q = rb[x];
                    int16_t d = (int16_t)(q - p);
                    uint16_t m = p + (uint16_t)((d * i) >> l), n = i * 2 < c ? p : q;
                    to[x] = (p > IDX_TOP) | (q > IDX_TOP) ? n : m;
                }
            }
            memcpy(ra, rb, sizeof ra);
        }
    }
}

// Pixels still without a colour take their cell's first.
static void do_fill(void *arg, int who)
{
    (void)arg; (void)who;
    for (int y; (y = atomic_fetch_add(&row, 8)) < H;)
        for (int k = y; k < y + 8 && k < H; k++) {
            uint16_t *to = idx + k * W, *from = idx + y * W;
            for (int x = 0; x < W; x++)
                if (to[x] == IDX_HOLE)
                    to[x] = from[x & -8];
        }
}

// The lower half is the upper one, turned around.
static void do_mirror(void *arg, int who)
{
    (void)arg; (void)who;
    for (int y; (y = atomic_fetch_add(&row, 16)) < H / 2;)
        for (int k = y; k < y + 16 && k < H / 2; k++) {
            const uint16_t *restrict from = idx + k * W;
            uint16_t *restrict to = idx + (H - 1 - k) * W;
            for (int x = 0; x < W; x++)
                to[x] = from[W - 1 - x];
        }
}

static uint32_t shift;

// The words over the picture, white, and a soft shadow so that they can be read
// on anything. Their picture says how much of a pixel is theirs.
static uint8_t *words, *shade;

static void blur(uint8_t *a, int n, int step, int lines, int next, int r)
{
    uint8_t t[MAX_W];
    for (int l = 0; l < lines; l++, a += next) {
        int sum = a[0] * (r + 1);
        for (int i = 0; i < r; i++)
            sum += a[(i < n ? i : n - 1) * step];
        for (int i = 0; i < n; i++) {
            sum += a[(i + r < n ? i + r : n - 1) * step];
            t[i] = sum / (2 * r + 2);
            sum -= a[(i - r > 0 ? i - r : 0) * step];
        }
        for (int i = 0; i < n; i++)
            a[i * step] = t[i];
    }
}

static void label_new(void)
{
    for (int i = 0; i < W * LABEL_H; i++)
        shade[i] = words[i] = label[i] >> 8 & 255;
    for (int k = 0; k < 3; k++) {
        blur(shade, W, 1, LABEL_H, W, 9);
        blur(shade, LABEL_H, W, W, 1, 9);
    }
}

static void label_draw(int y0, int much)
{
    if (much <= 0 || y0 < 0 || y0 + LABEL_H > H)
        return;
    uint32_t *to = picture + y0 * W;
    for (int i = 0; i < W * LABEL_H; i++) {
        int s = shade[i] * 5 / 2, m = words[i] * much >> 8;
        if (!s && !m)
            continue;
        int k = 256 - ((s > 170 ? 170 : s) * much >> 8);
        uint32_t p = to[i], rb = ((p & 0xFF00FF) * k >> 8) & 0xFF00FF, g = ((p & 0xFF00) * k >> 8) & 0xFF00;
        rb = ((rb * (255 - m) + 0xFF00FF * (uint32_t)m) >> 8) & 0xFF00FF;
        g = ((g * (255 - m) + 0xFF00 * (uint32_t)m) >> 8) & 0xFF00;
        to[i] = rb | g;
    }
}

static inline uint32_t colour(uint16_t v)
{
    uint32_t c = pal[((v + shift) & 0xFFFF) >> 4];
    return v > IDX_TOP ? 0 : c;
}

static inline uint32_t mean4(uint32_t p, uint32_t q, uint32_t r, uint32_t s)
{
    uint32_t rb = (p & 0xFF00FF) + (q & 0xFF00FF) + (r & 0xFF00FF) + (s & 0xFF00FF) + 0x20002;
    uint32_t g = (p & 0xFF00) + (q & 0xFF00) + (r & 0xFF00) + (s & 0xFF00) + 0x200;
    return ((rb >> 2) & 0xFF00FF) | ((g >> 2) & 0xFF00);
}

static int soften;      // on the move: where the colours jump from point to point, a point's
                        // is the mean of this many pixels around, or it would flicker

static uint32_t *colour_to;

static void do_colour(void *arg, int who)
{
    (void)arg; (void)who;
    while (soften) {
        int y = atomic_fetch_add(&row, 16), g = soften;
        if (y >= H)
            return;
        for (int k = y; k < y + 16 && k < H; k++) {
            uint32_t *to = colour_to + k * W;
            const uint16_t *a = idx + k * W, *b = k + g < H ? a + g * W : a - g * W;
            for (int x = 0; x < W - g; x++) {
                uint16_t p = a[x], q = a[x + g], r = b[x], s = b[x + g];
                uint16_t d = (uint16_t)(q - p + 400) | (uint16_t)(r - p + 400) | (uint16_t)(s - p + 400);
                to[x] = d < 1024 ? colour(p) : mean4(colour(p), colour(q), colour(r), colour(s));
            }
            for (int x = W - g; x < W; x++)
                to[x] = colour(a[x]);
        }
    }
    for (int y; (y = atomic_fetch_add(&row, 16)) < H;) {
        int n = (y + 16 > H ? H - y : 16) * W;
        uint32_t *to = colour_to + y * W;
        const uint16_t *a = idx + y * W;
        if (!smooth_shown) {
            for (int i = 0; i < n; i++)
                to[i] = colour(a[i]);
            continue;
        }
        const uint16_t *b = layer[0] + y * W, *c = layer[1] + y * W, *d = layer[2] + y * W;
        for (int i = 0; i < n; i++) {
            if (a[i] == b[i] && a[i] == c[i] && a[i] == d[i]) {
                to[i] = colour(a[i]);
                continue;
            }
            to[i] = mean4(colour(a[i]), colour(b[i]), colour(c[i]), colour(d[i]));
        }
    }
}

static void rows(void (*fn)(void *, int))
{
    row = 0;
    together(fn, NULL);
}

// --- pictures in colour, moved and enlarged -------------------------------------------

// Where the rows of a picture come from: W x H colours that show another view.
typedef struct {
    const uint32_t *from;
    int w, h, stride;
    double x, y, xx, xy, yx, yy;        // pixel (0, 0) is at (x, y) there, the next at + (xx, xy)
    int plain;                          // not turned: a row there is a row here
    int lo, hi;                         // plain: these pixels of a row are in it at all
    int at[MAX_W];
    uint8_t part[MAX_W][8];             // of the pixel there and the one after it, of 128
} view_t;

typedef struct { uint32_t row[2][MAX_W]; uint32_t *a, *b; int have; } sampler_t;

static double within(double v, double top) { return v < 0 ? 0 : v > top ? top : v; }

static void view_ready(view_t *q)
{
    q->plain = fabs(q->xy) * W < 0.3 && fabs(q->yx) * H < 0.3 && q->xx > 0;
    q->lo = W;
    q->hi = 0;
    for (int x = 0; x < W && q->plain; x++) {
        double u = q->x + x * q->xx;
        if (u > -0.6 && u < q->w - 0.4) {
            q->lo = x < q->lo ? x : q->lo;
            q->hi = x + 1;
        }
        u = within(u, q->w - 1.001);
        int i = (int)u, f = (int)((u - i) * 128);
        q->at[x] = i;
        for (int k = 0; k < 4; k++) {
            q->part[x][k] = 128 - f;
            q->part[x][k + 4] = f;
        }
    }
}

static void across(uint32_t *restrict to, const uint32_t *restrict from, const view_t *q)
{
    int x = 0;
    for (; x + 1 < W; x += 2) {
        uint16x8_t p = vmull_u8(vld1_u8((const uint8_t *)(from + q->at[x])), vld1_u8(q->part[x]));
        uint16x8_t r = vmull_u8(vld1_u8((const uint8_t *)(from + q->at[x + 1])), vld1_u8(q->part[x + 1]));
        uint16x8_t t = vcombine_u16(vadd_u16(vget_low_u16(p), vget_high_u16(p)), vadd_u16(vget_low_u16(r), vget_high_u16(r)));
        vst1_u8((uint8_t *)(to + x), vrshrn_n_u16(t, 7));
    }
    for (; x < W; x++)
        to[x] = from[q->at[x]];
}

// a and b, f of 128 parts b
static void mix(uint32_t *to, const uint32_t *a, const uint32_t *b, int n, int f)
{
    uint8x8_t k = vdup_n_u8(f), l = vdup_n_u8(128 - f);
    int x = 0;
    for (; x + 3 < n; x += 4) {
        uint8x16_t p = vld1q_u8((const uint8_t *)(a + x)), q = vld1q_u8((const uint8_t *)(b + x));
        uint16x8_t u = vmlal_u8(vmull_u8(vget_low_u8(p), l), vget_low_u8(q), k);
        uint16x8_t v = vmlal_u8(vmull_u8(vget_high_u8(p), l), vget_high_u8(q), k);
        vst1q_u8((uint8_t *)(to + x), vcombine_u8(vrshrn_n_u16(u, 7), vrshrn_n_u16(v, 7)));
    }
    for (; x < n; x++) {
        uint32_t p = a[x], q = b[x];
        uint32_t rb = ((p & 0xFF00FF) * (128 - f) + (q & 0xFF00FF) * f) >> 7, g = ((p & 0xFF00) * (128 - f) + (q & 0xFF00) * f) >> 7;
        to[x] = (rb & 0xFF00FF) | (g & 0xFF00);
    }
}

#define OUT 0xFF000000u
static void sample_turned(uint32_t *to, const view_t *q, int y, int x0, int x1)
{
    const int64_t one = 1 << 16, w = (int64_t)((q->w - 1.001) * one), h = (int64_t)((q->h - 1.001) * one);
    int64_t u = (int64_t)((q->x + y * q->yx) * one), v = (int64_t)((q->y + y * q->yy) * one);
    int64_t du = (int64_t)(q->xx * one), dv = (int64_t)(q->xy * one);
    u += x0 * du;
    v += x0 * dv;
    for (int x = x0; x < x1; x++, u += du, v += dv) {
        int64_t a = u < 0 ? 0 : u > w ? w : u, b = v < 0 ? 0 : v > h ? h : v;
        const uint32_t *p = q->from + (b >> 16) * q->stride + (a >> 16);
        int f = a >> 9 & 127, g = b >> 9 & 127;
        uint8x8_t k = vcreate_u8((uint64_t)f * 0x0101010100000000u + (uint64_t)(128 - f) * 0x01010101u);
        uint16x8_t c = vmull_u8(vld1_u8((const uint8_t *)p), k), d = vmull_u8(vld1_u8((const uint8_t *)(p + q->stride)), k);
        uint16x4_t e = vadd_u16(vget_low_u16(c), vget_high_u16(c)), i = vadd_u16(vget_low_u16(d), vget_high_u16(d));
        uint32x4_t m = vmlal_n_u16(vmull_n_u16(e, 128 - g), i, g);
        uint16x4_t n = vrshrn_n_u32(m, 14);
        to[x] = vget_lane_u32(vreinterpret_u32_u8(vmovn_u16(vcombine_u16(n, n))), 0) & ~OUT;
        if (a != u || b != v)
            to[x] |= OUT;
    }
}

// Row y of what q shows; what is not in it is as its rim. Returns whether the row is.
// Turned, every pixel says for itself: OUT is set in those that are not.
static int sample(uint32_t *to, const view_t *q, sampler_t *s, int y)
{
    if (q->plain) {
        double v = q->y + y * q->yy;
        int in = v > -0.6 && v < q->h - 0.4;
        v = within(v, q->h - 1.001);
        int j = (int)v, f = (int)((v - j) * 128);
        if (j == s->have + 1 && s->have >= 0) {
            uint32_t *t = s->a; s->a = s->b; s->b = t;
            across(s->b, q->from + (j + 1) * q->stride, q);
        } else if (j != s->have) {
            across(s->a, q->from + j * q->stride, q);
            across(s->b, q->from + (j + 1) * q->stride, q);
        }
        s->have = j;
        mix(to, s->a, s->b, W, f);
        return in;
    }
    sample_turned(to, q, y, 0, W);
    return 1;
}

static void sampler_ready(sampler_t *s) { s->a = s->row[0]; s->b = s->row[1]; s->have = -9; }

// Two such pictures in one: `part` of 128 the second, where both are; else the one
// that is.
static struct { view_t a, b; int part; uint32_t *to; } two;

static void sample_out(uint32_t *to, const view_t *q, sampler_t *s, int y)
{
    int in = sample(to, q, s, y);
    if (q->plain)
        for (int x = 0; x < W; x++)
            to[x] = in && x >= q->lo && x < q->hi ? to[x] & ~OUT : to[x] | OUT;
}

static void two_turned(uint32_t *to, sampler_t *s, sampler_t *t, int y)
{
    uint32_t r[MAX_W];
    sample_out(to, &two.b, t, y);
    if (two.a.from)
        sample_out(r, &two.a, s, y);
    uint32_t f = two.part, g = 128 - f;
    for (int x = 0; x < W; x++) {
        uint32_t q = to[x];
        if (two.a.from && r[x] < OUT) {
            uint32_t p = r[x];
            if (q >= OUT)
                q = p;
            else
                q = ((((p & 0xFF00FF) * g + (q & 0xFF00FF) * f) >> 7) & 0xFF00FF) | ((((p & 0xFF00) * g + (q & 0xFF00) * f) >> 7) & 0xFF00);
        }
        to[x] = q < OUT ? q : q >> 2 & 0x3F3F3F;        // in neither
    }
}

static void do_two(void *arg, int who)
{
    (void)arg; (void)who;
    sampler_t s, t;
    uint32_t r[MAX_W];
    for (int y; (y = atomic_fetch_add(&row, 24)) < H;) {
        sampler_ready(&s);
        sampler_ready(&t);
        for (int k = y; k < y + 24 && k < H; k++) {
            uint32_t *to = two.to + k * W;
            if (!two.b.plain || (two.a.from && !two.a.plain)) {
                two_turned(to, &s, &t, k);
                continue;
            }
            int in = sample(to, &two.b, &t, k);
            if (two.part >= 128 && (in || !two.a.from) && two.b.lo == 0 && two.b.hi == W)
                continue;
            if (!two.a.from || !sample(r, &two.a, &s, k))
                continue;
            int lo = two.a.lo, hi = two.a.hi, l = in ? two.b.lo : W, h = in ? two.b.hi : 0;
            if (l >= h) {
                l = hi; h = hi;
            }
            for (int x = lo; x < hi && x < l; x++)      // only in the first
                to[x] = r[x];
            for (int x = h > lo ? h : lo; x < hi; x++)
                to[x] = r[x];
            l = l > lo ? l : lo;
            h = h < hi ? h : hi;
            if (h > l && two.part < 128)
                mix(to + l, r + l, to + l, h - l, two.part);
        }
    }
}

// The keys: the last two pictures the workers had ready, in colour. The picture
// on the move goes over from the one to the other, and each has some of the one
// before it. So points that were worked out long ago still count: what is too
// fine for a few points evens out over many pictures, and nothing flickers.
#define KEPT 58                         // of 128: this much of a key is the one before
static uint32_t *key[2], *thin;         // (and room for one whose points are apart)
static plane_t key_view[2];
static double key_grain[2];
static int key_new;                     // the later one of them; the other
static int key_both;                    // is there as well
static double key_t0, key_fade;         // when it came, and how long the change takes

// Soon the picture is another one: the old goes over into it.
static uint32_t *faded;
static double fade_t0 = -10;
#define FADE_S 0.35

// A cut to somewhere else: what was shown last fades out over what comes.
static uint32_t *gone;
static double gone_t0 = -10;
#define GONE_S 2.4

static struct { int cell; } thin_of;
static void do_thin(void *arg, int who)
{
    (void)arg; (void)who;
    int c = thin_of.cell, w = (W + c - 1) / c;
    for (int y; (y = atomic_fetch_add(&row, 16)) < H;)
        for (int k = (y + c - 1) / c * c; k < y + 16 && k < H; k += c) {
            const uint16_t *a = raw + k * W;
            uint32_t *to = thin + k / c * w;
            for (int x = 0; x < w; x++)
                to[x] = colour(a[x * c]);
        }
}

static void do_fade(void *arg, int who)
{
    int f = *(int *)arg;
    (void)who;
    for (int y; (y = atomic_fetch_add(&row, 16)) < H;)
        mix(colour_to + y * W, faded + y * W, colour_to + y * W, (y + 16 > H ? H - y : 16) * W, f);
}

static void palette_step(void)
{
    double t = (now() - pal_t0) / 0.7;
    if (t > 1.2)
        return;
    int k = t >= 1 ? 256 : (int)(256 * t * t * (3 - 2 * t));
    for (int i = 0; i < PAL; i++) {
        uint32_t a = pal_from[i], b = pal_to[i];
        uint32_t rb = ((a & 0xFF00FF) * (256 - k) + (b & 0xFF00FF) * k) >> 8, g = ((a & 0xFF00) * (256 - k) + (b & 0xFF00) * k) >> 8;
        pal[i] = (rb & 0xFF00FF) | (g & 0xFF00);
    }
    version++;
}

static int palette_moving(void) { return now() - pal_t0 < 0.8; }

// Evenly spaced stops and back to the first.
static void palette_set(const uint32_t *stops, int n, int at_once)
{
    memcpy(pal_from, pal, sizeof pal);
    for (int i = 0; i < PAL; i++) {
        float f = (float)i * n / PAL;
        int k = (int)f;
        float u = f - k, c[3];
        u = u * u * (3 - 2 * u);
        for (int s = 0; s < 3; s++) {
            float a = stops[k] >> (8 * s) & 255, b = stops[(k + 1) % n] >> (8 * s) & 255;
            c[s] = a + (b - a) * u;
        }
        pal_to[i] = (uint32_t)(c[0] + 0.5f) | (uint32_t)(c[1] + 0.5f) << 8 | (uint32_t)(c[2] + 0.5f) << 16;
    }
    pal_t0 = at_once ? now() - 0.8 : now();
    palette_step();
}

static void plane_from(plane_t *v, const ask_t *a, int w, int h)
{
    memset(v, 0, sizeof *v);
    v->formula = a->formula < FORMULAS ? a->formula : 0;
    v->julia = a->julia && v->formula != NEWTON;
    v->w = w; v->h = h;
    v->ar = a->ar; v->ai = a->ai; v->sig = a->sig;
    v->cx = a->cx; v->cy = a->cy;
    memcpy(v->re.m, a->re, sizeof a->re);
    memcpy(v->im.m, a->im, sizeof a->im);
    v->re.neg = a->reneg; v->im.neg = a->imneg;
    plane_ready(v);
}

static int same_big(const big_t *a, const big_t *b) { return a->neg == b->neg && !memcmp(a->m, b->m, sizeof a->m); }

static int is_zero(const big_t *a)
{
    for (size_t i = 0; i < sizeof a->m / sizeof a->m[0]; i++)
        if (a->m[i])
            return 0;
    return 1;
}

// A Julia set around 0 looks the same turned by half a circle, if z and -z go
// to the same place.
static int two_halves(const plane_t *v)
{
    return v->julia && v->formula != CUBIC && v->formula != NEWTON && !(v->w & 1) && !(v->h & 1) && is_zero(&v->re) && is_zero(&v->im);
}

static void blend(const uint16_t *from, uint16_t *to, int cell)
{
    fill_cell = cell;
    blend_from = from;
    blend_to = to;
    rows(do_blend);
}

static void swap(uint16_t **a, uint16_t **b) { uint16_t *x = *a; *a = *b; *b = x; }

static int is_kin(const plane_t *a, const plane_t *b)       // parts of the same picture
{
    return a->formula == b->formula && a->julia == b->julia
           && ((!a->julia && a->formula != NEWTON) || (a->cx == b->cx && a->cy == b->cy));
}

static int is_same(const plane_t *a, const plane_t *b)
{
    return is_kin(a, b) && a->ar == b->ar && a->ai == b->ai && same_big(&a->re, &b->re) && same_big(&a->im, &b->im);
}

// Where in a picture of `was` is each pixel of one of `v`? 0: nowhere near.
static int move_set(const plane_t *v, const plane_t *was)
{
    double q = was->ar * was->ar + was->ai * was->ai;
    big_t re = v->re, im = v->im, t;
    t = was->re; t.neg = !t.neg; big_add(&re, &re, &t);
    t = was->im; t.neg = !t.neg; big_add(&im, &im, &t);
    double cx = big_double(&re), cy = big_double(&im);
    double wx = 0.5 - W / 2.0, wy = v->sig * (0.5 - H / 2.0);
    double px = cx + v->ar * wx - v->ai * wy, py = cy + v->ar * wy + v->ai * wx;
#define BACK_X(x, y) (((x) * was->ar + (y) * was->ai) / q)
#define BACK_Y(x, y) (was->sig * ((y) * was->ar - (x) * was->ai) / q)
    move.x = BACK_X(px, py) + W / 2.0 - 0.5;
    move.y = BACK_Y(px, py) + H / 2.0 - 0.5;
    move.xx = BACK_X(v->dxr, v->dxi); move.xy = BACK_Y(v->dxr, v->dxi);
    move.yx = BACK_X(v->dyr, v->dyi); move.yy = BACK_Y(v->dyr, v->dyi);
    double s = hypot(move.xx, move.xy);
    return s > 0.02 && s < 50 && fabs(move.x) < 1e6 && fabs(move.y) < 1e6;
}

static void holes(const plane_t *v, double deadline)
{
    points_t j;
    points_init(&j, v, HOLES, 0, 0, idx, W, &never);
    j.deadline = deadline;
    together(points_sync, &j);
    rows(do_fill);
}

static void view_of(view_t *q, const uint32_t *from, const plane_t *v, const plane_t *was)
{
    q->from = NULL;
    if (!move_set(v, was))
        return;
    q->from = from;
    q->w = q->stride = W;
    q->h = H;
    q->x = move.x; q->y = move.y;
    q->xx = move.xx; q->xy = move.xy; q->yx = move.yx; q->yy = move.yy;
    view_ready(q);
}

// The picture as it is now, controls aside.
static void show_to(uint32_t *to)
{
    double t = now();
    if (from_keys) {
        double u = (t - key_t0) / (key_fade + 1e-6);
        view_of(&two.b, key[key_new], &view, &key_view[key_new]);
        two.a.from = NULL;
        if (key_both)
            view_of(&two.a, key[!key_new], &view, &key_view[!key_new]);
        two.part = u >= 1 ? 128 : (int)(128 * u * u * (3 - 2 * u));
        two.to = to;
        if (two.b.from)
            rows(do_two);
    } else {
        soften = smooth_shown || whole || clean ? 0 : grain < 1.5 ? 1 : grain < 3 ? 2 : 3;
        colour_to = to;
        rows(do_colour);
    }
    double u = (t - fade_t0) / FADE_S;
    if (u < 1) {
        int f = (int)(128 * u * u * (3 - 2 * u));
        colour_to = to;
        row = 0;
        together(do_fade, &f);
    }
}

static int fading(void) { return now() - gone_t0 < GONE_S || now() - fade_t0 < FADE_S || (from_keys && now() - key_t0 < key_fade); }

// Before something finer takes the picture's place.
static void fade_start(void)
{
    show_to(faded);
    fade_t0 = now();
}

// The film: what was shown on the way in, each picture a part of the one
// before, half as wide or less. Most are kept at half the size: on the way back
// they fly past. Which ones there are is main.py's business.
#define FILMED 192
typedef struct { uint32_t *p; plane_t v; double k; int half; } shot_t;
static shot_t film[FILMED];
static int film_n;
static uint32_t *film_from, *film_to;


static int covers(double x, double y, double xx, double xy, double yx, double yy, int w, int h)
{
    for (int i = 0; i < 4; i++) {
        double a = i & 1 ? W - 1 : 0, b = i & 2 ? H - 1 : 0, u = x + a * xx + b * yx, v = y + a * xy + b * yy;
        if (u < -3 || u > w + 2 || v < -3 || v > h + 2)
            return 0;
    }
    return 1;
}

static void film_cut(int stay, int out)
{
    while (film_n > stay)
        free(film[--film_n].p);
    if (out >= 0 && out < film_n) {
        free(film[out].p);
        memmove(film + out, film + out + 1, (--film_n - out) * sizeof *film);
    }
}

static void do_halve(void *arg, int who)
{
    (void)arg; (void)who;
    int w = W / 2;
    for (int y; (y = atomic_fetch_add(&row, 16)) < H / 2;)
        for (int k = y; k < y + 16 && k < H / 2; k++) {
            const uint32_t *a = film_from + 2 * k * W, *b = a + W;
            uint32_t *to = film_to + k * w;
            for (int x = 0; x < w; x++)
                to[x] = mean4(a[2 * x], a[2 * x + 1], b[2 * x], b[2 * x + 1]);
        }
}

// The picture as it is now goes in at `at`; not if some of it is not there yet.
static void film_add(int full, int at)
{
    if (film_n == FILMED || at > film_n)
        return;
    if (from_keys && (!move_set(&view, &key_view[key_new]) || !covers(move.x, move.y, move.xx, move.xy, move.yx, move.yy, W, H)))
        return;
    uint32_t *room = malloc((size_t)W * H * (full ? 4 : 1));
    if (!room)
        return;
    memmove(film + at + 1, film + at, (film_n - at) * sizeof *film);
    shot_t *f = &film[at];
    f->half = !full;
    f->p = room;
    if (next_on)
        fade_t0 = -10;
    if (full) {
        show_to(f->p);
    } else {
        show_to(faded);         // (a fade in progress ends here: nobody sees that)
        fade_t0 = -10;
        film_from = faded;
        film_to = f->p;
        rows(do_halve);
    }
    f->v = view;
    f->k = hypot(view.ar, view.ai);
    film_n++;
}

static void film_view(view_t *q, const shot_t *f, const plane_t *v)
{
    view_of(q, f->p, v, &f->v);
    if (!q->from || !f->half)
        return;
    q->w = q->stride = W / 2;
    q->h = H / 2;
    q->x = (q->x - 0.5) / 2; q->y = (q->y - 0.5) / 2;
    q->xx /= 2; q->xy /= 2; q->yx /= 2; q->yy /= 2;
    view_ready(q);
}

// two.b over two.a, its rim soft: a frame around it would be seen shrinking.
static uint8_t film_part[4 * MAX_W];    // of 128, by column
static double film_rim;                 // pixels until it is all there

static double film_soft(double from_rim)
{
    double u = within(from_rim / film_rim, 1);
    return u * u * (3 - 2 * u);
}

static void do_film(void *arg, int who)
{
    (void)arg; (void)who;
    sampler_t s, t;
    uint32_t a[MAX_W];
    double m = two.b.yy / two.b.h, y0 = two.b.y / two.b.h;
    for (int y; (y = atomic_fetch_add(&row, 24)) < H;) {
        sampler_ready(&s);
        sampler_ready(&t);
        for (int k = y; k < y + 24 && k < H; k++) {
            uint32_t *to = two.to + k * W;
            double v = y0 + k * m;
            int f = 2 * two.part * film_soft((v < 0.5 ? v : 1 - v) / m);        // of 256
            if (f <= 0) {
                sample(to, &two.a, &s, k);
                continue;
            }
            sample(a, &two.a, &s, k);
            sample(to, &two.b, &t, k);
            uint8x16_t all = vdupq_n_u8(128), g = vdupq_n_u8(f > 255 ? 255 : f);
            int x = 0;
            for (; x + 3 < W; x += 4) {
                uint8x16_t p = vld1q_u8((const uint8_t *)(a + x)), q = vld1q_u8((const uint8_t *)(to + x)), c = vld1q_u8(film_part + 4 * x);
                uint8x8_t kl = vrshrn_n_u16(vmull_u8(vget_low_u8(c), vget_low_u8(g)), 8), kh = vrshrn_n_u16(vmull_u8(vget_high_u8(c), vget_high_u8(g)), 8);
                uint16x8_t l = vmlal_u8(vmull_u8(vget_low_u8(p), vsub_u8(vget_low_u8(all), kl)), vget_low_u8(q), kl);
                uint16x8_t h = vmlal_u8(vmull_u8(vget_high_u8(p), vsub_u8(vget_high_u8(all), kh)), vget_high_u8(q), kh);
                vst1q_u8((uint8_t *)(to + x), vcombine_u8(vrshrn_n_u16(l, 7), vrshrn_n_u16(h, 7)));
            }
            for (; x < W; x++)
                mix(to + x, a + x, to + x, 1, film_part[4 * x] * f >> 8);
        }
    }
}

// The same where one of them is turned, or does not reach into the corners: then
// what is around it, two.a, has a soft rim as well, over the next picture out.
static view_t film_out;

// How much of row y of q there is in each pixel, of 128: none outside, and all
// `rim` pixels from its edges.
static void film_rims(uint8_t *to, const view_t *q, int y, double rim, int part, int x0, int x1)
{
    float s = 1 / (hypot(q->xx, q->xy) * rim), u = (q->x + y * q->yx + x0 * q->xx + 0.5) * s, v = (q->y + y * q->yy + x0 * q->xy + 0.5) * s;
    float du = q->xx * s, dv = q->xy * s, w = q->w * s, h = q->h * s;
    for (int x = x0; x < x1; x++, u += du, v += dv) {
        float a = u < w - u ? u : w - u, b = v < h - v ? v : h - v;
        a = a < b ? a : b;
        a = a < 0 ? 0 : a > 1 ? 1 : a;
        to[x] = (uint8_t)(part * a * a * (3 - 2 * a));
    }
}

static void film_over(uint32_t *to, const uint32_t *from, const uint8_t *part, int x0, int x1)
{
    for (int x = x0; x < x1; x++) {
        uint32_t p = to[x], q = from[x], f = part[x], g = 128 - f;
        to[x] = ((((p & 0xFF00FF) * g + (q & 0xFF00FF) * f) >> 7) & 0xFF00FF) | ((((p & 0xFF00) * g + (q & 0xFF00) * f) >> 7) & 0xFF00);
    }
}

// Which pixels of row y are at least `rim` of them inside q: from *x0 to *x1.
static void film_inside(const view_t *q, int y, double rim, int *x0, int *x1)
{
    double m = rim * hypot(q->xx, q->xy), lo = 0, hi = W;
    double at[2] = {q->x + y * q->yx + 0.5, q->y + y * q->yy + 0.5}, step[2] = {q->xx, q->xy}, size[2] = {q->w, q->h};
    for (int i = 0; i < 2; i++) {
        double a = m - at[i], b = size[i] - m - at[i];          // a <= x * step <= b
        if (fabs(step[i]) < 1e-9) {
            if (a > 0 || b < 0)
                hi = lo;
            continue;
        }
        a /= step[i]; b /= step[i];
        lo = fmax(lo, ceil(fmin(a, b)));
        hi = fmin(hi, floor(fmax(a, b)) + 1);
    }
    lo = fmin(lo, W);           // (a row may be beside it)
    *x0 = lo;
    *x1 = hi > lo ? hi : lo;
}

static void film_row(uint32_t *to, const view_t *q, sampler_t *s, int y, int x0, int x1)
{
    if (x0 >= x1)
        return;
    if (!q->plain) {
        sample_turned(to, q, y, x0, x1);
        return;
    }
    uint32_t r[MAX_W];
    sample(r, q, s, y);
    memcpy(to + x0, r + x0, (x1 - x0) * 4);
}

// q over what is in a row already from x0 to x1; all of it from *in0 to *in1.
static void film_layer(uint32_t *to, const view_t *q, sampler_t *s, int y, double rim, int part, int in0, int in1, int x0, int x1)
{
    uint32_t r[MAX_W];
    uint8_t f[MAX_W];
    int a, b;
    film_inside(q, y, 0, &a, &b);
    x0 = x0 > a ? x0 : a;
    x1 = x1 < b ? x1 : b;
    if (x0 >= x1)
        return;
    in0 = in0 < x0 ? x0 : in0 > x1 ? x1 : in0;
    in1 = in1 < in0 ? in0 : in1 > x1 ? x1 : in1;
    film_row(r, q, s, y, x0, x1);
    film_rims(f, q, y, rim, part, x0, in0);
    film_rims(f, q, y, rim, part, in1, x1);
    film_over(to, r, f, x0, in0);
    film_over(to, r, f, in1, x1);
    memcpy(to + in0, r + in0, (in1 - in0) * 4);
}

static void do_film_turned(void *arg, int who)
{
    (void)arg; (void)who;
    sampler_t s, t, o;
    const double rim = 0.12 * W;
    for (int y; (y = atomic_fetch_add(&row, 24)) < H;) {
        sampler_ready(&s);
        sampler_ready(&t);
        sampler_ready(&o);
        for (int k = y; k < y + 24 && k < H; k++) {
            uint32_t *to = two.to + k * W;
            int b0 = 0, b1 = 0, a0 = 0, a1 = 0, on = two.part > 0 && two.b.from;
            if (on && two.part == 128)
                film_inside(&two.b, k, film_rim, &b0, &b1);     // (nothing below is seen there)
            if (film_out.from)
                film_inside(&two.a, k, rim, &a0, &a1);
            for (int side = 0; side < 2; side++) {
                int x0 = side ? b1 : 0, x1 = side ? W : b0;
                if (x0 >= x1)
                    continue;
                if (film_out.from) {
                    int m0 = a0 < x0 ? x0 : a0 > x1 ? x1 : a0, m1 = a1 < m0 ? m0 : a1 > x1 ? x1 : a1;
                    film_row(to, &film_out, &o, k, x0, m0);
                    film_row(to, &film_out, &o, k, m1, x1);
                    film_layer(to, &two.a, &s, k, rim, 128, m0, m1, x0, x1);
                } else {
                    film_row(to, &two.a, &s, k, x0, x1);
                }
            }
            if (on)
                film_layer(to, &two.b, &t, k, film_rim, two.part, b0, b1, 0, W);
        }
    }
}

static int film_covers(const view_t *q) { return covers(q->x, q->y, q->xx, q->xy, q->yx, q->yy, q->w, q->h); }

// v, from the picture around it and, in the middle, the next one, which is finer
// and goes as it shrinks.
static void film_play(const plane_t *v)
{
    double k = hypot(v->ar, v->ai);
    int i = film_n - 1;
    while (i && film[i].k < k)
        i--;
    two.a.from = NULL;
    two.part = 128;
    two.to = picture;
    film_view(&two.b, &film[i], v);
    if (i + 1 < film_n && two.b.from) {
        two.a = two.b;
        film_view(&two.b, &film[i + 1], v);
        double t = log(k / film[i + 1].k) / log(film[i].k / film[i + 1].k);
        two.part = t >= 1 ? 0 : (int)(128 * (1 - t * t) + 0.5);
        if (two.b.from && two.a.plain && two.b.plain) {
            // (as it comes to fill the display, its rim gets thin)
            film_rim = 1 + 0.3 * W * (k / film[i + 1].k - 1);
            double m = two.b.xx / two.b.w;
            for (int x = 0; x < W; x++) {
                double u = two.b.x / two.b.w + x * m;
                memset(film_part + 4 * x, (int)(128 * film_soft((u < 0.5 ? u : 1 - u) / m)), 4);
            }
            rows(do_film);
            return;
        }
        film_out.from = NULL;
        for (int j = i - 1; j >= 0 && !film_covers(two.a.from ? &two.a : &two.b); j--) {
            film_view(&film_out, &film[j], v);
            if (!film_out.from || film_covers(&film_out))
                break;
        }
        if (two.a.from && two.b.from) {
            film_rim = 1 + 0.3 * W * within(k / film[i + 1].k - 1, 1);
            rows(do_film_turned);
            return;
        }
        if (!two.b.from) {
            two.b = two.a;
            two.a.from = NULL;
            two.part = 128;
        }
    }
    if (two.b.from)
        rows(do_two);
}

// `got` phases of raw are the next key.
static void key_add(int got)
{
    int c = cell_of(got), n = !key_new;
    thin_of.cell = c;
    rows(do_thin);
    two.b = (view_t){.from = thin, .w = (W + c - 1) / c, .h = (H + c - 1) / c, .stride = (W + c - 1) / c, .xx = 1.0 / c, .yy = 1.0 / c};
    view_ready(&two.b);
    two.b.lo = 0;
    two.b.hi = W;
    view_of(&two.a, key[key_new], &raw_view, &key_view[key_new]);
    two.part = 128 - KEPT;
    two.to = key[n];
    rows(do_two);
    key_view[n] = raw_view;
    key_grain[n] = c;
    key_new = n;
    key_both = 1;
    key_t0 = now();
}

// The picture is of v now, and made of the keys.
static void settle(const plane_t *v)
{
    view = *v;
    clean = whole = smooth = smooth_shown = 0;
    turn = 0;
    fade_t0 = -10;
    version++;
}

// Is all of v in the picture of `was`, or v at least as deep as that?
static int arrived(const plane_t *v, const plane_t *was)
{
    if (!move_set(v, was))
        return 1;
    if (hypot(move.xx, move.xy) <= 1)
        return 1;
    for (int i = 0; i < 4; i++) {
        double x = i & 1 ? W - 1 : 0, y = i & 2 ? H - 1 : 0;
        double u = move.x + x * move.xx + y * move.yx, w = move.y + x * move.xy + y * move.yy;
        if (u < -1 || u > W || w < -1 || w > H)
            return 0;
    }
    return 1;
}

// A picture that grows, shrinks or turns and takes more than a frame's time: it
// is made from the last key, while the workers are at the next. That is one of
// where the picture will be when they have it. Returns 0 if this will not do.
static int key_step(const plane_t *to)
{
    double t0 = now();
    plane_t v = *to;
    v.maxit = limit(&v);
    double grew = 0.5 * log((view.ar * view.ar + view.ai * view.ai) / (v.ar * v.ar + v.ai * v.ai));
    if (!keyed) {
        back_stop();
        if (!from_keys) {
            show_to(key[0]);
            key_new = key_both = 0;
            key_view[0] = view;
            key_grain[0] = clean ? 1 : grain;
            key_t0 = -10;
            from_keys = 1;
        }
        raw_n = 0;
        keyed = 1;
        rate = rate_x = rate_y = rate_r = 0;
        rate_t = t0 - 0.0167;
    }
    big_t t;
    t = view.re; t.neg = !t.neg; big_add(&t, &v.re, &t);
    double mx = big_double(&t);
    t = view.im; t.neg = !t.neg; big_add(&t, &v.im, &t);
    double my = big_double(&t), size = hypot(v.ar, v.ai), dt = t0 - rate_t;
    rate_t = t0;
    if (dt > 0.001) {           // in pixels, the middle's way
        double k = dt > 0.1 ? 1 : 0.2;
        rate += k * (grew / dt - rate);
        double c = v.ar * view.ar + v.ai * view.ai, d = v.ai * view.ar - v.ar * view.ai;
        rate_r += k * (fabs(atan2(d, c)) / dt - rate_r);
        rate_x += k * (mx / size / dt - rate_x);
        rate_y += k * (my / size / dt - rate_y);
    }
    pthread_mutex_lock(&lock);
    int on = back_on, got = raw_n;
    pthread_mutex_unlock(&lock);
    if (got && t0 - key_t0 > key_fade && (rate < 0.05 || arrived(&v, &raw_view))) {
        if (on)
            back_stop();
        on = 0;
        key_add(raw_n);
        raw_n = got = 0;
    }
    if (!on && !got && (!is_same(&key_view[key_new], &v) || key_grain[key_new] > 1)) {
        // How many points? More take longer, and are enlarged more by then.
        double all = (double)W * H * cost / WORKERS;
        double r = rate < 0 ? 0 : rate > 3 ? 3 : rate, least = 1e9, d = 0;
        int count = 1;
        for (int n = 64; n; n /= 4) {
            double s = all * n / 64 / part_ours, bad = cell_of(n) * exp(r * s) + s;
            if (bad < least)
                least = bad, d = s, count = n;
        }
        d = d < 0.08 ? 0.08 : d > 1.5 ? 1.5 : d;
        plane_t n = v;
        // where it will be by then: the middle slows down as the picture grows
        // (backing out: enough of what is around it until the one after that is there)
        double f = rate < -0.02 ? within(exp(-rate * (2.2 * d + 0.3)) - 1.3, 1) + 1.3 : exp(-r * d), way = r > 0.02 ? (1 - f) / r : d;
        double dx = rate_x * way, dy = rate_y * way, far = 0.4 * W, q = hypot(dx, dy) > far ? far / hypot(dx, dy) : 1;
        big_from_double(&t, dx * q * size); big_add(&n.re, &n.re, &t);
        big_from_double(&t, dy * q * size); big_add(&n.im, &n.im, &t);
        if (rate_r > 0.05 && f > 0.8)       // turning: with some of what is around it
            f = f > 1.5 ? f : f > 1 ? 1.5 : 1.3;
        n.ar *= f;
        n.ai *= f;
        n.quick = 1;
        plane_ready(&n);
        key_fade = 0.75 * d;
        grid_start(&n, count, 1, 1);
    }
    if (!move_set(&v, &key_view[key_new]))
        return 0;
    grain = key_grain[key_new] / hypot(move.xx, move.xy);
    settle(&v);
    return 1;
}

// A still picture, finer and finer.
static void refine(void)
{
    int new = !raw_n || !is_same(&raw_view, &view) || raw_view.maxit != view.maxit;
    if (new)
        raw_n = raw_shown = 0;
    grid_start(&view, raw_n ? raw_n * 3 : 4, 1, new);
}

// Bring idx to a new place, within about `budget` seconds.
static void go(const plane_t *to, double budget, int moving)
{
    double t0 = now();
    int kin = valid && !from_keys && is_kin(to, &view);
    keyed = from_keys = raw_n = 0;
    fade_t0 = -10;
    // (one made unseen is next to what is shown: what was learned there holds)
    if ((!valid && !next_on) || to->formula != view.formula || to->julia != view.julia) {
        extra = 0;
        cost = 4e-8;
        turn = 0;
    }
    plane_t v = *to, was = view;
    v.maxit = limit(&v);
    view = v;
    valid = 1;
    smooth = smooth_shown = whole = 0;
    version++;
    if (kernel_fits(&v) == 2)
        deep_ready(deep, &v);
    points_t j;
    double q = was.ar * was.ar + was.ai * was.ai, far = (v.ar * v.ar + v.ai * v.ai) / (q + 1e-300);
    if (!moving && !next_on && (!kin || far > 4 || far < 0.25)) {     // somewhere new: what does a point take here?
        points_init(&j, &v, TURNS, 0, 1, old, W, &never);
        together(points_sync, &j);
        if (j.points && j.busy > 0)
            cost = j.busy / j.points;
    }
    int half = two_halves(&v);
    double all = (double)W * H * cost / WORKERS / (half ? 2 : 1);
    // (one that stays may take a little longer, if then it is there at once)
    int soon = moving || next_on;       // (or the film would stop for it)
    if (all < (soon ? budget : 6 * budget)) {
        points_init(&j, &v, ROWS, 0, 0, idx, W, &never);
        if (half)
            j.total = H / 2;
        j.deadline = t0 + (soon ? 4 : 10) * budget;
        together(points_sync, &j);
        learn(&j);
        whole = j.done == j.total;
        if (whole) {
            clean = grain = 1;
            left_unknown = j.unknown << half;
            left_late = j.late << half;
            if (half)
                rows(do_mirror);
            return;
        }
        turn = kin = 0;     // (some of idx is the new picture already)
        all = (double)W * H * cost / WORKERS / (half ? 2 : 1);
    }
    if (next_on) {          // nobody sees it: all of it from the start, by the threads
        for (int i = 0; i < W * H; i++)
            idx[i] = IDX_HOLE;
        grain = 64;
        clean = 0;
        turn = 0;
        return;
    }
    if (kin && move_set(&v, &was)) {
        int only_moved = v.ar == was.ar && v.ai == was.ai;
        swap(&old, &idx);
        move_from = old;
        rows(do_move);
        if (only_moved) {
            points_init(&j, &v, HOLES, 0, 0, idx, W, &never);
            j.deadline = t0 + 2 * budget;
            together(points_sync, &j);
            points_init(&j, &v, TURNS, turn, PHASES, idx, W, &never);
            j.deadline = t0 + budget;
            together(points_sync, &j);
            learn(&j);
            turn = (turn + (int)j.next / ((H + 7) / 8)) % PHASES;
            rows(do_fill);
        } else {
            holes(&v, t0 + 2 * budget);
            grain /= hypot(move.xx, move.xy);
            clean = 0;
        }
        return;
    }
    // nothing to start from: an even grid, as fine as time allows
    int n = all < 4 * budget ? 16 : all < 16 * budget ? 4 : 1;
    points_init(&j, &v, GRID, 0, n, raw, W, &never);
    j.half = half;
    together(points_sync, &j);
    learn(&j);
    blend(raw, idx, cell_of(n));
    if (half) {
        rows(do_mirror);
    } else {
        raw_view = v;
        raw_n = raw_shown = n;
        left_unknown = j.unknown;
        left_late = j.late;
    }
    grain = cell_of(n);
    clean = 0;
    turn = 0;
}

static int label_fresh, film_fresh;

// On with the picture of v, for some milliseconds, and by the threads until the next time.
static void advance(plane_t v, const ask_t *a, say_t *s, double t0)
{
    int same = valid && is_same(&v, &view), grows = !same && valid && (v.ar != view.ar || v.ai != view.ai);
    double budget = a->budget / 1000;
    if (a->moving && valid && is_kin(&v, &view) && (keyed || grows || (from_keys && !same)) && key_step(&v)) {
        same = 1;
    } else if (!same && valid && !a->moving && from_keys && is_kin(&v, &view) && move_set(&v, &key_view[key_new])) {
        back_stop();            // the last little step
        keyed = raw_n = 0;
        v.maxit = limit(&v);
        settle(&v);
    } else if (!same) {
        back_stop();
        go(&v, budget, a->moving);
    } else if (keyed) {
        back_stop();
        keyed = raw_n = 0;
    }
    pthread_mutex_lock(&lock);
    int on = back_on, ok = whole, even = back_even, n = raw_n;
    pthread_mutex_unlock(&lock);
    if (!keyed && n > raw_shown && is_same(&raw_view, &view)) {     // a finer grid is full
        raw_shown = n;
        if (n == PHASES || cell_of(n) < grain * (from_keys ? 0.7 : 1.5)) {
            fade_start();
            from_keys = 0;
        }
        if (n == PHASES) {
            swap(&raw, &idx);
            raw_n = 0;
            clean = ok = whole = 1;
            grain = 1;
            version++;
        } else if (!from_keys) {
            blend(raw, idx, cell_of(n));
            grain = cell_of(n);
            version++;
        }
    }
    if (keyed) {
        ;
    } else if (!a->moving && !smooth && (!on || (!ok && !even))) {
        back_stop();
        if (whole) {        // on to the finish
            pthread_mutex_lock(&lock);
            points_init(&back, &view, TURNS, 0, 0, idx, W, &stop);
            back.kind = UNKNOWNS;       // (a job with nothing left to do)
            back.unknown = left_unknown;
            back.late = left_late;
            back_on = back_next();
            pthread_cond_broadcast(&wake);
            pthread_mutex_unlock(&lock);
        } else if (clean) {
            left_unknown = left_late = 0;
            back_start(0, PHASES, 1);
        } else {
            refine();
        }
    } else if (a->moving && !on && !ok) {
        if (clean)
            back_start(turn, PHASES, 0);
        else
            refine();
    }
    if (smooth && !smooth_shown) {
        fade_start();
        smooth_shown = 1;
        version++;
    }
    static int was_fading;
    static double fade_last;
    if ((was_fading || fading()) && (a->moving || t0 - fade_last > 0.03)) {
        version++;
        was_fading = fading();
        fade_last = t0;
    }
    if (palette_moving() || pal_t0 > 0)
        palette_step();
    if (!palette_moving())
        pal_t0 = -10;
    pthread_mutex_lock(&lock);
    static int last_next;
    static double last_t;
    int at = back_on && back.kind != EDGES && back.kind != GRID ? (int)back.next : 0;
    if (at != last_next && (a->moving || t0 - last_t > 0.09)) {   // every look at it costs time, too
        version++;
        last_next = at;
        last_t = t0;
    }
    float part = back.total ? (float)back.next / back.total : 0;
    if (back.kind == GRID)
        part = (back.first + (float)back.next / ((H + 7) / 8)) / PHASES;
    s->done = whole ? 1 : back_on ? (part > 1 ? 1 : part) : 0;
    s->how = kernel_fits(&view);
    s->maxit = view.maxit;
    s->changed = back_on;
    pthread_mutex_unlock(&lock);
}

static void frame(const ask_t *a, say_t *s)
{
    static uint32_t last_shift;
    static int last_label;
    static plane_t last_film;
    double t0 = now();
    plane_t v;
    plane_from(&v, a, W, H);
    if (a->size == 2 && film_n) {
        if (film_fresh || label_fresh || a->label != last_label || !is_same(&v, &last_film)) {
            film_play(&v);
            last_film = v;
            last_label = a->label;
            film_fresh = label_fresh = 0;
            label_draw(a->label_y, a->label);
            s->changed = 1;
        }
        int drawn = s->changed;
        shift = a->shift;
        if (next_on) {
            zoom = next_zoom;
            ask_t still = *a;
            still.moving = 0;
            advance(next, &still, s, now());
            s->changed = drawn | (s->changed || fading()) << 1;
        } else {
            back_stop();
            valid = 0;          // idx is of somewhere else
        }
        s->ms = (now() - t0) * 1000;
        s->fresh = cost * 1e9;
        return;
    }
    next_on = 0;
    film_fresh = 1;
    zoom = a->zoom;
    if (a->dissolve) {
        memcpy(gone, picture, (size_t)W * H * 4);
        gone_t0 = t0;
        version++;
    }
    advance(v, a, s, t0);
    int busy = s->changed;
    shift = a->shift;
    s->changed = version != shown || shift != last_shift || a->label != last_label || label_fresh;
    if (s->changed) {
        shown = version;
        last_shift = shift;
        show_to(picture);
        double u = (now() - gone_t0) / GONE_S;
        if (u < 1) {
            uint32_t *f = faded;        // (do_fade mixes from there)
            int k = (int)(128 * u * u * (3 - 2 * u));
            faded = gone;
            colour_to = picture;
            row = 0;
            together(do_fade, &k);
            faded = f;
        }
        last_label = a->label;
        label_fresh = 0;
        label_draw(a->label_y, a->label);
    }
    s->changed |= (busy || palette_moving() || fading()) << 1;     // 2: there is more to come
    s->changed |= from_keys << 2;           // 4: from pictures in the colours they had
    s->ms = (now() - t0) * 1000;
    s->mits = all_busy > 0 ? all_its / all_busy / 1e6 * WORKERS : 0;
    s->fresh = cost * 1e9;
}

static void *share(const char *dir, const char *name, size_t size)
{
    char path[256];
    snprintf(path, sizeof path, "%s/%s", dir, name);
    int fd = open(path, O_RDWR | O_CREAT | O_TRUNC, 0600);
    if (fd < 0 || ftruncate(fd, size) < 0) {
        perror(path);
        exit(1);
    }
    void *p = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) {
        perror(path);
        exit(1);
    }
    close(fd);
    return p;
}

int main(int argc, char **argv)
{
    if (argc != 5 || strcmp(argv[1], "--serve")) {
        fprintf(stderr, "usage: fractal --serve DIR W H\n");
        return 2;
    }
    const char *dir = argv[2];
    W = atoi(argv[3]);
    H = atoi(argv[4]);
    if (W < 16 || H < 16 || W > 1024 || H > 4096)
        return 2;
    char path[256];
    snprintf(path, sizeof path, "%s/ask", dir);
    int in = open(path, O_RDONLY);
    snprintf(path, sizeof path, "%s/say", dir);
    int out = open(path, O_WRONLY);
    if (in < 0 || out < 0) {
        perror(dir);
        return 1;
    }
    picture = share(dir, "picture", (size_t)W * H * 4);
    label = share(dir, "label", (size_t)W * LABEL_H * 4);
    words = calloc(W, LABEL_H); shade = calloc(W, LABEL_H);
    size_t n = (size_t)W * H * 2;
    idx = malloc(n); old = malloc(n); raw = malloc(n);
    key[0] = malloc(2 * n); key[1] = malloc(2 * n); thin = malloc(2 * n); faded = malloc(2 * n); gone = malloc(2 * n);
    for (int i = 0; i < 3; i++)
        layer[i] = malloc(n);
    for (size_t i = 0; i < n / 2; i++)
        idx[i] = IDX_HOLE;
    phases_make();
    deep = deep_new();
    for (int i = 0; i < WORKERS; i++) {
        back_hand[i].back = 1;
        pthread_t t;
        pthread_attr_t at;
        pthread_attr_init(&at);
        pthread_attr_setstacksize(&at, 1 << 20);
        pthread_create(&t, &at, worker, (void *)(intptr_t)i);
    }
    ask_t a;
    for (;;) {
        ssize_t got = read(in, &a, sizeof a);
        if (got < 0 && errno == EINTR)
            continue;
        if (got != sizeof a || a.magic != MAGIC || a.cmd == END)
            break;                  // main.py is gone, or says so
        say_t s = {.magic = MAGIC};
        if (a.cmd == FRAME)
            frame(&a, &s);
        else if (a.cmd == LABEL) {
            label_new();
            label_fresh = 1;
        } else if (a.cmd == PALETTE) {
            uint32_t stops[16];
            int c = a.size > 16 ? 16 : a.size < 1 ? 1 : a.size;
            for (int i = 0; i < c; i++)
                stops[i] = (uint32_t)a.re[i];
            palette_set(stops, c, a.moving == 0);
        } else if (a.cmd == FILM) {
            film_cut(a.size, (int)a.shift - 1);
            if (a.dissolve && valid)
                film_add(a.dissolve == 2, a.label);
            film_fresh = 1;
            s.maxit = film_n;
        } else if (a.cmd == NEXT) {
            plane_from(&next, &a, W, H);
            next_zoom = a.zoom;
            next_on = 1;
        } else if (a.cmd == PAUSE)
            back_stop();
        if (write(out, &s, sizeof s) != sizeof s)
            break;
    }
    return 0;
}
