// nv12: see nv12.h.
#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>

#include "nv12.h"

#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("O3")
#endif

void nv12_turned_size(const nv12_frame_t *f, int rot, int *w, int *h) {
    if (rot == 90 || rot == 270) {
        *w = f->height;
        *h = f->width;
    } else {
        *w = f->width;
        *h = f->height;
    }
}

// Where the turned picture's pixels come from. A turn by a multiple of 90
// degrees keeps the frame's columns and rows apart: the frame's x depends on
// only one of the turned picture's x and y, and its y on the other. So a
// byte's offset in the frame is a sum of one term per turned column and one
// per turned row, for luma and for chroma alike.
typedef struct {
    int swap;           // the turned x picks the frame's row
    int flip_x, flip_y; // count the frame's x, y down from the far edge
    int tw, th;         // turned size
} turn_t;

static void turn_init(turn_t *t, const nv12_frame_t *f, int rot, int mirror) {
    nv12_turned_size(f, rot, &t->tw, &t->th);
    t->swap = rot == 90 || rot == 270;
    // 90 clockwise: frame (sx, sy) lands at (H-1-sy, sx), so sx = ty and
    // sy = H-1-tx. 270: it lands at (sy, W-1-sx), so sx = W-1-ty, sy = tx.
    t->flip_x = rot == 180 || rot == 270;
    t->flip_y = rot == 180 || rot == 90;
    if (mirror) {
        // flipping the turned x flips whichever frame axis it picks
        if (t->swap) {
            t->flip_y = !t->flip_y;
        } else {
            t->flip_x = !t->flip_x;
        }
    }
}

// Offsets of turned column tx (col) or row ty (!col) into the luma plane and
// into the chroma plane.
static void turn_offsets(const turn_t *t, const nv12_frame_t *f, int pos, int col,
    int *luma, int *chroma) {
    int picks_row = col ? t->swap : !t->swap;
    if (picks_row) {
        int sy = t->flip_y ? f->height - 1 - pos : pos;
        *luma = sy * f->stride;
        *chroma = f->full_chroma ? sy * 2 * f->stride : (sy / 2) * f->stride;
    } else {
        int sx = t->flip_x ? f->width - 1 - pos : pos;
        *luma = sx;
        *chroma = f->full_chroma ? 2 * sx : sx & ~1;
    }
}

static uint8_t clamp8(int v) {
    return v < 0 ? 0 : v > 255 ? 255 : (uint8_t)v;
}

static int clamp_zoom(int zoom) {
    return zoom < 256 ? 256 : zoom > 16 * 256 ? 16 * 256 : zoom;
}

void nv12_half(const nv12_frame_t *f, uint8_t *data, nv12_frame_t *half) {
    int w = f->width / 2, h = f->height / 2;
    for (int y = 0; y < h; y++) {
        const uint8_t *a = f->data + (size_t)(2 * y) * f->stride, *b = a + f->stride;
        uint8_t *o = data + (size_t)y * w;
        for (int x = 0; x < w; x++) {
            o[x] = (uint8_t)((a[2 * x] + a[2 * x + 1] + b[2 * x] + b[2 * x + 1] + 2) >> 2);
        }
    }
    const uint8_t *chroma = f->data + (size_t)f->stride * f->height;
    uint8_t *o = data + (size_t)w * h;
    for (int y = 0; y < h; y++) {
        memcpy(o + (size_t)y * 2 * w, chroma + (size_t)y * f->stride, 2 * (size_t)w);
    }
    *half = (nv12_frame_t) { data, w, h, w, 1 };
}

// One turned column or row of a rectangle: the two pixels it lies between,
// as offsets into the luma plane, how far it is from the first (0..255), and
// its chroma.
typedef struct {
    int a, b, t, chroma;
} spot_t;

typedef struct {
    const uint8_t *luma, *chroma, *tables;
    const spot_t *col, *row;
    uint8_t *dst;
    int dst_stride, w, j0, j1, band;
} draw_t;

