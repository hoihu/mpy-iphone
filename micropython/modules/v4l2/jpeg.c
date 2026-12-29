// Reading back the camera's own photos: a baseline JPEG decoder (Huffman,
// 8 bits, Y alone or YCbCr at 4:2:0, 4:2:2 or 4:4:4, restart markers), for
// the photo viewer. It can decode to 1/2, 1/4 or 1/8 of the size, which skips
// most of the arithmetic: a screen has no use for eight million pixels.
#include <errno.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "nv12.h"

#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("O3")
#endif

static const uint8_t zigzag[64] = {
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
};

typedef struct {
    uint8_t len[512], sym[512]; // codes of up to 9 bits at a look
    int32_t max[18];            // else: per length, the largest code + 1 ...
    int32_t delta[17];          // ... and from a code to its place in vals
    uint8_t vals[256];
    int present;
} table_t;

typedef struct {
    int id, h, v, tq, td, ta, dc;
    uint8_t *plane;
    int stride, pw, ph;
} comp_t;

typedef struct {
    const uint8_t *p, *end;
    uint64_t acc;
    int bits;
    table_t dc[4], ac[4];
    float q[4][64];
    comp_t c[3];
    int n, w, h, hmax, vmax, restart;
} dec_t;

static int make_table(table_t *t, const uint8_t *bits, const uint8_t *vals, int n) {
    memset(t, 0, sizeof(*t));
    memcpy(t->vals, vals, (size_t)n);
    int code = 0, k = 0;
    for (int len = 1; len <= 16; len++) {
        t->delta[len] = k - code;
        for (int i = 0; i < bits[len - 1]; i++, code++, k++) {
            if (code >= 1 << len) {
                return -1;
            }
            if (len <= 9) {
                for (int j = 0; j < 1 << (9 - len); j++) {
                    int at = (code << (9 - len)) + j;
                    t->len[at] = (uint8_t)len;
                    t->sym[at] = vals[k];
                }
            }
        }
        t->max[len] = code << (16 - len);
        code <<= 1;
    }
    t->max[17] = INT32_MAX;
    t->present = 1;
    return 0;
}

static void fill(dec_t *d) {
    while (d->bits <= 48) {
        int b = 0;
        if (d->p < d->end) {
            b = *d->p;
            if (b == 0xff) {
                if (d->p + 1 < d->end && d->p[1] == 0) {
                    d->p += 2;
                } else {
                    b = 0; // a marker: zeros from here on, it stays unread
                }
            } else {
                d->p++;
            }
        }
        d->acc = (d->acc << 8) | (uint64_t)b;
        d->bits += 8;
    }
}

static int symbol(dec_t *d, const table_t *t) {
    if (d->bits < 32) {
        fill(d);
    }
    int look = (int)(d->acc >> (d->bits - 16)) & 0xffff, len = t->len[look >> 7];
    if (len) {
        d->bits -= len;
        return t->sym[look >> 7];
    }
    for (len = 10; look >= t->max[len]; len++) {
    }
    if (len > 16) {
        return -1;
    }
    d->bits -= len;
    int k = (look >> (16 - len)) + t->delta[len];
    return k >= 0 && k < 256 ? t->vals[k] : -1;
}

static int receive(dec_t *d, int n) {
    if (n == 0) {
        return 0;
    }
    if (d->bits < 32) {
        fill(d);
    }
    int v = (int)(d->acc >> (d->bits - n)) & ((1 << n) - 1);
    d->bits -= n;
    return v < 1 << (n - 1) ? v - (1 << n) + 1 : v;
}

// cosines for an n-point inverse transform of the n lowest frequencies of 8
static void make_cos(float *m, int n) {
    for (int x = 0; x < n; x++) {
        for (int u = 0; u < n; u++) {
            m[x * n + u] = (float)((u ? 0.5 : sqrt(0.125)) * cos((2 * x + 1) * u * M_PI / (2 * n)));
        }
    }
}

// A block of coefficients to n x n shades (n: 8, 4, 2 or 1).
static void inverse(const float *co, int n, const float *m, uint8_t *out, int stride) {
    float tmp[64];
    if (n == 1) {
        float v = co[0] / 8 + 128.5f;
        out[0] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
        return;
    }
    for (int v = 0; v < n; v++) {
        for (int x = 0; x < n; x++) {
            float s = 0;
            for (int u = 0; u < n; u++) {
                s += m[x * n + u] * co[v * 8 + u];
            }
            tmp[v * n + x] = s;
        }
    }
    for (int y = 0; y < n; y++) {
        float row[8] = { 0 };
        for (int v = 0; v < n; v++) {
            float k = m[y * n + v];
            for (int x = 0; x < n; x++) {
                row[x] += k * tmp[v * n + x];
            }
        }
        for (int x = 0; x < n; x++) {
            float v = row[x] + 128.5f;
            out[y * stride + x] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
        }
    }
}

