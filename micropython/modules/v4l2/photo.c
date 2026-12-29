// photo: see photo.h.
#include <math.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>

#include "photo.h"

#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("O3")
#endif

const photo_look_t photo_plain = { 1, 0, 0, 1, 0, 1, 0, 0 };

#define TILE 64           // pixels; the lining up is done per tile
#define FULL_WEIGHT 15    // of a pixel that matches; 16 frames of it fit 8 bits
#define BASE_STEP 8       // the local brightness is worked out at 1/8 size
#define NOISE_BINS 8

static int imin(int a, int b) { return a < b ? a : b; }
static int imax(int a, int b) { return a > b ? a : b; }
static int iclamp(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }
static float fclamp(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }

// --- two threads ---------------------------------------------------------

typedef void (*rows_fn)(void *ctx, int y0, int y1);

typedef struct {
    rows_fn fn;
    void *ctx;
    int y0, y1;
} rows_job_t;

static void *rows_thread(void *arg) {
    rows_job_t *j = arg;
    j->fn(j->ctx, j->y0, j->y1);
    return NULL;
}

// fn over the rows 0..n, in two halves at once; the halves meet at a
// multiple of `step`.
static void rows_run(rows_fn fn, void *ctx, int n, int step, int threads) {
    int half = n / 2 / step * step;
    if (threads > 1 && half > 0) {
        rows_job_t job = { fn, ctx, 0, half };
        pthread_t t;
        if (pthread_create(&t, NULL, rows_thread, &job) == 0) {
            fn(ctx, half, n);
            pthread_join(t, NULL);
            return;
        }
    }
    fn(ctx, 0, n);
}

// --- lining up -----------------------------------------------------------

// A frame's luma at 1/4 and 1/16 size.
typedef struct {
    uint8_t *q, *s;
    int qw, qh, sw, sh;
} small_t;

static void shrink4(const uint8_t *src, int stride, uint8_t *dst, int dw, int dh) {
    uint16_t *sum = malloc(sizeof(uint16_t) * (size_t)dw * 4);
    if (sum == NULL) {
        memset(dst, 0, (size_t)dw * dh);
        return;
    }
    for (int y = 0; y < dh; y++) {
        const uint8_t *a = src + (size_t)(4 * y) * stride, *b = a + stride, *c = b + stride, *d = c + stride;
        for (int x = 0; x < 4 * dw; x++) {
            sum[x] = (uint16_t)(a[x] + b[x] + c[x] + d[x]);
        }
        uint8_t *o = dst + (size_t)y * dw;
        for (int x = 0; x < dw; x++) {
            o[x] = (uint8_t)((sum[4 * x] + sum[4 * x + 1] + sum[4 * x + 2] + sum[4 * x + 3] + 8) >> 4);
        }
    }
    free(sum);
}

static int small_make(small_t *s, const nv12_frame_t *f) {
    s->qw = f->width / 4;
    s->qh = f->height / 4;
    s->sw = s->qw / 4;
    s->sh = s->qh / 4;
    s->q = malloc((size_t)s->qw * s->qh + (size_t)s->sw * s->sh + 1);
    if (s->q == NULL) {
        return -1;
    }
    s->s = s->q + (size_t)s->qw * s->qh;
    shrink4(f->data, f->stride, s->q, s->qw, s->qh);
    shrink4(s->q, s->qw, s->s, s->sw, s->sh);
    return 0;
}

// The sum of absolute differences of a w x h block, every ystep-th row.
static uint32_t sad(const uint8_t *a, int as, const uint8_t *b, int bs, int w, int h, int ystep) {
    uint32_t total = 0;
    for (int y = 0; y < h; y += ystep) {
        const uint8_t *p = a + (size_t)y * as, *q = b + (size_t)y * bs;
        uint32_t s = 0;
        for (int x = 0; x < w; x++) {
            int d = p[x] - q[x];
            s += (uint32_t)(d < 0 ? -d : d);
        }
        total += s;
    }
    return total;
}

// The same, of blocks whose brightness may differ by `light` as a whole.
static uint32_t sad_lit(const uint8_t *a, int as, const uint8_t *b, int bs, int w, int h, int light) {
    uint32_t total = 0;
    for (int y = 0; y < h; y++) {
        const uint8_t *p = a + (size_t)y * as, *q = b + (size_t)y * bs;
        for (int x = 0; x < w; x++) {
            total += (uint32_t)abs(p[x] - q[x] - light);
        }
    }
    return total;
}

// How much brighter a is than b, on average.
static int lighter(const uint8_t *a, const uint8_t *b, int n) {
    int sum = 0;
    for (int i = 0; i < n; i++) {
        sum += a[i] - b[i];
    }
    return (int)lrintf((float)sum / (float)n);
}

// How the whole frame moved, in pixels of the 1/16 size. A change of the light
// must not pass for a movement, which it does where a scene is all slopes: it
// is taken out first, and a movement has to explain a good part of what differs.
static void find_global(const small_t *r, const small_t *f, int *gx, int *gy) {
    int reach = imin(8, imin(r->sw, r->sh) / 4);
    int w = r->sw - 2 * reach, h = r->sh - 2 * reach;
    uint32_t best = UINT32_MAX, still = UINT32_MAX;
    *gx = *gy = 0;
    if (w < 4 || h < 4) {
        return;
    }
    int light = lighter(r->s, f->s, r->sw * r->sh);
    for (int dy = -reach; dy <= reach; dy++) {
        for (int dx = -reach; dx <= reach; dx++) {
            uint32_t s = sad_lit(r->s + (size_t)reach * r->sw + reach, r->sw,
                f->s + (size_t)(reach + dy) * f->sw + reach + dx, f->sw, w, h, light);
            if (dx == 0 && dy == 0) {
                still = s;
            }
            s += (uint32_t)((abs(dx) + abs(dy)) * w * h / 64); // a flat scene stays put
            if (s < best) {
                best = s;
                *gx = dx;
                *gy = dy;
            }
        }
    }
    if (best > still - still / 5 || still - best < (uint32_t)(w * h) / 2) { // (or half a shade: rounding)
        *gx = *gy = 0;
    }
}