// BT.601 full range, 16.16: R = Y + 1.402 Cr', G = Y - 0.344136 Cb' -
// 0.714136 Cr', B = Y + 1.772 Cb'
static int rv[256], gu[256], gv[256], bu[256];

static void *draw_rows(void *arg) {
    const draw_t *d = arg;
    const uint8_t *yt = d->tables, *ut = yt ? yt + 256 : NULL, *vt = yt ? yt + 512 : NULL;
    // A picture turned on its side reads the frame a column at a time: one
    // row of the rectangle would touch a new cache line of the frame with
    // every pixel. So go through the rectangle in bands of 16 rows, column
    // by column: the 16 pixels of a column then lie side by side in the
    // frame, and the frame is read row after row.
    for (int j0 = d->j0; j0 < d->j1; j0 += d->band) {
        int j1 = j0 + d->band < d->j1 ? j0 + d->band : d->j1;
        for (int i = 0; i < d->w; i++) {
            const spot_t *c = &d->col[i];
            const uint8_t *la = d->luma + c->a, *lb = d->luma + c->b, *lc = d->chroma + c->chroma;
            uint8_t *out = d->dst + (size_t)j0 * d->dst_stride + (size_t)i * 4;
            for (int j = j0; j < j1; j++, out += d->dst_stride) {
                const spot_t *q = &d->row[j];
                int p = la[q->a] * (256 - c->t) + lb[q->a] * c->t;
                int r = la[q->b] * (256 - c->t) + lb[q->b] * c->t;
                int y = (p * (256 - q->t) + r * q->t + 32768) >> 16;
                int u = lc[q->chroma], v = lc[q->chroma + 1];
                if (yt != NULL) {
                    y = yt[y];
                    u = ut[u];
                    v = vt[v];
                }
                y = (y << 16) + 32768;
                *(uint32_t *)out = ((uint32_t)clamp8((y + rv[v]) >> 16) << 16)
                    | ((uint32_t)clamp8((y - gu[u] - gv[v]) >> 16) << 8)
                    | clamp8((y + bu[u]) >> 16);
            }
        }
    }
    return NULL;
}

static void find_spots(spot_t *out, int n, const turn_t *t, const nv12_frame_t *f, int col,
    int64_t start, int64_t step) {
    int size = col ? t->tw : t->th, unused;
    for (int i = 0; i < n; i++) {
        int64_t pos = start + step * i + (step >> 1) - 32768;
        pos = pos < 0 ? 0 : pos;
        int p = (int)(pos >> 16), q;
        p = p > size - 1 ? size - 1 : p;
        q = p + 1 > size - 1 ? size - 1 : p + 1;
        out[i].t = (int)(pos >> 8) & 255;
        turn_offsets(t, f, p, col, &out[i].a, &unused);
        turn_offsets(t, f, q, col, &out[i].b, &unused);
        turn_offsets(t, f, out[i].t < 128 ? p : q, col, &unused, &out[i].chroma);
    }
}