static int block(dec_t *d, comp_t *c, float *co, int n) {
    const table_t *dc = &d->dc[c->td], *ac = &d->ac[c->ta];
    const float *q = d->q[c->tq];
    int s = symbol(d, dc);
    if (s < 0 || s > 15) {
        return -1;
    }
    c->dc += receive(d, s);
    memset(co, 0, 64 * sizeof(float));
    co[0] = (float)c->dc * q[0];
    for (int k = 1; k < 64; k++) {
        s = symbol(d, ac);
        if (s < 0) {
            return -1;
        }
        int run = s >> 4, size = s & 15;
        if (size == 0) {
            if (run != 15) {
                break;
            }
            k += 15;
            continue;
        }
        k += run;
        if (k > 63) {
            return -1;
        }
        int v = receive(d, size), at = zigzag[k];
        if ((at & 7) < n && at >> 3 < n) {
            co[at] = (float)v * q[k];
        }
    }
    return 0;
}

static int scan(dec_t *d, int n) {
    float m[64], co[64];
    make_cos(m, n);
    int mw = (d->w + 8 * d->hmax - 1) / (8 * d->hmax), mh = (d->h + 8 * d->vmax - 1) / (8 * d->vmax);
    int left = d->restart;
    for (int my = 0; my < mh; my++) {
        for (int mx = 0; mx < mw; mx++) {
            if (d->restart && left-- == 0) {
                d->bits = 0;
                d->acc = 0;
                while (d->p + 1 < d->end && !(d->p[0] == 0xff && d->p[1] >= 0xd0 && d->p[1] <= 0xd7)) {
                    d->p++;
                }
                d->p += d->p + 1 < d->end ? 2 : 0;
                for (int i = 0; i < d->n; i++) {
                    d->c[i].dc = 0;
                }
                left = d->restart - 1;
            }
            for (int i = 0; i < d->n; i++) {
                comp_t *c = &d->c[i];
                for (int v = 0; v < c->v; v++) {
                    for (int h = 0; h < c->h; h++) {
                        if (block(d, c, co, n) < 0) {
                            return -1;
                        }
                        inverse(co, n, m, c->plane + (size_t)((my * c->v + v) * n) * c->stride + (mx * c->h + h) * n, c->stride);
                    }
                }
            }
        }
    }
    return 0;
}

static unsigned be16(const uint8_t *p) {
    return (unsigned)p[0] << 8 | p[1];
}