typedef struct {
    int16_t dx, dy;
} move_t;

typedef struct {
    const nv12_frame_t *ref, *f;
    const small_t *rs, *fs;
    int gx, gy;             // of the whole frame, in pixels of the 1/4 size
    int tw, th;             // tiles
    move_t *moves;
} align_t;

static void align_rows(void *ctx, int t0, int t1) {
    align_t *a = ctx;
    const small_t *r = a->rs, *f = a->fs;
    int w = a->ref->width, h = a->ref->height;
    for (int ty = t0; ty < t1; ty++) {
        for (int tx = 0; tx < a->tw; tx++) {
            // at 1/4 size: a block twice the tile's size, around the tile
            int bw = imin(TILE / 2, r->qw), bh = imin(TILE / 2, r->qh);
            int bx = iclamp(tx * TILE / 4 - TILE / 8, 0, r->qw - bw);
            int by = iclamp(ty * TILE / 4 - TILE / 8, 0, r->qh - bh);
            uint32_t best = UINT32_MAX;
            int mx = a->gx, my = a->gy;
            for (int dy = a->gy - 4; dy <= a->gy + 4; dy++) {
                for (int dx = a->gx - 4; dx <= a->gx + 4; dx++) {
                    if (bx + dx < 0 || by + dy < 0 || bx + dx + bw > f->qw || by + dy + bh > f->qh) {
                        continue;
                    }
                    uint32_t s = sad(r->q + (size_t)by * r->qw + bx, r->qw,
                        f->q + (size_t)(by + dy) * f->qw + bx + dx, f->qw, bw, bh, 1);
                    s += (uint32_t)((abs(dx - a->gx) + abs(dy - a->gy)) * bw * bh / 16);
                    if (s < best) {
                        best = s;
                        mx = dx;
                        my = dy;
                    }
                }
            }
            // at full size: to the pixel
            bw = imin(TILE, w);
            bh = imin(TILE, h);
            bx = iclamp(tx * TILE, 0, w - bw);
            by = iclamp(ty * TILE, 0, h - bh);
            int cx = 4 * mx, cy = 4 * my, px = cx, py = cy;
            best = UINT32_MAX;
            for (int dy = cy - 3; dy <= cy + 3; dy++) {
                for (int dx = cx - 3; dx <= cx + 3; dx++) {
                    if (bx + dx < 0 || by + dy < 0 || bx + dx + bw > w || by + dy + bh > h) {
                        continue;
                    }
                    uint32_t s = sad(a->ref->data + (size_t)by * a->ref->stride + bx, a->ref->stride,
                        a->f->data + (size_t)(by + dy) * a->f->stride + bx + dx, a->f->stride, bw, bh, 2);
                    s += (uint32_t)((abs(dx - cx) + abs(dy - cy)) * bw * bh / 128);
                    if (s < best) {
                        best = s;
                        px = dx;
                        py = dy;
                    }
                }
            }
            move_t *m = &a->moves[ty * a->tw + tx];
            m->dx = (int16_t)px;
            m->dy = (int16_t)py;
        }
    }
}

// --- merging -------------------------------------------------------------

typedef struct {
    const nv12_frame_t *ref, *f;
    const move_t *moves;
    int tw, th;
    uint8_t limit[256];     // for a shade: how far apart two frames may be
    uint16_t *acc;          // the weighted sum of the luma
    uint8_t *wsum;          // and the weights
    uint16_t *cacc;         // of the chroma, Cb and Cr by turns
    uint8_t *cwsum;         // one for each pair
    int measure;            // only fill the histograms, from every 8th tile row
    uint32_t (*hist)[64];   // by shade: how often the blurred difference was n
    pthread_mutex_t lock;
    uint64_t weight;
} merge_t;

// Row y of the frame, each tile's piece taken from where the tile went.
static void moved_row(const merge_t *m, int y, uint8_t *out) {
    int w = m->ref->width, h = m->ref->height;
    y = iclamp(y, 0, h - 1);
    const move_t *mv = &m->moves[(y / TILE) * m->tw];
    for (int tx = 0; tx < m->tw; tx++) {
        int x0 = tx * TILE, n = imin(TILE, w - x0);
        const uint8_t *row = m->f->data + (size_t)iclamp(y + mv[tx].dy, 0, h - 1) * m->f->stride;
        int sx = x0 + mv[tx].dx;
        if (sx >= 0 && sx + n <= w) {
            memcpy(out + x0, row + sx, (size_t)n);
        } else {
            for (int i = 0; i < n; i++) {
                out[x0 + i] = row[iclamp(sx + i, 0, w - 1)];
            }
        }
    }
}