int nv12_to_xrgb(const nv12_frame_t *f, uint8_t *dst, int dst_stride, int w, int h,
    int rot, int mirror, int zoom, int pan_x, int pan_y, const uint8_t *tables) {
    turn_t t;
    turn_init(&t, f, rot, mirror);
    // Fill the rectangle: the larger of the two scales, the rest cropped.
    // 16.16 fixed point steps through the turned picture.
    int64_t step_x = ((int64_t)t.tw << 16) / w, step_y = ((int64_t)t.th << 16) / h;
    int64_t step = (step_x < step_y ? step_x : step_y) * 256 / clamp_zoom(zoom);
    int64_t x0 = (((int64_t)t.tw << 16) - step * w) / 2;
    int64_t y0 = (((int64_t)t.th << 16) - step * h) / 2;
    int64_t px = (int64_t)t.tw * pan_x, py = (int64_t)t.th * pan_y;
    x0 += px < -x0 ? -x0 : px > x0 ? x0 : px;
    y0 += py < -y0 ? -y0 : py > y0 ? y0 : py;
    spot_t *col = malloc(sizeof(spot_t) * (size_t)(w + h)), *row = col + w;
    if (col == NULL) {
        return -1;
    }
    find_spots(col, w, &t, f, 1, x0, step);
    find_spots(row, h, &t, f, 0, y0, step);
    for (int i = 0; bu[255] == 0 && i < 256; i++) {
        rv[i] = (int)lrint(1.402 * 65536) * (i - 128);
        gu[i] = (int)lrint(0.344136 * 65536) * (i - 128);
        gv[i] = (int)lrint(0.714136 * 65536) * (i - 128);
        bu[i] = (int)lrint(1.772 * 65536) * (i - 128);
    }
    draw_t d[2];
    d[0] = (draw_t) { f->data, f->data + (size_t)f->stride * f->height, tables, col, row,
                      dst, dst_stride, w, 0, h, t.swap ? 16 : 1 };
    pthread_t other;
    int half = h / 32 * 16, two = 0;
    if (w * h > 100000) {
        d[1] = d[0];
        d[1].j1 = half;
        two = pthread_create(&other, NULL, draw_rows, &d[1]) == 0;
        d[0].j0 = two ? half : 0;
    }
    draw_rows(&d[0]);
    if (two) {
        pthread_join(other, NULL);
    }
    free(col);
    return 0;
}

// --- JPEG ---------------------------------------------------------------

static const uint8_t zigzag[64] = {
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
};

// The standard's example tables (ITU T.81 annex K), in natural order.
static const uint8_t quant_luma[64] = {
    16, 11, 10, 16, 24, 40, 51, 61,
    12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56,
    14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77,
    24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101,
    72, 92, 95, 98, 112, 100, 103, 99,
};
static const uint8_t quant_chroma[64] = {
    17, 18, 24, 47, 99, 99, 99, 99,
    18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99,
    47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
};

static const uint8_t dc_luma_bits[16] = { 0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0 };
static const uint8_t dc_chroma_bits[16] = { 0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0 };
static const uint8_t dc_vals[12] = { 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 };
static const uint8_t ac_luma_bits[16] = { 0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 0x7d };
static const uint8_t ac_luma_vals[162] = {
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
    0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xa1, 0x08, 0x23, 0x42, 0xb1, 0xc1, 0x15, 0x52, 0xd1, 0xf0,
    0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0a, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x25, 0x26, 0x27, 0x28,
    0x29, 0x2a, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
    0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
    0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
    0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5, 0xa6, 0xa7,
    0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3, 0xc4, 0xc5,
    0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda, 0xe1, 0xe2,
    0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
    0xf9, 0xfa,
};
static const uint8_t ac_chroma_bits[16] = { 0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 0x77 };
static const uint8_t ac_chroma_vals[162] = {
    0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21, 0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71,
    0x13, 0x22, 0x32, 0x81, 0x08, 0x14, 0x42, 0x91, 0xa1, 0xb1, 0xc1, 0x09, 0x23, 0x33, 0x52, 0xf0,
    0x15, 0x62, 0x72, 0xd1, 0x0a, 0x16, 0x24, 0x34, 0xe1, 0x25, 0xf1, 0x17, 0x18, 0x19, 0x1a, 0x26,
    0x27, 0x28, 0x29, 0x2a, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
    0x49, 0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
    0x69, 0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87,
    0x88, 0x89, 0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5,
    0xa6, 0xa7, 0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3,
    0xc4, 0xc5, 0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda,
    0xe2, 0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
    0xf9, 0xfa,
};

typedef struct {
    uint16_t code[256];
    uint8_t size[256];
} huff_t;