// The headers up to the scan. 0 when there is something to decode.
static int headers(dec_t *d, const uint8_t *data, size_t len) {
    const uint8_t *p = data, *end = data + len;
    if (len < 4 || p[0] != 0xff || p[1] != 0xd8) {
        return -1;
    }
    p += 2;
    while (p + 4 <= end) {
        if (p[0] != 0xff) {
            return -1;
        }
        int marker = p[1];
        if (marker == 0xff) {
            p++;
            continue;
        }
        size_t n = be16(p + 2);
        const uint8_t *s = p + 4, *e = p + 2 + n;
        if (n < 2 || e > end) {
            return -1;
        }
        p = e;
        if (marker == 0xdb) {
            while (s + 65 <= e) {
                int wide = s[0] >> 4, id = s[0] & 3;
                if (wide || s[0] & 0xc) {
                    return -1;
                }
                for (int i = 0; i < 64; i++) {
                    d->q[id][i] = s[1 + i];
                }
                s += 65;
            }
        } else if (marker == 0xc4) {
            while (s + 17 <= e) {
                int id = s[0], count = 0;
                for (int i = 0; i < 16; i++) {
                    count += s[1 + i];
                }
                if (id & 0xec || count > 256 || s + 17 + count > e
                    || make_table(id & 0x10 ? &d->ac[id & 3] : &d->dc[id & 3], s + 1, s + 17, count) < 0) {
                    return -1;
                }
                s += 17 + count;
            }
        } else if (marker == 0xc0 || marker == 0xc1) {
            if (e - s < 6 || s[0] != 8 || (s[5] != 1 && s[5] != 3) || e - s < 6 + 3 * s[5]) {
                return -1;
            }
            d->h = (int)be16(s + 1);
            d->w = (int)be16(s + 3);
            d->n = s[5];
            for (int i = 0; i < d->n; i++) {
                comp_t *c = &d->c[i];
                c->id = s[6 + 3 * i];
                c->h = s[7 + 3 * i] >> 4;
                c->v = s[7 + 3 * i] & 15;
                c->tq = s[8 + 3 * i] & 3;
                if (c->h < 1 || c->h > 2 || c->v < 1 || c->v > 2) {
                    return -1;
                }
                d->hmax = c->h > d->hmax ? c->h : d->hmax;
                d->vmax = c->v > d->vmax ? c->v : d->vmax;
            }
            if (d->n == 1) { // one component: its blocks follow one another
                d->c[0].h = d->c[0].v = d->hmax = d->vmax = 1;
            }
        } else if (marker >= 0xc2 && marker <= 0xcf && marker != 0xc8 && marker != 0xcc) {
            return -1; // progressive, lossless, arithmetic
        } else if (marker == 0xdd && e - s >= 2) {
            d->restart = (int)be16(s);
        } else if (marker == 0xda) {
            if (d->w <= 0 || d->h <= 0 || e - s < 1 + 2 * d->n || s[0] != d->n) {
                return -1;
            }
            for (int i = 0; i < d->n; i++) {
                comp_t *c = &d->c[i];
                c->td = s[2 + 2 * i] >> 4 & 3;
                c->ta = s[2 + 2 * i] & 3;
                if (c->id != s[1 + 2 * i] || !d->dc[c->td].present || !d->ac[c->ta].present) {
                    return -1;
                }
            }
            d->p = e;
            d->end = end;
            return 0;
        }
    }
    return -1;
}

int nv12_read_jpeg(const uint8_t *data, size_t len, int scale, nv12_frame_t *out, uint8_t **owner) {
    int n = 8 / (scale == 2 || scale == 4 || scale == 8 ? scale : 1), ret = -1;
    dec_t *d = calloc(1, sizeof(*d));
    uint8_t *pic = NULL;
    *owner = NULL;
    if (d == NULL) {
        errno = ENOMEM;
        return -1;
    }
    errno = EINVAL;
    if (headers(d, data, len) < 0 || (int64_t)d->w * d->h > 64000000) {
        goto done;
    }
    int mw = (d->w + 8 * d->hmax - 1) / (8 * d->hmax), mh = (d->h + 8 * d->vmax - 1) / (8 * d->vmax);
    size_t total = 0;
    for (int i = 0; i < d->n; i++) {
        comp_t *c = &d->c[i];
        c->stride = mw * c->h * n;
        c->pw = c->stride;
        c->ph = mh * c->v * n;
        total += (size_t)c->stride * c->ph;
    }
    uint8_t *planes = malloc(total);
    int w = d->w * n / 8 & ~1, h = d->h * n / 8 & ~1;
    if (planes == NULL || w < 2 || h < 2 || (pic = malloc((size_t)w * h * 3 / 2)) == NULL) {
        free(planes);
        errno = ENOMEM;
        goto done;
    }
    uint8_t *q = planes;
    for (int i = 0; i < d->n; i++) {
        d->c[i].plane = q;
        q += (size_t)d->c[i].stride * d->c[i].ph;
    }
    if (scan(d, n) == 0) {
        for (int y = 0; y < h; y++) {
            memcpy(pic + (size_t)y * w, d->c[0].plane + (size_t)y * d->c[0].stride, (size_t)w);
        }
        uint8_t *uv = pic + (size_t)w * h;
        memset(uv, 128, (size_t)w * h / 2);
        for (int y = 0; d->n == 3 && y < h / 2; y++) {
            for (int k = 0; k < 2; k++) {
                const comp_t *c = &d->c[1 + k];
                int sx = 2 * c->h / d->hmax, sy = 2 * c->v / d->vmax;
                sx = sx < 1 ? 1 : sx;
                sy = sy < 1 ? 1 : sy;
                const uint8_t *r = c->plane + (size_t)(y * sy) * c->stride;
                for (int x = 0; x < w / 2; x++) {
                    uv[(size_t)y * w + 2 * x + k] = r[x * sx];
                }
            }
        }
        *out = (nv12_frame_t) { pic, w, h, w, 0 };
        *owner = pic;
        pic = NULL;
        ret = 0;
    } else {
        errno = EINVAL;
    }
    free(planes);
done:
    free(pic);
    free(d);
    return ret;
}