// The part of a tile's piece of row y that the frame has: from *x0 to before
// *x1. The rest lies beyond the frame's edge.
static void moved_span(const merge_t *m, int y, int tx, int *x0, int *x1) {
    int w = m->ref->width, h = m->ref->height;
    move_t mv = m->moves[(y / TILE) * m->tw + tx];
    int a = tx * TILE, b = imin(a + TILE, w), sy = y + mv.dy;
    *x0 = sy < 0 || sy >= h ? b : iclamp(-mv.dx, a, b);
    *x1 = sy < 0 || sy >= h ? b : iclamp(w - mv.dx, *x0, b);
}

static void moved_chroma(const merge_t *m, int cy, uint8_t *out) {
    int cw = m->ref->width / 2, ch = m->ref->height / 2;
    const uint8_t *plane = m->f->data + (size_t)m->f->stride * m->f->height;
    const move_t *mv = &m->moves[imin(cy * 2 / TILE, m->th - 1) * m->tw];
    for (int tx = 0; tx < m->tw; tx++) {
        int x0 = tx * TILE / 2, n = imin(TILE / 2, cw - x0);
        // to the nearest chroma sample
        int dy = (mv[tx].dy + (mv[tx].dy > 0)) >> 1, dx = (mv[tx].dx + (mv[tx].dx > 0)) >> 1;
        const uint8_t *row = plane + (size_t)iclamp(cy + dy, 0, ch - 1) * m->f->stride;
        int sx = x0 + dx;
        if (n <= 0) {
            break;
        }
        if (sx >= 0 && sx + n <= cw) {
            memcpy(out + 2 * x0, row + 2 * sx, 2 * (size_t)n);
        } else {
            for (int i = 0; i < n; i++) {
                int k = iclamp(sx + i, 0, cw - 1);
                out[2 * (x0 + i)] = row[2 * k];
                out[2 * (x0 + i) + 1] = row[2 * k + 1];
            }
        }
    }
}

// Rows y0..y1 (both even, or the end) of a frame into the sums. How well a
// pixel matches is read from the difference to the reference over 3x3
// pixels: noise mostly cancels out there, movement does not.
static void merge_rows(void *ctx, int y0, int y1) {
    merge_t *m = ctx;
    int w = m->ref->width, h = m->ref->height, cw = w / 2;
    size_t W = (size_t)w;
    // the moved rows y-1, y, y+1; their differences; the 3x3 sums
    uint8_t *buf = malloc(W * 3 + W * 2 + W * 2 + 64);
    int16_t *diff = malloc(sizeof(int16_t) * (W * 3 + W + 4));
    if (buf == NULL || diff == NULL) {
        free(buf);
        free(diff);
        return;
    }
    uint8_t *row[3] = { buf, buf + W, buf + 2 * W };
    uint8_t *weight[2] = { buf + 3 * W, buf + 4 * W }, *crow = buf + 5 * W;
    int16_t *dif[3] = { diff, diff + W, diff + 2 * W }, *sum = diff + 3 * W + 1;
    uint32_t hist[NOISE_BINS][64];
    memset(hist, 0, sizeof(hist));
    uint64_t total = 0;
    int have = -100;
    for (int y = y0; y < y1; y++) {
        if (m->measure && (y / TILE) % 8 != 3) {
            continue;
        }
        for (int k = -1; k <= 1; k++) {
            if (have == y - 1 && k < 1) {
                continue;
            }
            int slot = (y + k + 3) % 3, ry = iclamp(y + k, 0, h - 1);
            moved_row(m, y + k, row[slot]);
            const uint8_t *a = row[slot], *b = m->ref->data + (size_t)ry * m->ref->stride;
            int16_t *d = dif[slot];
            for (int x = 0; x < w; x++) {
                d[x] = (int16_t)(a[x] - b[x]);
            }
        }
        have = y;
        const int16_t *d0 = dif[(y + 2) % 3], *d1 = dif[(y + 3) % 3], *d2 = dif[(y + 4) % 3];
        for (int x = 0; x < w; x++) {
            sum[x] = (int16_t)(d0[x] + d1[x] + d2[x]);
        }
        sum[-1] = sum[0];
        sum[w] = sum[w - 1];
        const uint8_t *ref = m->ref->data + (size_t)y * m->ref->stride;
        const uint8_t *mov = row[(y + 3) % 3];
        if (m->measure) {
            for (int tx = 0, x, x1; tx < m->tw; tx++) {
                for (moved_span(m, y, tx, &x, &x1); x < x1; x += 3) {
                    int s = sum[x - 1] + sum[x] + sum[x + 1];
                    hist[ref[x] * NOISE_BINS / 256][imin(abs(s), 63)]++;
                }
            }
            continue;
        }
        uint8_t *wt = weight[y & 1];
        // full weight up to half the limit, none beyond it
        for (int x = 0; x < w; x++) {
            int s = sum[x - 1] + sum[x] + sum[x + 1];
            int lim = m->limit[ref[x]];
            s = s < 0 ? -s : s;
            int v = (lim - s) * 2 * FULL_WEIGHT;
            v = v < 0 ? 0 : v;
            v = v > FULL_WEIGHT * 255 ? FULL_WEIGHT * 255 : v;
            wt[x] = (uint8_t)imin(FULL_WEIGHT, v / lim);
        }
        for (int tx = 0, x0, x1; tx < m->tw; tx++) {
            moved_span(m, y, tx, &x0, &x1);
            int from = tx * TILE, to = imin(from + TILE, w);
            memset(wt + from, 0, (size_t)(x0 - from));
            memset(wt + x1, 0, (size_t)(to - x1));
        }
        uint16_t *acc = m->acc + (size_t)y * W;
        uint8_t *ws = m->wsum + (size_t)y * W;
        uint32_t t = 0;
        for (int x = 0; x < w; x++) {
            acc[x] = (uint16_t)(acc[x] + wt[x] * mov[x]);
            ws[x] = (uint8_t)(ws[x] + wt[x]);
            t += wt[x];
        }
        total += t;
        if (y & 1) {
            // the chroma of this row and the one before: as good as the
            // worst of its four pixels, and near the reference's own
            int cy = y / 2;
            moved_chroma(m, cy, crow);
            const uint8_t *cref = m->ref->data + (size_t)m->ref->stride * h + (size_t)cy * m->ref->stride;
            uint16_t *cacc = m->cacc + (size_t)cy * cw * 2;
            uint8_t *cws = m->cwsum + (size_t)cy * cw;
            const uint8_t *wa = weight[0], *wb = weight[1];
            for (int x = 0; x < cw; x++) {
                int a = imin(wa[2 * x], wa[2 * x + 1]), b = imin(wb[2 * x], wb[2 * x + 1]);
                int du = abs(crow[2 * x] - cref[2 * x]), dv = abs(crow[2 * x + 1] - cref[2 * x + 1]);
                int c = imin(a, b);
                c = du + dv > 40 ? 0 : c;
                cacc[2 * x] = (uint16_t)(cacc[2 * x] + c * crow[2 * x]);
                cacc[2 * x + 1] = (uint16_t)(cacc[2 * x + 1] + c * crow[2 * x + 1]);
                cws[x] = (uint8_t)(cws[x] + c);
            }
        }
    }
    pthread_mutex_lock(&m->lock);
    m->weight += total;
    for (int b = 0; m->measure && b < NOISE_BINS; b++) {
        for (int i = 0; i < 64; i++) {
            m->hist[b][i] += hist[b][i];
        }
    }
    pthread_mutex_unlock(&m->lock);
    free(buf);
    free(diff);
}