static void huff_build(huff_t *h, const uint8_t *bits, const uint8_t *vals) {
    memset(h, 0, sizeof(*h));
    unsigned code = 0;
    int k = 0;
    for (int len = 1; len <= 16; len++) {
        for (int i = 0; i < bits[len - 1]; i++) {
            h->code[vals[k]] = (uint16_t)code++;
            h->size[vals[k]] = (uint8_t)len;
            k++;
        }
        code <<= 1;
    }
}

typedef struct {
    FILE *out;
    uint8_t buf[16384];
    size_t n;
    uint64_t acc;   // bits not yet written, in the low `bits` bits
    int bits;
    long total;
    int failed;
} jpeg_out_t;

static void out_flush(jpeg_out_t *o) {
    if (o->n && !o->failed && fwrite(o->buf, 1, o->n, o->out) != o->n) {
        o->failed = 1;
    }
    o->total += (long)o->n;
    o->n = 0;
}

static void out_byte(jpeg_out_t *o, uint8_t b) {
    if (o->n == sizeof(o->buf)) {
        out_flush(o);
    }
    o->buf[o->n++] = b;
}

static void out_bytes(jpeg_out_t *o, const uint8_t *p, size_t n) {
    for (size_t i = 0; i < n; i++) {
        out_byte(o, p[i]);
    }
}

static void out_marker(jpeg_out_t *o, uint8_t marker, unsigned payload) {
    out_byte(o, 0xff);
    out_byte(o, marker);
    out_byte(o, (uint8_t)((payload + 2) >> 8));
    out_byte(o, (uint8_t)(payload + 2));
}

static void out_bits(jpeg_out_t *o, unsigned code, int size) {
    o->acc = (o->acc << size) | (code & ((1u << size) - 1));
    o->bits += size;
    while (o->bits >= 8) {
        uint8_t b = (uint8_t)(o->acc >> (o->bits - 8));
        out_byte(o, b);
        if (b == 0xff) {
            out_byte(o, 0); // a data 0xFF is not a marker
        }
        o->bits -= 8;
    }
}

// dct[u][x] = c(u)/2 * cos((2x+1) u pi / 16): the 8-point DCT as a matrix.
static float dct_m[8][8];

static void dct_init(void) {
    for (int u = 0; u < 8; u++) {
        for (int x = 0; x < 8; x++) {
            dct_m[u][x] = (float)((u == 0 ? sqrt(0.125) : 0.5) * cos((2 * x + 1) * u * M_PI / 16));
        }
    }
}

// 8x8 samples (0..255) -> quantized coefficients in zigzag order.
static void block_encode(const uint8_t *px, const float *recip, int16_t *zz) {
    float tmp[64], out[64];
    for (int y = 0; y < 8; y++) {
        float s[8];
        for (int x = 0; x < 8; x++) {
            s[x] = (float)px[y * 8 + x] - 128.0f;
        }
        for (int u = 0; u < 8; u++) {
            float a = 0;
            for (int x = 0; x < 8; x++) {
                a += dct_m[u][x] * s[x];
            }
            tmp[y * 8 + u] = a;
        }
    }
    for (int u = 0; u < 8; u++) {
        for (int v = 0; v < 8; v++) {
            float a = 0;
            for (int y = 0; y < 8; y++) {
                a += dct_m[v][y] * tmp[y * 8 + u];
            }
            out[v * 8 + u] = a;
        }
    }
    for (int i = 0; i < 64; i++) {
        float q = out[zigzag[i]] * recip[zigzag[i]];
        zz[i] = (int16_t)(q < 0 ? q - 0.5f : q + 0.5f);
    }
}

static int bit_length(int v) {
    int n = 0;
    while (v) {
        n++;
        v >>= 1;
    }
    return n;
}