// From the measured differences: the noise of one frame, and how far two
// frames of the same thing may differ, for each shade.
static float set_limits(merge_t *m) {
    float sigma[NOISE_BINS], all = 0;
    int known = 0;
    for (int b = 0; b < NOISE_BINS; b++) {
        uint32_t n = 0, c = 0;
        for (int i = 0; i < 64; i++) {
            n += m->hist[b][i];
        }
        sigma[b] = -1;
        if (n < 500) {
            continue;
        }
        // the lower part of the differences is noise, whatever else moved
        int i = 0;
        while (i < 63 && (c += m->hist[b][i]) < n * 2 / 5) {
            i++;
        }
        // 40 % of a normal distribution lie within 0.524 sigma
        sigma[b] = fclamp(((float)i + 0.5f) / 0.524f, 5, 40);
        all += sigma[b];
        known++;
    }
    for (int b = 0; b < NOISE_BINS; b++) {
        for (int k = 1; sigma[b] < 0 && k < NOISE_BINS; k++) {
            if (b >= k && sigma[b - k] > 0) {
                sigma[b] = sigma[b - k];
            } else if (b + k < NOISE_BINS && sigma[b + k] > 0) {
                sigma[b] = sigma[b + k];
            }
        }
        if (sigma[b] < 0) {
            sigma[b] = 12;
        }
    }
    for (int v = 0; v < 256; v++) {
        float p = ((float)v + 0.5f) * NOISE_BINS / 256 - 0.5f;
        int b = iclamp((int)floorf(p), 0, NOISE_BINS - 2);
        float t = fclamp(p - (float)b, 0, 1);
        m->limit[v] = (uint8_t)fclamp(5 * (sigma[b] * (1 - t) + sigma[b + 1] * t) + 6, 10, 250);
    }
    // a sum of nine differences of two frames: 3 * sqrt(2) times one's noise
    return known ? all / (float)known / 4.2426f : 1.0f;
}

// --- the look ------------------------------------------------------------

// Shade x (0..1) made brighter by `gain` at the dark end, white staying
// white, the shadows lifted on top.
static float tone(float x, float gain, float shadows) {
    x = fclamp(x, 0, 1);
    x = x * gain / (1 + (gain - 1) * x);
    float d = 1 - x;
    return x + shadows * x * d * d * d;
}

static float curve(float x, float contrast, float fade) {
    x = fclamp(x, 0, 1);
    x += contrast * 2 * x * (1 - x) * (x - 0.5f) * 1.6f;
    return fade * 0.13f + x * (1 - fade * 0.17f);
}

void photo_tables(const photo_look_t *k, uint8_t luma[256], uint8_t cb[256], uint8_t cr[256]) {
    float gain = k->gain > 0 ? k->gain : 1;
    for (int i = 0; i < 256; i++) {
        float x = (float)i / 255;
        luma[i] = (uint8_t)lrintf(255 * fclamp(curve(tone(x, gain, k->shadows), k->contrast, k->fade), 0, 1));
        float c = (float)(i - 128) * k->saturation;
        cb[i] = (uint8_t)lrintf(fclamp(128 + c - 14 * k->warmth, 0, 255));
        cr[i] = (uint8_t)lrintf(fclamp(128 + c + 10 * k->warmth, 0, 255));
    }
}

typedef struct {
    int w, h, bw, bh;
    const uint16_t *y;      // 12 bits
    const uint8_t *wsum;
    const uint16_t *uv;     // 12 bits
    const uint8_t *cwsum;
    float *a, *b;           // the local brightness: a * shade + b, at 1/8 size
    uint8_t *out;
    const photo_look_t *look;
    float gain;
    float core;             // smaller steps than this are noise, 12 bits
    uint16_t *gains;        // each pixel's brightening, 1024 = 1, at half size
    int16_t to[4097];       // tone and curve of a local brightness, 12 bits
    uint16_t lift[4097];    // its brightening, 1024 = 1
    float black, scale;     // the shades used, stretched to all of them
} finish_t;

// The mean over (2r+1)^2 of a bw x bh plane, in place.
static void box_mean(float *p, int w, int h, int r, float *tmp) {
    for (int y = 0; y < h; y++) {
        float *row = p + (size_t)y * w, s = 0;
        int n = 0;
        memcpy(tmp, row, sizeof(float) * (size_t)w);
        for (int x = 0; x < imin(r, w); x++) {
            s += tmp[x];
            n++;
        }
        for (int x = 0; x < w; x++) {
            if (x + r < w) {
                s += tmp[x + r];
                n++;
            }
            if (x - r - 1 >= 0) {
                s -= tmp[x - r - 1];
                n--;
            }
            row[x] = s / (float)n;
        }
    }
    // columns, a whole row at a time
    float *sum = tmp, *copy = tmp + w;
    memcpy(copy, p, sizeof(float) * (size_t)w * h);
    memset(sum, 0, sizeof(float) * (size_t)w);
    int n = 0;
    for (int y = 0; y < imin(r, h); y++) {
        for (int x = 0; x < w; x++) {
            sum[x] += copy[(size_t)y * w + x];
        }
        n++;
    }
    for (int y = 0; y < h; y++) {
        if (y + r < h) {
            const float *q = copy + (size_t)(y + r) * w;
            for (int x = 0; x < w; x++) {
                sum[x] += q[x];
            }
            n++;
        }
        if (y - r - 1 >= 0) {
            const float *q = copy + (size_t)(y - r - 1) * w;
            for (int x = 0; x < w; x++) {
                sum[x] -= q[x];
            }
            n--;
        }
        float *row = p + (size_t)y * w, k = 1 / (float)n;
        for (int x = 0; x < w; x++) {
            row[x] = sum[x] * k;
        }
    }
}

// The local brightness by a guided filter: smooth within a surface, but it
// steps where the picture steps, so that no halo appears around things.
static int find_base(finish_t *t) {
    int bw = t->bw, bh = t->bh;
    size_t n = (size_t)bw * bh;
    float *mean = malloc(sizeof(float) * n * 2), *tmp = malloc(sizeof(float) * (n + (size_t)bw + 8));
    if (mean == NULL || tmp == NULL) {
        free(mean);
        free(tmp);
        return -1;
    }
    float *sq = mean + n;
    for (int y = 0; y < bh; y++) {
        for (int x = 0; x < bw; x++) {
            uint32_t s = 0;
            for (int j = 0; j < BASE_STEP; j += 2) {
                const uint16_t *p = t->y + (size_t)(y * BASE_STEP + j) * t->w + x * BASE_STEP;
                for (int i = 0; i < BASE_STEP; i++) {
                    s += p[i];
                }
            }
            float v = (float)s / (BASE_STEP * BASE_STEP / 2) / 4080;
            mean[(size_t)y * bw + x] = v;
            sq[(size_t)y * bw + x] = v * v;
        }
    }
    int r = imax(4, imax(bw, bh) / 24);
    box_mean(mean, bw, bh, r, tmp);
    box_mean(sq, bw, bh, r, tmp);
    for (size_t i = 0; i < n; i++) {
        float var = sq[i] - mean[i] * mean[i];
        var = var < 0 ? 0 : var;
        t->a[i] = var / (var + 0.008f);
        t->b[i] = mean[i] * (1 - t->a[i]);
    }
    box_mean(t->a, bw, bh, r / 2, tmp);
    box_mean(t->b, bw, bh, r / 2, tmp);
    free(mean);
    free(tmp);
    return 0;
}