static void block_write(jpeg_out_t *o, const int16_t *zz, int *last_dc,
    const huff_t *dc, const huff_t *ac) {
    int diff = zz[0] - *last_dc;
    *last_dc = zz[0];
    int mag = diff < 0 ? -diff : diff, n = bit_length(mag);
    out_bits(o, dc->code[n], dc->size[n]);
    if (n) {
        out_bits(o, (unsigned)(diff < 0 ? diff - 1 : diff), n);
    }
    int run = 0;
    for (int i = 1; i < 64; i++) {
        int v = zz[i];
        if (v == 0) {
            run++;
            continue;
        }
        while (run > 15) {
            out_bits(o, ac->code[0xf0], ac->size[0xf0]);
            run -= 16;
        }
        mag = v < 0 ? -v : v;
        n = bit_length(mag);
        int sym = (run << 4) | n;
        out_bits(o, ac->code[sym], ac->size[sym]);
        out_bits(o, (unsigned)(v < 0 ? v - 1 : v), n);
        run = 0;
    }
    if (run) {
        out_bits(o, ac->code[0], ac->size[0]);
    }
}

static void write_dht(jpeg_out_t *o, int id, const uint8_t *bits, const uint8_t *vals, int n) {
    out_marker(o, 0xc4, 17 + (unsigned)n);
    out_byte(o, (uint8_t)id);
    out_bytes(o, bits, 16);
    out_bytes(o, vals, (size_t)n);
}

// The part of the turned picture a zoom keeps: even in size and position, so
// that it starts on a chroma sample.
static void zoom_crop(int size, int zoom, int *start, int *len) {
    int n = (int)((int64_t)size * 256 / clamp_zoom(zoom)) & ~1;
    if (n < 16) {
        n = size < 16 ? size : 16;
    }
    *len = n;
    *start = ((size - n) / 2) & ~1;
}

// The part of the turned picture that a zoom and a shape keep.
static void crop(const turn_t *t, int zoom, int aspect, int *ox, int *oy, int *w, int *h) {
    zoom_crop(t->tw, zoom, ox, w);
    zoom_crop(t->th, zoom, oy, h);
    if (aspect > 0 && (int64_t)*w * 256 > (int64_t)*h * aspect) {
        int n = (int)((int64_t)*h * aspect / 256) & ~1;
        *ox += (*w - n) / 2 & ~1;
        *w = n;
    } else if (aspect > 0) {
        int n = (int)((int64_t)*w * 256 / aspect) & ~1;
        n = n > *h ? *h : n;
        *oy += (*h - n) / 2 & ~1;
        *h = n;
    }
}

int nv12_turn(const nv12_frame_t *f, int rot, int mirror, int zoom, int aspect, int unit,
    uint8_t *dst, int stride, int *width, int *height) {
    turn_t t;
    turn_init(&t, f, rot, mirror);
    int w, h, ox, oy;
    crop(&t, zoom, aspect, &ox, &oy, &w, &h);
    ox += w % unit / 2 & ~1;
    oy += h % unit / 2 & ~1;
    w -= w % unit;
    h -= h % unit;
    *width = w;
    *height = h;
    if (w <= 0 || h <= 0 || f->full_chroma) {
        errno = EINVAL;
        return -1;
    }
    if (dst == NULL) {
        return 0;
    }
    int *at = malloc(sizeof(int) * 2 * (size_t)w);
    uint8_t *band = malloc(16 * (size_t)w);
    if (at == NULL || band == NULL) {
        free(at);
        free(band);
        errno = ENOMEM;
        return -1;
    }
    for (int x = 0; x < w; x++) {
        turn_offsets(&t, f, ox + x, 1, &at[2 * x], &at[2 * x + 1]);
    }
    // In squares of 16, as a turned row runs down the frame's memory; and by
    // way of `band`, as dst may be memory that is slow but for whole rows.
    for (int chroma = 0; chroma < 2; chroma++) {
        const uint8_t *src = f->data + (chroma ? (size_t)f->stride * f->height : 0);
        uint8_t *out = dst + (chroma ? (size_t)stride * h : 0);
        int rows = chroma ? h / 2 : h;
        for (int y0 = 0; y0 < rows; y0 += 16) {
            int n = rows - y0 < 16 ? rows - y0 : 16;
            const uint8_t *r[16];
            for (int y = 0; y < n; y++) {
                int l, c;
                turn_offsets(&t, f, oy + (y0 + y) * (1 + chroma), 0, &l, &c);
                r[y] = src + (chroma ? c : l);
            }
            for (int x0 = 0; x0 < w; x0 += 16) {
                int x1 = x0 + 16 < w ? x0 + 16 : w;
                for (int y = 0; y < n; y++) {
                    uint8_t *o = band + (size_t)y * w;
                    if (chroma) {
                        for (int x = x0; x + 1 < x1; x += 2) {
                            const uint8_t *c = r[y] + at[2 * x + 1];
                            o[x] = c[0];
                            o[x + 1] = c[1];
                        }
                    } else {
                        for (int x = x0; x < x1; x++) {
                            o[x] = r[y][at[2 * x]];
                        }
                    }
                }
            }
            for (int y = 0; y < n; y++) {
                memcpy(out + (size_t)(y0 + y) * stride, band + (size_t)y * w, (size_t)w);
            }
        }
    }
    free(at);
    free(band);
    return 0;
}