static void finish_luma(void *ctx, int y0, int y1) {
    finish_t *t = ctx;
    const photo_look_t *k = t->look;
    int w = t->w, h = t->h;
    size_t W = (size_t)w;
    float *fa = malloc(sizeof(float) * (W * 2 + 2 * (size_t)t->bw + 2));
    int32_t *line = malloc(sizeof(int32_t) * (W * 4 + 4));
    if (fa == NULL || line == NULL) {
        free(fa);
        free(line);
        return;
    }
    float *fb = fa + W, *ra = fb + W, *rb = ra + t->bw;
    int32_t *blur = line + 1, *base = line + W + 2, *step = base + W, *line1 = step + W;
    int detail = (int)lrintf(k->detail * 256), sharpen = (int)lrintf(k->sharpen * 256);
    int core = (int)lrintf(t->core);
    for (int y = y0; y < y1; y++) {
        // the filter's two numbers for this row, then for each pixel
        float fy = ((float)y + 0.5f) / BASE_STEP - 0.5f;
        int iy = iclamp((int)floorf(fy), 0, imax(t->bh - 2, 0)), jy = imin(iy + 1, t->bh - 1);
        float ty = fclamp(fy - (float)iy, 0, 1);
        const float *a0 = t->a + (size_t)iy * t->bw, *a1 = t->a + (size_t)jy * t->bw;
        const float *b0 = t->b + (size_t)iy * t->bw, *b1 = t->b + (size_t)jy * t->bw;
        for (int x = 0; x < t->bw; x++) {
            ra[x] = a0[x] + (a1[x] - a0[x]) * ty;
            rb[x] = b0[x] + (b1[x] - b0[x]) * ty;
        }
        for (int x = 0; x < w; x++) {
            float fx = ((float)x + 0.5f) / BASE_STEP - 0.5f;
            int ix = (int)fx;
            ix = ix > t->bw - 2 ? t->bw - 2 : ix;
            ix = ix < 0 ? 0 : ix;
            float tx = fx - (float)ix;
            tx = tx < 0 ? 0 : tx > 1 ? 1 : tx;
            int jx = ix + 1 < t->bw ? ix + 1 : ix;
            fa[x] = ra[ix] + (ra[jx] - ra[ix]) * tx;
            fb[x] = (rb[ix] + (rb[jx] - rb[ix]) * tx) * 4080;
        }
        const uint16_t *p1 = t->y + (size_t)y * W;
        const uint16_t *p0 = y > 0 ? p1 - W : p1, *p2 = y < h - 1 ? p1 + W : p1;
        const uint16_t *pm = y > 1 ? p0 - W : p0, *pp = y < h - 2 ? p2 + W : p2;
        // 1 4 6 4 1 down, then across: what is left over is the fine detail
        for (int x = 0; x < w; x++) {
            step[x] = pm[x] + 4 * p0[x] + 6 * p1[x] + 4 * p2[x] + pp[x];
        }
        for (int x = 2; x < w - 2; x++) {
            blur[x] = (step[x - 2] + 4 * step[x - 1] + 6 * step[x] + 4 * step[x + 1] + step[x + 2] + 128) >> 8;
        }
        for (int x = 0; x < 2; x++) {
            blur[x] = p1[x];
            blur[w - 1 - x] = p1[w - 1 - x];
        }
        // a sensor's dead or stuck pixel stands out from all around it: no
        // brighter than the brightest neighbour, no darker than the darkest
        for (int x = 1; x < w - 1; x++) {
            int a = p0[x] > p2[x] ? p0[x] : p2[x], b = p0[x] < p2[x] ? p0[x] : p2[x];
            int c = p1[x - 1] > p1[x + 1] ? p1[x - 1] : p1[x + 1], d = p1[x - 1] < p1[x + 1] ? p1[x - 1] : p1[x + 1];
            int hi = (a > c ? a : c) + 16, lo = (b < d ? b : d) - 16, v = p1[x];
            v = v > hi ? hi : v;
            line1[x] = v < lo ? lo : v;
        }
        line1[0] = p1[0];
        line1[w - 1] = p1[w - 1];
        for (int x = 0; x < w; x++) {
            base[x] = (int32_t)(fa[x] * (float)p1[x] + fb[x] + 0.5f);
        }
        uint8_t *out = t->out + (size_t)y * W;
        uint16_t *gains = y & 1 ? NULL : t->gains + (size_t)(y / 2) * (w / 2);
        for (int x = 0; x < w; x++) {
            int b = base[x] < 0 ? 0 : base[x] > 4096 ? 4096 : base[x];
            int lift = t->lift[b];
            int fine = line1[x] - blur[x];
            // sharpen what stands out of the noise, and take half the noise away
            int s = fine > core ? fine - core : fine < -core ? fine + core : 0;
            int noise = (fine - s) >> 1;
            s = s > 480 ? 480 : s < -480 ? -480 : s;
            int d = (((line1[x] - noise - b) * detail + s * sharpen) >> 8) * lift >> 10;
            int v = t->to[b] + d;
            v = (v + 8) >> 4;
            out[x] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
            if (gains != NULL && !(x & 1) && x / 2 < w / 2) {
                gains[x / 2] = (uint16_t)lift;
            }
        }
    }
    free(fa);
    free(line);
}

static void finish_chroma(void *ctx, int y0, int y1) {
    finish_t *t = ctx;
    const photo_look_t *k = t->look;
    int cw = t->w / 2, ch = t->h / 2;
    uint8_t *plane = t->out + (size_t)t->w * t->h;
    // colour noise is coarse and ugly: average over 5x5 samples what is
    // about the same colour
    int near = iclamp((int)lrintf(t->core * 3), 24, 200);
    float sat = k->saturation;
    float du = -14 * k->warmth, dv = 10 * k->warmth;
    for (int y = y0; y < y1; y++) {
        uint8_t *out = plane + (size_t)y * t->w;
        const uint16_t *gains = t->gains + (size_t)y * cw;
        const uint16_t *mid = t->uv + (size_t)y * cw * 2;
        for (int x = 0; x < cw; x++) {
            int u0 = mid[2 * x], v0 = mid[2 * x + 1], u = 4 * u0, v = 4 * v0, n = 4;
            for (int j = -2; j <= 2; j++) {
                const uint16_t *r = t->uv + (size_t)iclamp(y + j, 0, ch - 1) * cw * 2;
                for (int i = -2; i <= 2; i++) {
                    int xx = x + i;
                    xx = xx < 0 ? 0 : xx > cw - 1 ? cw - 1 : xx;
                    int uu = r[2 * xx], vv = r[2 * xx + 1];
                    int ok = abs(uu - u0) + abs(vv - v0) < near;
                    u += ok ? uu : 0;
                    v += ok ? vv : 0;
                    n += ok;
                }
            }
            // a shadow made brighter keeps its colour, not all of its noise
            float g = (float)gains[x] / 1024;
            g = sat * (g > 1 ? fclamp(1 + (g - 1) * 0.75f, 1, 2.2f) : g);
            float fu = 128 + ((float)u / (float)n / 16 - 128) * g + du;
            float fv = 128 + ((float)v / (float)n / 16 - 128) * g + dv;
            out[2 * x] = (uint8_t)(fclamp(fu, 0, 255) + 0.5f);
            out[2 * x + 1] = (uint8_t)(fclamp(fv, 0, 255) + 0.5f);
        }
    }
}

// The brightening a scene wants: its middle shade to a middle grey, as long
// as that does not wash out what is bright already.
float photo_auto_gain(const uint32_t hist[256], uint32_t n) {
    uint32_t c = 0;
    int median = 0, high = 0;
    for (int i = 0; i < 256; i++) {
        c += hist[i];
        if (c < n / 2) {
            median = i;
        }
        if (c < n / 10 * 9) {
            high = i;
        }
    }
    float x = fclamp((float)median / 255, 0.02f, 1), hi = fclamp((float)high / 255, 0.05f, 1);
    // solve x * g / (1 + (g - 1) * x) = want
    float want = 0.37f, g = want * (1 - x) / (x * (1 - want));
    float top = 0.86f, gh = top * (1 - hi) / (hi * (1 - top));
    g = g > gh ? gh : g;
    return fclamp(g, 1, 3.5f);
}

static void finish_tables(finish_t *t) {
    const photo_look_t *k = t->look;
    for (int i = 0; i <= 4096; i++) {
        float x = (float)i / 4080, s = fclamp((x - t->black) * t->scale, 0, 1);
        float v = curve(tone(s, t->gain, k->shadows), k->contrast, k->fade);
        t->to[i] = (int16_t)lrintf(4080 * v);
        // how much the shades around x are spread: details follow, part way
        float e = 0.02f, s1 = fclamp((x + e - t->black) * t->scale, 0, 1), s0 = fclamp((x - e - t->black) * t->scale, 0, 1);
        float slope = (curve(tone(s1, t->gain, k->shadows), k->contrast, k->fade)
            - curve(tone(s0, t->gain, k->shadows), k->contrast, k->fade)) / (2 * e);
        float ratio = x > 0.01f ? v / x : slope;
        float l = 0.5f * slope + 0.5f * ratio;
        t->lift[i] = (uint16_t)lrintf(1024 * fclamp(l, 0.4f, 4));
    }
}

// --- all of it -----------------------------------------------------------

typedef struct {
    int w;
    const uint16_t *acc;
    const uint8_t *ws;
    uint16_t *out;
    int pair;
    const uint32_t *recip;
} divide_t;

static void divide_rows(void *ctx, int y0, int y1) {
    divide_t *d = ctx;
    for (int y = y0; y < y1; y++) {
        const uint16_t *a = d->acc + (size_t)y * d->w * (d->pair ? 2 : 1);
        const uint8_t *w = d->ws + (size_t)y * d->w;
        uint16_t *o = d->out + (size_t)y * d->w * (d->pair ? 2 : 1);
        if (d->pair) {
            for (int x = 0; x < d->w; x++) {
                uint32_t r = d->recip[w[x]];
                o[2 * x] = (uint16_t)((a[2 * x] * r + 32768) >> 16);
                o[2 * x + 1] = (uint16_t)((a[2 * x + 1] * r + 32768) >> 16);
            }
        } else {
            for (int x = 0; x < d->w; x++) {
                o[x] = (uint16_t)((a[x] * d->recip[w[x]] + 32768) >> 16);
            }
        }
    }
}

// How much fine structure a frame has.
static uint64_t sharpness(const nv12_frame_t *f) {
    uint64_t s = 0;
    for (int y = f->height / 8; y < f->height * 7 / 8; y += 7) {
        const uint8_t *r = f->data + (size_t)y * f->stride, *q = r + (size_t)2 * f->stride;
        uint32_t t = 0;
        for (int x = f->width / 8; x < f->width * 7 / 8; x++) {
            int a = r[x] + r[x + 1] - r[x + 2] - r[x + 3], b = r[x] + r[x + 1] - q[x] - q[x + 1];
            a = abs(a) - 16;
            b = abs(b) - 16;
            t += (uint32_t)((a > 0 ? a : 0) + (b > 0 ? b : 0));
        }
        s += t;
    }
    return s;
}