long nv12_write_jpeg(const nv12_frame_t *f, FILE *out, int quality, int rot, int mirror,
    int zoom, int aspect, const uint8_t *exif, size_t exif_len) {
    turn_t t;
    turn_init(&t, f, rot, mirror);
    int w, h, ox, oy;
    crop(&t, zoom, aspect, &ox, &oy, &w, &h);
    if (w <= 0 || h <= 0 || w > 65535 || h > 65535 || f->full_chroma || (exif && exif_len > 65533)) {
        errno = EINVAL;
        return -1;
    }
    jpeg_out_t *o = calloc(1, sizeof(*o));
    // per turned column and row: offsets into the luma and chroma planes
    int *col = malloc(sizeof(int) * 2 * (size_t)(w + h));
    if (o == NULL || col == NULL) {
        free(o);
        free(col);
        errno = ENOMEM;
        return -1;
    }
    int *row = col + 2 * w;
    for (int i = 0; i < w; i++) {
        turn_offsets(&t, f, ox + i, 1, &col[2 * i], &col[2 * i + 1]);
    }
    for (int j = 0; j < h; j++) {
        turn_offsets(&t, f, oy + j, 0, &row[2 * j], &row[2 * j + 1]);
    }
    o->out = out;
    dct_init();

    // libjpeg's quality scale
    quality = quality < 1 ? 1 : quality > 100 ? 100 : quality;
    int scale = quality < 50 ? 5000 / quality : 200 - quality * 2;
    uint8_t q[2][64];
    float recip[2][64];
    for (int i = 0; i < 64; i++) {
        int a = (quant_luma[i] * scale + 50) / 100, b = (quant_chroma[i] * scale + 50) / 100;
        q[0][i] = (uint8_t)(a < 1 ? 1 : a > 255 ? 255 : a);
        q[1][i] = (uint8_t)(b < 1 ? 1 : b > 255 ? 255 : b);
        recip[0][i] = 1.0f / q[0][i];
        recip[1][i] = 1.0f / q[1][i];
    }
    huff_t dc_l, dc_c, ac_l, ac_c;
    huff_build(&dc_l, dc_luma_bits, dc_vals);
    huff_build(&dc_c, dc_chroma_bits, dc_vals);
    huff_build(&ac_l, ac_luma_bits, ac_luma_vals);
    huff_build(&ac_c, ac_chroma_bits, ac_chroma_vals);

    out_byte(o, 0xff);
    out_byte(o, 0xd8);
    static const uint8_t jfif[] = { 'J', 'F', 'I', 'F', 0, 1, 1, 0, 0, 1, 0, 1, 0, 0 };
    out_marker(o, 0xe0, sizeof(jfif));
    out_bytes(o, jfif, sizeof(jfif));
    if (exif != NULL && exif_len) {
        out_marker(o, 0xe1, (unsigned)exif_len);
        out_bytes(o, exif, exif_len);
    }
    for (int k = 0; k < 2; k++) {
        out_marker(o, 0xdb, 65);
        out_byte(o, (uint8_t)k);
        for (int i = 0; i < 64; i++) {
            out_byte(o, q[k][zigzag[i]]);
        }
    }
    out_marker(o, 0xc0, 15);
    const uint8_t sof[] = {
        8, (uint8_t)(h >> 8), (uint8_t)h, (uint8_t)(w >> 8), (uint8_t)w, 3,
        1, 0x22, 0,  // Y: 2x2 samples per chroma sample
        2, 0x11, 1,  // Cb
        3, 0x11, 1,  // Cr
    };
    out_bytes(o, sof, sizeof(sof));
    write_dht(o, 0x00, dc_luma_bits, dc_vals, 12);
    write_dht(o, 0x10, ac_luma_bits, ac_luma_vals, 162);
    write_dht(o, 0x01, dc_chroma_bits, dc_vals, 12);
    write_dht(o, 0x11, ac_chroma_bits, ac_chroma_vals, 162);
    out_marker(o, 0xda, 10);
    static const uint8_t sos[] = { 3, 1, 0x00, 2, 0x11, 3, 0x11, 0, 63, 0 };
    out_bytes(o, sos, sizeof(sos));

    const uint8_t *luma = f->data;
    const uint8_t *chroma = f->data + (size_t)f->stride * f->height;
    int dc[3] = { 0, 0, 0 };
    uint8_t px[64], pv[64];
    int16_t zz[64];
    for (int my = 0; my < h; my += 16) {
        for (int mx = 0; mx < w; mx += 16) {
            for (int b = 0; b < 4; b++) {
                int bx = mx + (b & 1) * 8, by = my + (b >> 1) * 8;
                for (int y = 0; y < 8; y++) {
                    int ty = by + y < h ? by + y : h - 1;
                    const uint8_t *r = luma + row[2 * ty];
                    for (int x = 0; x < 8; x++) {
                        int tx = bx + x < w ? bx + x : w - 1;
                        px[y * 8 + x] = r[col[2 * tx]];
                    }
                }
                block_encode(px, recip[0], zz);
                block_write(o, zz, &dc[0], &dc_l, &ac_l);
            }
            // one chroma sample per 2x2 luma: the frame's own, as a turn by
            // 90 degrees maps its 2x2 squares onto the turned picture's
            for (int y = 0; y < 8; y++) {
                int ty = my + 2 * y < h ? my + 2 * y : h - 1;
                const uint8_t *r = chroma + row[2 * ty + 1];
                for (int x = 0; x < 8; x++) {
                    int tx = mx + 2 * x < w ? mx + 2 * x : w - 1;
                    const uint8_t *c = r + col[2 * tx + 1];
                    px[y * 8 + x] = c[0];
                    pv[y * 8 + x] = c[1];
                }
            }
            block_encode(px, recip[1], zz);
            block_write(o, zz, &dc[1], &dc_c, &ac_c);
            block_encode(pv, recip[1], zz);
            block_write(o, zz, &dc[2], &dc_c, &ac_c);
        }
    }
    if (o->bits) {
        out_bits(o, 0x7f, 8 - o->bits); // pad the last byte with ones
    }
    out_byte(o, 0xff);
    out_byte(o, 0xd9);
    out_flush(o);
    long total = o->failed ? -1 : o->total;
    if (o->failed) {
        errno = EIO;
    }
    free(col);
    free(o);
    return total;
}