int photo_develop(const nv12_frame_t *fr, int n, const photo_look_t *look,
    uint8_t *out, int threads, photo_stats_t *st) {
    photo_stats_t dummy;
    st = st != NULL ? st : &dummy;
    memset(st, 0, sizeof(*st));
    if (n < 1 || n > PHOTO_MAX_FRAMES || fr[0].width < 64 || fr[0].height < 64) {
        return -1;
    }
    int w = fr[0].width, h = fr[0].height, cw = w / 2, ch = h / 2;
    size_t N = (size_t)w * h, C = (size_t)cw * ch;
    int ret = -1;
    int ref = 0;
    uint64_t best = 0;
    for (int i = 0; i < n && n > 1; i++) {
        uint64_t s = sharpness(&fr[i]);
        if (s > best + best / 50) {
            best = s;
            ref = i;
        }
    }
    st->reference = ref;

    merge_t m;
    memset(&m, 0, sizeof(m));
    pthread_mutex_init(&m.lock, NULL);
    m.ref = &fr[ref];
    m.tw = (w + TILE - 1) / TILE;
    m.th = (h + TILE - 1) / TILE;
    move_t *moves = malloc(sizeof(move_t) * (size_t)m.tw * m.th);
    uint32_t (*hist)[64] = calloc(NOISE_BINS, sizeof(*hist));
    m.acc = malloc(sizeof(uint16_t) * (N + 2 * C));
    m.wsum = malloc(N + C);
    finish_t *t = calloc(1, sizeof(*t));
    small_t rs = { NULL, NULL, 0, 0, 0, 0 };
    if (moves == NULL || hist == NULL || m.acc == NULL || m.wsum == NULL || t == NULL
        || small_make(&rs, m.ref) < 0) {
        goto done;
    }
    m.moves = moves;
    m.hist = hist;
    m.cacc = m.acc + N;
    m.cwsum = m.wsum + N;
    // the reference goes in first, at full weight
    for (int y = 0; y < h; y++) {
        const uint8_t *r = m.ref->data + (size_t)y * m.ref->stride;
        uint16_t *a = m.acc + (size_t)y * w;
        for (int x = 0; x < w; x++) {
            a[x] = (uint16_t)(r[x] * FULL_WEIGHT);
        }
    }
    for (int y = 0; y < ch; y++) {
        const uint8_t *r = m.ref->data + (size_t)m.ref->stride * (h + y);
        uint16_t *a = m.cacc + (size_t)y * cw * 2;
        for (int x = 0; x < 2 * cw; x++) {
            a[x] = (uint16_t)(r[x] * FULL_WEIGHT);
        }
    }
    memset(m.wsum, FULL_WEIGHT, N + C);

    float shift = 0;
    st->noise = 1;
    for (int i = 0, first = 1; i < n; i++) {
        if (i == ref) {
            continue;
        }
        small_t fs;
        if (small_make(&fs, &fr[i]) < 0) {
            goto done;
        }
        align_t a = { m.ref, &fr[i], &rs, &fs, 0, 0, m.tw, m.th, moves };
        find_global(&rs, &fs, &a.gx, &a.gy);
        shift += 16 * hypotf((float)a.gx, (float)a.gy);
        a.gx *= 4;
        a.gy *= 4;
        rows_run(align_rows, &a, m.th, 1, threads);
        free(fs.q);
        m.f = &fr[i];
        if (first) {
            m.measure = 1;
            rows_run(merge_rows, &m, h, 2, threads);
            m.measure = 0;
            st->noise = set_limits(&m);
            first = 0;
        }
        rows_run(merge_rows, &m, h, 2, threads);
    }
    st->shift = n > 1 ? shift / (float)(n - 1) : 0;
    st->merged = 1 + (float)m.weight / FULL_WEIGHT / (float)N;

    // the sums divided out, 12 bits, in place
    uint32_t recip[256];
    recip[0] = 0;
    for (int i = 1; i < 256; i++) {
        recip[i] = (uint32_t)(65536 * 16 / i);
    }
    divide_t d = { w, m.acc, m.wsum, m.acc, 0, recip };
    rows_run(divide_rows, &d, h, 1, threads);
    d = (divide_t) { cw, m.cacc, m.cwsum, m.cacc, 1, recip };
    rows_run(divide_rows, &d, ch, 1, threads);

    uint32_t shades[256] = { 0 }, count = 0;
    for (int y = 0; y < h; y += 4) {
        const uint16_t *r = m.acc + (size_t)y * w;
        for (int x = 0; x < w; x += 4) {
            shades[imin(r[x] >> 4, 255)]++;
            count++;
        }
    }
    t->black = 0;
    t->scale = 1;
    t->gain = look->gain;
    if (look->gain <= 0) {
        // stretch the shades used to all there are, but only a little
        uint32_t c = 0;
        int lo = 0, hi = 255;
        while (lo < 14 && (c += shades[lo]) < count / 200) {
            lo++;
        }
        c = 0;
        while (hi > 215 && (c += shades[hi]) < count / 500) {
            hi--;
        }
        t->black = (float)lo / 255;
        t->scale = 255 / (float)(hi - lo);
        t->gain = photo_auto_gain(shades, count);
    }
    st->gain = t->gain;
    t->w = w;
    t->h = h;
    t->bw = w / BASE_STEP;
    t->bh = h / BASE_STEP;
    t->y = m.acc;
    t->uv = m.cacc;
    t->wsum = m.wsum;
    t->cwsum = m.cwsum;
    t->out = out;
    t->look = look;
    t->core = fclamp(16 * 1.6f * st->noise / sqrtf(st->merged), 6, 120);
    t->a = malloc(sizeof(float) * (size_t)t->bw * t->bh * 2);
    t->gains = malloc(sizeof(uint16_t) * (C + 1));
    if (t->a == NULL || t->gains == NULL) {
        goto done;
    }
    t->b = t->a + (size_t)t->bw * t->bh;
    if (find_base(t) < 0) {
        goto done;
    }
    finish_tables(t);
    rows_run(finish_luma, t, h, 2, threads);
    rows_run(finish_chroma, t, ch, 1, threads);
    ret = 0;
done:
    if (t != NULL) {
        free(t->a);
        free(t->gains);
        free(t);
    }
    free(rs.q);
    free(moves);
    free(hist);
    free(m.acc);
    free(m.wsum);
    pthread_mutex_destroy(&m.lock);
    return ret;
}
