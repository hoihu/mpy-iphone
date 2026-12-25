// fbdev: fast drawing on a Linux framebuffer (/dev/fb0) for MicroPython's unix port.
//
// All drawing goes to an off-screen back buffer in the framebuffer's own pixel
// format; show() brings only the rectangle that changed since the last show()
// to the screen. Colours are 0xRRGGBB integers. Text uses MicroPython's 8x8
// font, scaled by an integer factor. How a picture gets to the glass without
// tearing: pages.c.
//
//   import fbdev
//   fb = fbdev.FB()                     # /dev/fb0
//   fb = fbdev.FB(None, 750, 1334)      # off-screen only (tests, previews)
//   fb.fill(0x000000)
//   fb.rect(10, 10, 100, 50, 0xff0000)
//   fb.frame(10, 10, 100, 50, 0xffffff, 2)
//   x_end = fb.text("hello", 10, 80, 0xffffff, 4)
//   fb.show()
//   fb.save_ppm("/run/screen.ppm")
//
// Shapes for games and effects (alpha 0..255, 255 = opaque; default 255):
//   fb.tri(x0, y0, x1, y1, x2, y2, color, alpha)
//   fb.quad(x0, y0, x1, y1, x2, y2, x3, y3, color, alpha)   # convex
//   fb.line(x0, y0, x1, y1, color, width=1, alpha)
//   fb.disc(cx, cy, r, color, alpha)         # filled circle
//   fb.ring(cx, cy, r, thickness, color, alpha)
//   fb.glow(cx, cy, r, color, strength=255)  # additive soft radial light
//   fb.blend(x, y, w, h, color, alpha)       # translucent rectangle
//   fb.blit(src, dx, dy, mode=0, sx, sy, w, h)  # mode 0 copy, 1 skip black,
//                                               # 2 add (light), sub-rect
//   fb.sblit(src, dx, dy, dw, dh, mode=1, clip_y)  # scaled (nearest) blit,
//                                                   # mirrored if dw/dh < 0
//
// An FB is also a buffer over its back buffer's pixels (fb.stride bytes per
// row), so @micropython.viper code can draw with ptr32(fb). Such writes are not
// tracked: on the screen FB, call fb.dirty(x, y, w, h) or show(True) after them.
//
// For the racer (racer.c): fb.road(...) paints a pseudo-3D road and
// fb.precip(...) rain or snow; fb.mesh(...) draws a flat-shaded 3D model
// (mesh.c). See there.

#include <errno.h>
#include <math.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <linux/fb.h>

#include "py/runtime.h"
#include "py/mperrno.h"
#include "extmod/font_petme128_8x8.h"
#include "fonts_data.h"
#ifdef FBDEV_TEST_SCREEN
#include FBDEV_TEST_SCREEN      // a made-up screen: tools/test-pages.sh
#endif

typedef struct _flipper_t flipper_t;    // pages.c

typedef struct _fbdev_obj_t {
    mp_obj_base_t base;
    int fd;
    uint8_t *map;          // mmap of the framebuffer, NULL when off-screen
    size_t map_len;
    uint8_t *screen;       // first pixel of the first page inside map
    uint8_t *back;         // back buffer, same layout as the screen
    int width, height, bpp, stride;
    uint8_t roff, goff, boff, aoff, rlen, glen, blen, alen;
    int dx0, dy0, dx1, dy1; // dirty rectangle, empty when dx1 <= dx0
    // The screen's pages (pages.c)
    int front;             // the page on the glass, or on its way there
    flipper_t *flip;       // NULL: there is one page only, show() copies into it
    uint8_t *aside;        // begin(): the back buffer, while drawing goes into the hidden page
    int px0, py0, px1, py1; // where the hidden page is behind the back buffer
    int nosync;            // the driver cannot wait for the refresh
    double shown;          // when show() last copied
} fbdev_obj_t;

static const mp_obj_type_t fbdev_type;

static fbdev_obj_t *get_fb(mp_obj_t self_in) {
    fbdev_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->back == NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("framebuffer closed"));
    }
    return self;
}

static uint32_t pack(const fbdev_obj_t *s, mp_int_t rgb) {
    uint32_t r = (rgb >> 16) & 0xff, g = (rgb >> 8) & 0xff, b = rgb & 0xff;
    uint32_t px = ((r >> (8 - s->rlen)) << s->roff)
        | ((g >> (8 - s->glen)) << s->goff)
        | ((b >> (8 - s->blen)) << s->boff);
    if (s->alen) {
        px |= ((1u << s->alen) - 1) << s->aoff;
    }
    return px;
}

static void mark(fbdev_obj_t *s, int x0, int y0, int x1, int y1) {
    if (s->dx1 <= s->dx0) {
        s->dx0 = x0; s->dy0 = y0; s->dx1 = x1; s->dy1 = y1;
        return;
    }
    if (x0 < s->dx0) s->dx0 = x0;
    if (y0 < s->dy0) s->dy0 = y0;
    if (x1 > s->dx1) s->dx1 = x1;
    if (y1 > s->dy1) s->dy1 = y1;
}

// Fill a rectangle of the back buffer with a packed pixel; clips to the screen.
static void fill_rect(fbdev_obj_t *s, int x, int y, int w, int h, uint32_t px) {
    int x0 = x < 0 ? 0 : x, y0 = y < 0 ? 0 : y;
    int x1 = x + w > s->width ? s->width : x + w;
    int y1 = y + h > s->height ? s->height : y + h;
    if (x1 <= x0 || y1 <= y0) {
        return;
    }
    if (s->bpp == 32) {
        // The rows are copied from one on the stack: the buffer may be a page
        // of the screen (begin()), which is slow to read.
        uint32_t row[256];
        int n = x1 - x0 < 256 ? x1 - x0 : 256;
        for (int i = 0; i < n; i++) {
            row[i] = px;
        }
        for (int yy = y0; yy < y1; yy++) {
            uint32_t *d = (uint32_t *)(s->back + (size_t)yy * s->stride);
            for (int x = x0; x < x1; x += n) {
                memcpy(d + x, row, (size_t)(x1 - x < n ? x1 - x : n) * 4);
            }
        }
    } else {
        uint16_t *first = (uint16_t *)(s->back + (size_t)y0 * s->stride) + x0;
        for (int i = 0; i < x1 - x0; i++) {
            first[i] = (uint16_t)px;
        }
        for (int yy = y0 + 1; yy < y1; yy++) {
            memcpy(s->back + (size_t)yy * s->stride + x0 * 2, first, (size_t)(x1 - x0) * 2);
        }
    }
    mark(s, x0, y0, x1, y1);
}

static float argf(mp_obj_t o) {
    return (float)mp_obj_get_float(o);
}

static inline uint32_t *row32(fbdev_obj_t *s, int y) {
    return (uint32_t *)(s->back + (size_t)y * s->stride);
}

// Add two pixels byte by byte, each byte saturating at 255 (no carries
// from one channel into the next).
static inline uint32_t add_sat(uint32_t a, uint32_t b) {
    uint32_t t = (a & 0x7f7f7f7fu) + (b & 0x7f7f7f7fu);
    uint32_t sum = t ^ ((a ^ b) & 0x80808080u);
    uint32_t over = ((a & b) | ((a | b) & ~sum)) & 0x80808080u;
    return sum | ((over >> 7) * 0xffu);
}

static inline uint32_t mix8(uint32_t d, uint32_t sa, uint32_t ia) {
    // (d * ia + sa) / 255, with sa = source * alpha
    uint32_t v = d * ia + sa + 128;
    return (v + (v >> 8)) >> 8;
}

// One horizontal run [x0, x1) of row y; alpha < 255 blends (32 bpp only).
static void span(fbdev_obj_t *s, int y, int x0, int x1, uint32_t px, mp_int_t rgb, int alpha) {
    if (y < 0 || y >= s->height || alpha <= 0) {
        return;
    }
    if (x0 < 0) x0 = 0;
    if (x1 > s->width) x1 = s->width;
    if (x1 <= x0) {
        return;
    }
    if (s->bpp != 32) {
        uint16_t *p = (uint16_t *)(s->back + (size_t)y * s->stride);
        for (int x = x0; x < x1; x++) p[x] = (uint16_t)px;
        return;
    }
    uint32_t *p = row32(s, y);
    if (alpha >= 255) {
        for (int x = x0; x < x1; x++) p[x] = px;
        return;
    }
    uint32_t a = (uint32_t)alpha, ia = 255 - a;
    uint32_t amask = s->alen ? (((1u << s->alen) - 1) << s->aoff) : 0;
    if (s->roff == 16 && s->goff == 8 && s->boff == 0) {
        // XRGB: red and blue blended together in one multiply, green in
        // another (out of 256 rather than 255: at most one step darker)
        uint32_t a1 = a + (a >> 7), ia1 = 256 - a1;
        uint32_t srb = ((uint32_t)rgb & 0xff00ff) * a1, sg2 = ((uint32_t)rgb & 0x00ff00) * a1;
        for (int x = x0; x < x1; x++) {
            uint32_t d = p[x];
            uint32_t rb = ((d & 0xff00ff) * ia1 + srb) >> 8;
            uint32_t g = ((d & 0x00ff00) * ia1 + sg2) >> 8;
            p[x] = (rb & 0xff00ff) | (g & 0x00ff00) | amask;
        }
        return;
    }
    uint32_t sr = ((rgb >> 16) & 0xff) * a, sg = ((rgb >> 8) & 0xff) * a, sb = (rgb & 0xff) * a;
    for (int x = x0; x < x1; x++) {
        uint32_t d = p[x];
        p[x] = (mix8((d >> s->roff) & 0xff, sr, ia) << s->roff)
            | (mix8((d >> s->goff) & 0xff, sg, ia) << s->goff)
            | (mix8((d >> s->boff) & 0xff, sb, ia) << s->boff) | amask;
    }
}

static void mark_clipped(fbdev_obj_t *s, int x0, int y0, int x1, int y1) {
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > s->width) x1 = s->width;
    if (y1 > s->height) y1 = s->height;
    if (x1 > x0 && y1 > y0) {
        mark(s, x0, y0, x1, y1);
    }
}

static int opt_alpha(size_t n_args, const mp_obj_t *args, size_t idx) {
    if (n_args <= idx) return 255;
    mp_int_t a = mp_obj_get_int(args[idx]);
    return a < 0 ? 0 : (a > 255 ? 255 : (int)a);
}

// Filled triangle: half-open spans sampled at pixel centres, so triangles
// sharing an edge neither overlap nor leave gaps.
static void fill_tri(fbdev_obj_t *s, float x0, float y0, float x1, float y1, float x2, float y2,
    uint32_t px, mp_int_t rgb, int alpha) {
    float t;
    if (y1 < y0) { t = x0; x0 = x1; x1 = t; t = y0; y0 = y1; y1 = t; }
    if (y2 < y0) { t = x0; x0 = x2; x2 = t; t = y0; y0 = y2; y2 = t; }
    if (y2 < y1) { t = x1; x1 = x2; x2 = t; t = y1; y1 = y2; y2 = t; }
    if (y2 - y0 < 1e-6f) {
        return;
    }
    int ys = (int)ceilf(y0 - 0.5f), ye = (int)ceilf(y2 - 0.5f);
    if (ys < 0) ys = 0;
    if (ye > s->height) ye = s->height;
    float k02 = (x2 - x0) / (y2 - y0);
    float k01 = y1 - y0 > 1e-6f ? (x1 - x0) / (y1 - y0) : 0.0f;
    float k12 = y2 - y1 > 1e-6f ? (x2 - x1) / (y2 - y1) : 0.0f;
    int minx = s->width, maxx = -1;
    for (int y = ys; y < ye; y++) {
        float fy = (float)y + 0.5f;
        float xa = x0 + k02 * (fy - y0);
        float xb = fy < y1 ? x0 + k01 * (fy - y0) : x1 + k12 * (fy - y1);
        if (xa > xb) { t = xa; xa = xb; xb = t; }
        int a = (int)ceilf(xa - 0.5f), b = (int)ceilf(xb - 0.5f);
        span(s, y, a, b, px, rgb, alpha);
        if (a < minx) minx = a;
        if (b > maxx) maxx = b;
    }
    if (maxx > minx) {
        mark_clipped(s, minx, ys, maxx, ye);
    }
}

// Filled circle of radius r (pixel centres within r of the centre).
static void fill_disc(fbdev_obj_t *s, float cx, float cy, float r, uint32_t px, mp_int_t rgb, int alpha) {
    if (r <= 0) {
        return;
    }
    int ys = (int)ceilf(cy - r - 0.5f), ye = (int)ceilf(cy + r - 0.5f);
    for (int y = ys; y < ye; y++) {
        float dy = (float)y + 0.5f - cy;
        float h2 = r * r - dy * dy;
        if (h2 <= 0) continue;
        float hw = sqrtf(h2);
        span(s, y, (int)ceilf(cx - hw - 0.5f), (int)ceilf(cx + hw - 0.5f), px, rgb, alpha);
    }
    mark_clipped(s, (int)(cx - r) - 1, ys, (int)(cx + r) + 2, ye);
}

// begin(), show(), wait(), lend()
#include "pages.c"

// FB(path="/dev/fb0") or FB(None, width, height): an off-screen XRGB8888 buffer.
static mp_obj_t fbdev_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 0, 3, false);
    // With a finaliser: a buffer nobody refers to any more is freed by the
    // garbage collector (its pixels are outside MicroPython's heap).
    fbdev_obj_t *s = mp_obj_malloc_with_finaliser(fbdev_obj_t, type);
    s->fd = -1;
    s->map = NULL;
    s->screen = NULL;
    s->back = NULL;
    s->dx0 = s->dy0 = s->dx1 = s->dy1 = 0;
    s->px0 = s->py0 = s->px1 = s->py1 = 0;
    s->front = 0;
    s->flip = NULL;
    s->aside = NULL;
    s->nosync = 0;
    s->shown = 0;
    if (n_args >= 1 && args[0] == mp_const_none) {
        if (n_args != 3) {
            mp_raise_TypeError(MP_ERROR_TEXT("FB(None, width, height)"));
        }
        s->width = mp_obj_get_int(args[1]);
        s->height = mp_obj_get_int(args[2]);
        if (s->width <= 0 || s->height <= 0) {
            mp_raise_ValueError(MP_ERROR_TEXT("bad size"));
        }
        s->bpp = 32;
        s->stride = s->width * 4;
        s->roff = 16; s->goff = 8; s->boff = 0; s->aoff = 24;
        s->rlen = s->glen = s->blen = 8; s->alen = 0;
        s->back = calloc((size_t)s->stride, (size_t)s->height);
        if (s->back == NULL) {
            mp_raise_OSError(MP_ENOMEM);
        }
        return MP_OBJ_FROM_PTR(s);
    }

    const char *path = n_args >= 1 ? mp_obj_str_get_str(args[0]) : "/dev/fb0";
    int fd = open(path, O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        mp_raise_OSError(errno);
    }
    struct fb_var_screeninfo var;
    struct fb_fix_screeninfo fix;
    if (ioctl(fd, FBIOGET_VSCREENINFO, &var) < 0 || ioctl(fd, FBIOGET_FSCREENINFO, &fix) < 0) {
        int e = errno;
        close(fd);
        mp_raise_OSError(e);
    }
    if (var.bits_per_pixel != 32 && var.bits_per_pixel != 16) {
        close(fd);
        mp_raise_msg_varg(&mp_type_OSError, MP_ERROR_TEXT("unsupported %d bpp"), (int)var.bits_per_pixel);
    }
    s->fd = fd;
    s->width = var.xres;
    s->height = var.yres;
    s->bpp = var.bits_per_pixel;
    s->stride = fix.line_length;
    s->roff = var.red.offset; s->rlen = var.red.length > 8 ? 8 : var.red.length;
    s->goff = var.green.offset; s->glen = var.green.length > 8 ? 8 : var.green.length;
    s->boff = var.blue.offset; s->blen = var.blue.length > 8 ? 8 : var.blue.length;
    s->aoff = var.transp.offset; s->alen = var.transp.length > 8 ? 8 : var.transp.length;
    size_t offset = (size_t)var.yoffset * s->stride + (size_t)var.xoffset * (s->bpp / 8);
    s->map_len = fix.smem_len ? fix.smem_len : offset + (size_t)s->stride * s->height;
    uint8_t *map = mmap(NULL, s->map_len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (map == MAP_FAILED) {
        int e = errno;
        close(fd);
        s->fd = -1;
        mp_raise_OSError(e);
    }
    s->map = map;
    s->screen = map + offset;
    s->back = malloc((size_t)s->stride * s->height);
    if (s->back == NULL) {
        munmap(map, s->map_len);
        close(fd);
        s->fd = -1;
        mp_raise_OSError(MP_ENOMEM);
    }
    pages_open(s, &var, &fix);
    // Start from what is on the screen, so a partial show() never wipes the rest.
    memcpy(s->back, page(s, s->front), (size_t)s->stride * s->height);
    return MP_OBJ_FROM_PTR(s);
}

// fill(color)
static mp_obj_t fbdev_fill(mp_obj_t self_in, mp_obj_t color) {
    fbdev_obj_t *s = get_fb(self_in);
    fill_rect(s, 0, 0, s->width, s->height, pack(s, mp_obj_get_int(color)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(fbdev_fill_obj, fbdev_fill);

// rect(x, y, w, h, color): filled
static mp_obj_t fbdev_rect(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    fill_rect(s, mp_obj_get_int(args[1]), mp_obj_get_int(args[2]),
        mp_obj_get_int(args[3]), mp_obj_get_int(args[4]), pack(s, mp_obj_get_int(args[5])));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_rect_obj, 6, 6, fbdev_rect);

// frame(x, y, w, h, color, thickness=1): outline
static mp_obj_t fbdev_frame(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    int x = mp_obj_get_int(args[1]), y = mp_obj_get_int(args[2]);
    int w = mp_obj_get_int(args[3]), h = mp_obj_get_int(args[4]);
    uint32_t px = pack(s, mp_obj_get_int(args[5]));
    int t = n_args > 6 ? mp_obj_get_int(args[6]) : 1;
    fill_rect(s, x, y, w, t, px);
    fill_rect(s, x, y + h - t, w, t, px);
    fill_rect(s, x, y, t, h, px);
    fill_rect(s, x + w - t, y, t, h, px);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_frame_obj, 6, 7, fbdev_frame);

static inline void blend_px32(const fbdev_obj_t *s, uint32_t *dst, uint32_t sr, uint32_t sg, uint32_t sb, uint32_t a) {
    if (a == 0) return;
    if (a >= 15) {
        uint32_t px = (sr << s->roff) | (sg << s->goff) | (sb << s->boff);
        if (s->alen) px |= ((1u << s->alen) - 1) << s->aoff;
        *dst = px;
        return;
    }
    uint32_t d = *dst;
    uint32_t dr = (d >> s->roff) & 0xff;
    uint32_t dg = (d >> s->goff) & 0xff;
    uint32_t db = (d >> s->boff) & 0xff;
    uint32_t inv = 15 - a;
    uint32_t or_ = (dr * inv + sr * a + 7) / 15;
    uint32_t og = (dg * inv + sg * a + 7) / 15;
    uint32_t ob = (db * inv + sb * a + 7) / 15;
    uint32_t px = (or_ << s->roff) | (og << s->goff) | (ob << s->boff);
    if (s->alen) px |= ((1u << s->alen) - 1) << s->aoff;
    *dst = px;
}

static const fb_font_t *resolve_font(mp_obj_t obj) {
    if (obj == mp_const_none) return NULL;
    if (mp_obj_is_int(obj)) {
        mp_int_t idx = mp_obj_get_int(obj);
        if (idx <= 0) return NULL;
        if (idx > FB_FONT_COUNT) mp_raise_ValueError(MP_ERROR_TEXT("bad font id"));
        return &fb_fonts[idx - 1];
    }
    if (mp_obj_is_str(obj)) {
        const char *name = mp_obj_str_get_str(obj);
        if (strcmp(name, "pixel") == 0) return NULL;
        for (int i = 0; i < FB_FONT_COUNT; i++) {
            if (strcmp(name, fb_fonts[i].name) == 0) return &fb_fonts[i];
        }
        mp_raise_ValueError(MP_ERROR_TEXT("unknown font"));
    }
    mp_raise_TypeError(MP_ERROR_TEXT("font must be int or str"));
}

static const fb_glyph_t *find_glyph(const fb_font_t *f, uint8_t c) {
    int lo = 0, hi = f->count - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        uint8_t mc = f->glyphs[mid].code;
        if (mc == c) return &f->glyphs[mid];
        if (mc < c) lo = mid + 1;
        else hi = mid - 1;
    }
    return NULL;
}

// rrect(x, y, w, h, r, color): filled rounded rectangle with anti-aliased corners
static mp_obj_t fbdev_rrect(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    int x = mp_obj_get_int(args[1]), y = mp_obj_get_int(args[2]);
    int w = mp_obj_get_int(args[3]), h = mp_obj_get_int(args[4]);
    int r = mp_obj_get_int(args[5]);
    mp_int_t rgb = mp_obj_get_int(args[6]);
    if (w <= 0 || h <= 0) return mp_const_none;
    if (r < 0) r = 0;
    if (r * 2 > w) r = w / 2;
    if (r * 2 > h) r = h / 2;
    uint32_t px = pack(s, rgb);
    if (r == 0 || s->bpp != 32) {
        fill_rect(s, x, y, w, h, px);
        return mp_const_none;
    }
    // Center solid band + top/bottom inner bands
    fill_rect(s, x, y + r, w, h - 2 * r, px);
    fill_rect(s, x + r, y, w - 2 * r, r, px);
    fill_rect(s, x + r, y + h - r, w - 2 * r, r, px);
    uint32_t sr = (rgb >> 16) & 0xff, sg = (rgb >> 8) & 0xff, sb = rgb & 0xff;
    int r2 = r * r;
    int r_in2 = (r - 1) * (r - 1);
    int span = r2 - r_in2;
    if (span < 1) span = 1;
    for (int dy = 0; dy < r; dy++) {
        int cy = r - 1 - dy;
        for (int dx = 0; dx < r; dx++) {
            int cx = r - 1 - dx;
            int d2 = cx * cx + cy * cy;
            if (d2 >= r2) continue;
            uint32_t a = (d2 <= r_in2) ? 15 : (uint32_t)((r2 - d2) * 15 / span);
            int pts[4][2] = {
                {x + dx, y + dy},
                {x + w - 1 - dx, y + dy},
                {x + dx, y + h - 1 - dy},
                {x + w - 1 - dx, y + h - 1 - dy},
            };
            for (int k = 0; k < 4; k++) {
                int px_x = pts[k][0], px_y = pts[k][1];
                if (px_x >= 0 && px_x < s->width && px_y >= 0 && px_y < s->height) {
                    uint32_t *dst = (uint32_t *)(s->back + (size_t)px_y * s->stride) + px_x;
                    blend_px32(s, dst, sr, sg, sb, a);
                }
            }
        }
    }
    int x0 = x < 0 ? 0 : x, y0 = y < 0 ? 0 : y;
    int x1 = x + w > s->width ? s->width : x + w;
    int y1 = y + h > s->height ? s->height : y + h;
    if (x1 > x0 && y1 > y0) mark(s, x0, y0, x1, y1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_rrect_obj, 7, 7, fbdev_rrect);

// gradient(x, y, w, h, c0, c1): smooth vertical RGB gradient
static mp_obj_t fbdev_gradient(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    int x = mp_obj_get_int(args[1]), y = mp_obj_get_int(args[2]);
    int w = mp_obj_get_int(args[3]), h = mp_obj_get_int(args[4]);
    mp_int_t c0 = mp_obj_get_int(args[5]), c1 = mp_obj_get_int(args[6]);
    if (w <= 0 || h <= 0) return mp_const_none;
    int r0 = (c0 >> 16) & 0xff, g0 = (c0 >> 8) & 0xff, b0 = c0 & 0xff;
    int r1 = (c1 >> 16) & 0xff, g1 = (c1 >> 8) & 0xff, b1 = c1 & 0xff;
    int denom = h > 1 ? h - 1 : 1;
    for (int row = 0; row < h; row++) {
        int r = r0 + (r1 - r0) * row / denom;
        int g = g0 + (g1 - g0) * row / denom;
        int b = b0 + (b1 - b0) * row / denom;
        fill_rect(s, x, y + row, w, 1, pack(s, (r << 16) | (g << 8) | b));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_gradient_obj, 7, 7, fbdev_gradient);

// measure(s, font=0, scale=1) -> (w, h)
static mp_obj_t fbdev_measure(size_t n_args, const mp_obj_t *args) {
    size_t len;
    const char *str = mp_obj_str_get_data(args[1], &len);
    const fb_font_t *ft = n_args > 2 ? resolve_font(args[2]) : NULL;
    int scale = n_args > 3 ? mp_obj_get_int(args[3]) : 1;
    if (scale < 1) scale = 1;
    int w = 0, h = 0;
    if (ft == NULL) {
        for (size_t i = 0; i < len; i++) {
            if (((uint8_t)str[i] & 0xc0) != 0x80) w += 8 * scale;
        }
        h = 8 * scale;
    } else {
        for (size_t i = 0; i < len; i++) {
            uint8_t c = (uint8_t)str[i];
            if ((c & 0xc0) == 0x80) continue;
            const fb_glyph_t *g = find_glyph(ft, c);
            if (g) w += g->adv;
        }
        h = ft->height;
    }
    mp_obj_t tup[2] = { mp_obj_new_int(w), mp_obj_new_int(h) };
    return mp_obj_new_tuple(2, tup);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_measure_obj, 2, 4, fbdev_measure);

// text(s, x, y, color, scale=1, bg=None, font=0) -> x after the last character.
// font=0/"pixel": 8x8 bitmap scaled by `scale`.
// font=1..4 or "sans"/"sans_lg"/"mono"/"clock": anti-aliased alpha-blended font.
static mp_obj_t fbdev_text(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    size_t len;
    const char *str = mp_obj_str_get_data(args[1], &len);
    int x = mp_obj_get_int(args[2]), y = mp_obj_get_int(args[3]);
    mp_int_t rgb = mp_obj_get_int(args[4]);
    uint32_t fg = pack(s, rgb);
    int scale = n_args > 5 ? mp_obj_get_int(args[5]) : 1;
    if (scale < 1) {
        scale = 1;
    }
    bool has_bg = n_args > 6 && args[6] != mp_const_none;
    uint32_t bg = has_bg ? pack(s, mp_obj_get_int(args[6])) : 0;
    const fb_font_t *ft = n_args > 7 ? resolve_font(args[7]) : NULL;

    if (ft != NULL && s->bpp == 32) {
        int total_w = 0;
        for (size_t i = 0; i < len; i++) {
            uint8_t c = (uint8_t)str[i];
            if ((c & 0xc0) == 0x80) continue;
            const fb_glyph_t *g = find_glyph(ft, c);
            if (g) total_w += g->adv;
        }
        if (has_bg && total_w > 0) {
            fill_rect(s, x, y, total_w, ft->height, bg);
        }
        uint32_t sr = (rgb >> 16) & 0xff, sg = (rgb >> 8) & 0xff, sb = rgb & 0xff;
        int pen_x = x;
        int min_x = s->width, min_y = s->height, max_x = 0, max_y = 0;
        for (size_t i = 0; i < len; i++) {
            uint8_t c = (uint8_t)str[i];
            if ((c & 0xc0) == 0x80) continue;
            const fb_glyph_t *g = find_glyph(ft, c);
            if (!g) continue;
            if (g->w > 0 && g->h > 0) {
                int gx0 = pen_x + g->xoff;
                int gy0 = y + g->yoff;
                const uint8_t *bmp = ft->bitmap + g->offset;
                int pix = 0;
                for (int row = 0; row < g->h; row++) {
                    int py = gy0 + row;
                    if (py < 0 || py >= s->height) {
                        pix += g->w;
                        continue;
                    }
                    uint32_t *line = (uint32_t *)(s->back + (size_t)py * s->stride);
                    for (int col = 0; col < g->w; col++, pix++) {
                        int px = gx0 + col;
                        if (px < 0 || px >= s->width) continue;
                        uint8_t byte = bmp[pix >> 1];
                        uint32_t a = (pix & 1) ? (byte & 0x0f) : (byte >> 4);
                        if (a) {
                            blend_px32(s, &line[px], sr, sg, sb, a);
                            if (px < min_x) min_x = px;
                            if (py < min_y) min_y = py;
                            if (px + 1 > max_x) max_x = px + 1;
                            if (py + 1 > max_y) max_y = py + 1;
                        }
                    }
                }
            }
            pen_x += g->adv;
        }
        if (max_x > min_x && max_y > min_y) mark(s, min_x, min_y, max_x, max_y);
        return mp_obj_new_int(pen_x);
    }

    if (has_bg) {
        // one fill for the whole run is much cheaper than per-pixel background
        size_t chars = 0;
        for (size_t i = 0; i < len; i++) {
            if (((uint8_t)str[i] & 0xc0) != 0x80) {
                chars++;
            }
        }
        fill_rect(s, x, y, (int)chars * 8 * scale, 8 * scale, bg);
    }
    for (size_t i = 0; i < len; i++) {
        uint8_t c = (uint8_t)str[i];
        if ((c & 0xc0) == 0x80) {
            continue; // UTF-8 continuation byte: its lead byte already drew a '?'
        }
        if (c < 32 || c > 126) {
            c = '?';
        }
        const uint8_t *glyph = &font_petme128_8x8[(c - 32) * 8];
        for (int col = 0; col < 8; col++) {
            uint8_t bits = glyph[col];
            // merge vertical runs of set pixels into one rectangle each
            int row = 0;
            while (row < 8) {
                if (bits & (1 << row)) {
                    int start = row;
                    while (row < 8 && (bits & (1 << row))) {
                        row++;
                    }
                    fill_rect(s, x + col * scale, y + start * scale, scale, (row - start) * scale, fg);
                } else {
                    row++;
                }
            }
        }
        x += 8 * scale;
    }
    return mp_obj_new_int(x);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_text_obj, 5, 8, fbdev_text);

// tri(x0, y0, x1, y1, x2, y2, color, alpha=255)
static mp_obj_t fbdev_tri(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    mp_int_t rgb = mp_obj_get_int(args[7]);
    fill_tri(s, argf(args[1]), argf(args[2]),
        argf(args[3]), argf(args[4]),
        argf(args[5]), argf(args[6]),
        pack(s, rgb), rgb, opt_alpha(n_args, args, 8));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_tri_obj, 8, 9, fbdev_tri);

// quad(x0, y0, x1, y1, x2, y2, x3, y3, color, alpha=255): convex, in order
static mp_obj_t fbdev_quad(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    float v[8];
    for (int i = 0; i < 8; i++) v[i] = argf(args[1 + i]);
    mp_int_t rgb = mp_obj_get_int(args[9]);
    uint32_t px = pack(s, rgb);
    int a = opt_alpha(n_args, args, 10);
    fill_tri(s, v[0], v[1], v[2], v[3], v[4], v[5], px, rgb, a);
    fill_tri(s, v[0], v[1], v[4], v[5], v[6], v[7], px, rgb, a);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_quad_obj, 10, 11, fbdev_quad);

// A line of width w: one pixel wide by Bresenham, wider as two triangles.
static void draw_line(fbdev_obj_t *s, float x0, float y0, float x1, float y1,
    uint32_t px, mp_int_t rgb, float w, int a) {
    if (w <= 1.0f) {
        // Bresenham: exactly one pixel per step along the major axis
        int ix0 = (int)floorf(x0), iy0 = (int)floorf(y0);
        int ix1 = (int)floorf(x1), iy1 = (int)floorf(y1);
        int dx = abs(ix1 - ix0), dy = -abs(iy1 - iy0);
        int sx = ix0 < ix1 ? 1 : -1, sy = iy0 < iy1 ? 1 : -1, err = dx + dy;
        for (int guard = 0; guard < 20000; guard++) {
            span(s, iy0, ix0, ix0 + 1, px, rgb, a);
            if (ix0 == ix1 && iy0 == iy1) break;
            int e2 = 2 * err;
            if (e2 >= dy) { err += dy; ix0 += sx; }
            if (e2 <= dx) { err += dx; iy0 += sy; }
        }
        int lx = (int)floorf(x0 < x1 ? x0 : x1), ly = (int)floorf(y0 < y1 ? y0 : y1);
        int hx = (int)floorf(x0 > x1 ? x0 : x1), hy = (int)floorf(y0 > y1 ? y0 : y1);
        mark_clipped(s, lx, ly, hx + 1, hy + 1);
        return;
    }
    float ddx = x1 - x0, ddy = y1 - y0, len = sqrtf(ddx * ddx + ddy * ddy);
    if (len < 1e-3f) {
        fill_disc(s, x0, y0, w / 2, px, rgb, a);
        return;
    }
    float nx = -ddy / len * w / 2, ny = ddx / len * w / 2;
    fill_tri(s, x0 + nx, y0 + ny, x1 + nx, y1 + ny, x1 - nx, y1 - ny, px, rgb, a);
    fill_tri(s, x0 + nx, y0 + ny, x1 - nx, y1 - ny, x0 - nx, y0 - ny, px, rgb, a);
}

// line(x0, y0, x1, y1, color, width=1, alpha=255)
static mp_obj_t fbdev_line(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    mp_int_t rgb = mp_obj_get_int(args[5]);
    draw_line(s, argf(args[1]), argf(args[2]), argf(args[3]), argf(args[4]),
        pack(s, rgb), rgb, n_args > 6 ? argf(args[6]) : 1.0f, opt_alpha(n_args, args, 7));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_line_obj, 6, 8, fbdev_line);

// disc(cx, cy, r, color, alpha=255)
static mp_obj_t fbdev_disc(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    mp_int_t rgb = mp_obj_get_int(args[4]);
    fill_disc(s, argf(args[1]), argf(args[2]), argf(args[3]),
        pack(s, rgb), rgb, opt_alpha(n_args, args, 5));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_disc_obj, 5, 6, fbdev_disc);

// ring(cx, cy, r, thickness, color, alpha=255): circle outline, outer radius r
static mp_obj_t fbdev_ring(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    float cx = argf(args[1]), cy = argf(args[2]);
    float r = argf(args[3]), t = argf(args[4]);
    mp_int_t rgb = mp_obj_get_int(args[5]);
    int a = opt_alpha(n_args, args, 6);
    uint32_t px = pack(s, rgb);
    float ri = r - t;
    if (r <= 0) return mp_const_none;
    int ys = (int)ceilf(cy - r - 0.5f), ye = (int)ceilf(cy + r - 0.5f);
    for (int y = ys; y < ye; y++) {
        float dy = (float)y + 0.5f - cy;
        float h2 = r * r - dy * dy;
        if (h2 <= 0) continue;
        float ho = sqrtf(h2);
        float hi2 = ri > 0 ? ri * ri - dy * dy : -1;
        int l0 = (int)ceilf(cx - ho - 0.5f), r1 = (int)ceilf(cx + ho - 0.5f);
        if (hi2 <= 0) {
            span(s, y, l0, r1, px, rgb, a);
        } else {
            float hi = sqrtf(hi2);
            span(s, y, l0, (int)ceilf(cx - hi - 0.5f), px, rgb, a);
            span(s, y, (int)ceilf(cx + hi - 0.5f), r1, px, rgb, a);
        }
    }
    mark_clipped(s, (int)(cx - r) - 1, ys, (int)(cx + r) + 2, ye);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_ring_obj, 6, 7, fbdev_ring);

// glow(cx, cy, r, color, strength=255): additive light, (1 - d^2/r^2)^2 falloff
static mp_obj_t fbdev_glow(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    if (s->bpp != 32) return mp_const_none;
    int cx = (int)argf(args[1]), cy = (int)argf(args[2]);
    int r = (int)argf(args[3]);
    mp_int_t rgb = mp_obj_get_int(args[4]);
    int st = opt_alpha(n_args, args, 5);
    if (r <= 0 || st <= 0) return mp_const_none;
    uint32_t cr = (rgb >> 16) & 0xff, cg = (rgb >> 8) & 0xff, cb = rgb & 0xff;
    int x0 = cx - r < 0 ? 0 : cx - r, x1 = cx + r > s->width ? s->width : cx + r;
    int y0 = cy - r < 0 ? 0 : cy - r, y1 = cy + r > s->height ? s->height : cy + r;
    if (x1 <= x0 || y1 <= y0) return mp_const_none;
    if (r > 30000) r = 30000;
    int32_t r2 = r * r;
    // f = (r2 - d2) * 256 / r2 by a multiply: 2^24 / r2 in 16.16 fixed point
    uint64_t inv = ((uint64_t)1 << 40) / (uint64_t)r2;
    uint32_t amask = s->alen ? (((1u << s->alen) - 1) << s->aoff) : 0;
    int packed = s->roff == 16 && s->goff == 8 && s->boff == 0;
    uint32_t crb = (uint32_t)rgb & 0xff00ffu, cg8 = (uint32_t)rgb & 0x00ff00u;
    for (int y = y0; y < y1; y++) {
        uint32_t *p = row32(s, y);
        int dy = y - cy;
        int32_t dy2 = dy * dy;
        if (dy2 >= r2) continue;
        int hw = (int)sqrtf((float)(r2 - dy2));
        int xa = cx - hw < x0 ? x0 : cx - hw, xb = cx + hw > x1 ? x1 : cx + hw;
        for (int x = xa; x < xb; x++) {
            int dx = x - cx;
            int32_t d2 = dy2 + dx * dx;
            if (d2 >= r2) continue;
            uint32_t f = (uint32_t)(((uint64_t)(r2 - d2) * inv) >> 32);   // 0..256
            uint32_t w = ((f * f) >> 8) * (uint32_t)st >> 8;          // 0..256
            if (w == 0) continue;
            uint32_t d = p[x];
            if (packed) {
                uint32_t add = (((crb * w) >> 8) & 0xff00ffu) | (((cg8 * w) >> 8) & 0x00ff00u);
                p[x] = add_sat(d, add) | amask;
                continue;
            }
            uint32_t rr = ((d >> s->roff) & 0xff) + ((cr * w) >> 8);
            uint32_t gg = ((d >> s->goff) & 0xff) + ((cg * w) >> 8);
            uint32_t bb = ((d >> s->boff) & 0xff) + ((cb * w) >> 8);
            p[x] = ((rr > 255 ? 255 : rr) << s->roff) | ((gg > 255 ? 255 : gg) << s->goff)
                | ((bb > 255 ? 255 : bb) << s->boff) | amask;
        }
    }
    mark(s, x0, y0, x1, y1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_glow_obj, 5, 6, fbdev_glow);

// blend(x, y, w, h, color, alpha): translucent filled rectangle
static mp_obj_t fbdev_blend(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    int x = mp_obj_get_int(args[1]), y = mp_obj_get_int(args[2]);
    int w = mp_obj_get_int(args[3]), h = mp_obj_get_int(args[4]);
    mp_int_t rgb = mp_obj_get_int(args[5]);
    int a = opt_alpha(n_args, args, 6);
    uint32_t px = pack(s, rgb);
    for (int yy = y; yy < y + h; yy++) {
        span(s, yy, x, x + w, px, rgb, a);
    }
    mark_clipped(s, x, y, x + w, y + h);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_blend_obj, 7, 7, fbdev_blend);

// Copy one pixel row with a blit mode (32 bpp): 1 skips black, 2 adds.
static void blit_row32(const fbdev_obj_t *dst, uint32_t *d, const uint32_t *sp, int n, int mode,
    const fbdev_obj_t *src) {
    uint32_t amask = dst->alen ? (((1u << dst->alen) - 1) << dst->aoff) : 0;
    uint32_t rgbmask = (0xffu << src->roff) | (0xffu << src->goff) | (0xffu << src->boff);
    if (mode == 1) {
        for (int i = 0; i < n; i++) {
            uint32_t v = sp[i];
            if (v & rgbmask) d[i] = v;
        }
        return;
    }
    if (dst->roff == 16 && dst->goff == 8 && dst->boff == 0
        && src->roff == 16 && src->goff == 8 && src->boff == 0) {
        for (int i = 0; i < n; i++) {
            uint32_t v = sp[i] & 0xffffffu;
            if (v) d[i] = add_sat(d[i], v) | amask;
        }
        return;
    }
    for (int i = 0; i < n; i++) {
        uint32_t v = sp[i];
        if (!(v & rgbmask)) continue;
        uint32_t q = d[i];
        uint32_t rr = ((q >> dst->roff) & 0xff) + ((v >> src->roff) & 0xff);
        uint32_t gg = ((q >> dst->goff) & 0xff) + ((v >> src->goff) & 0xff);
        uint32_t bb = ((q >> dst->boff) & 0xff) + ((v >> src->boff) & 0xff);
        d[i] = ((rr > 255 ? 255 : rr) << dst->roff) | ((gg > 255 ? 255 : gg) << dst->goff)
            | ((bb > 255 ? 255 : bb) << dst->boff) | amask;
    }
}

// blit(src, dx, dy, mode=0, sx=0, sy=0, w=src.width, h=src.height): copy
// (mode 0), skip black source pixels (1) or add them as light (2), clipped.
static mp_obj_t fbdev_blit(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *dst = get_fb(args[0]);
    if (!mp_obj_is_type(args[1], &fbdev_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("expected FB"));
    }
    fbdev_obj_t *src = get_fb(args[1]);
    if (dst->bpp != src->bpp) {
        mp_raise_ValueError(MP_ERROR_TEXT("bpp mismatch"));
    }
    int dx = mp_obj_get_int(args[2]);
    int dy = mp_obj_get_int(args[3]);
    int mode = n_args > 4 ? mp_obj_get_int(args[4]) : 0;
    int sx = n_args > 5 ? mp_obj_get_int(args[5]) : 0;
    int sy = n_args > 6 ? mp_obj_get_int(args[6]) : 0;
    int w = n_args > 7 ? mp_obj_get_int(args[7]) : src->width - sx;
    int h = n_args > 8 ? mp_obj_get_int(args[8]) : src->height - sy;
    if (sx < 0) { dx -= sx; w += sx; sx = 0; }
    if (sy < 0) { dy -= sy; h += sy; sy = 0; }
    if (sx + w > src->width) w = src->width - sx;
    if (sy + h > src->height) h = src->height - sy;
    if (dx < 0) { sx -= dx; w += dx; dx = 0; }
    if (dy < 0) { sy -= dy; h += dy; dy = 0; }
    if (dx + w > dst->width) { w = dst->width - dx; }
    if (dy + h > dst->height) { h = dst->height - dy; }
    if (w <= 0 || h <= 0) {
        return mp_const_none;
    }
    int bytes = dst->bpp / 8;
    size_t row_bytes = (size_t)w * bytes;
    for (int y = 0; y < h; y++) {
        uint8_t *d = dst->back + (size_t)(dy + y) * dst->stride + (size_t)dx * bytes;
        const uint8_t *sp = src->back + (size_t)(sy + y) * src->stride + (size_t)sx * bytes;
        if (mode == 0 || bytes != 4) {
            memcpy(d, sp, row_bytes);
        } else {
            blit_row32(dst, (uint32_t *)d, (const uint32_t *)sp, w, mode, src);
        }
    }
    mark(dst, dx, dy, dx + w, dy + h);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_blit_obj, 4, 9, fbdev_blit);

// sblit(src, dx, dy, dw, dh, mode=1, clip_y=height): the whole of src scaled
// (nearest neighbour) to |dw| x |dh| at (dx, dy), drawing only rows above
// clip_y; modes as for blit. A negative dw mirrors src left to right, a
// negative dh upside down. 32 bpp only.
static mp_obj_t fbdev_sblit(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *dst = get_fb(args[0]);
    if (!mp_obj_is_type(args[1], &fbdev_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("expected FB"));
    }
    fbdev_obj_t *src = get_fb(args[1]);
    if (dst->bpp != 32 || src->bpp != 32) return mp_const_none;
    int dx = mp_obj_get_int(args[2]), dy = mp_obj_get_int(args[3]);
    int dw = mp_obj_get_int(args[4]), dh = mp_obj_get_int(args[5]);
    int mode = n_args > 6 ? mp_obj_get_int(args[6]) : 1;
    int clip = n_args > 7 ? mp_obj_get_int(args[7]) : dst->height;
    int flipx = dw < 0, flipy = dh < 0;
    if (flipx) dw = -dw;
    if (flipy) dh = -dh;
    if (dw == 0 || dh == 0 || dw > 8 * dst->width || dh > 8 * dst->height) return mp_const_none;
    int x0 = dx < 0 ? 0 : dx, x1 = dx + dw > dst->width ? dst->width : dx + dw;
    int y0 = dy < 0 ? 0 : dy, y1 = dy + dh > dst->height ? dst->height : dy + dh;
    if (y1 > clip) y1 = clip;
    if (x1 <= x0 || y1 <= y0) return mp_const_none;
    uint32_t stepx = (uint32_t)(((uint64_t)src->width << 16) / (uint32_t)dw);
    uint32_t stepy = (uint32_t)(((uint64_t)src->height << 16) / (uint32_t)dh);
    uint32_t *tmp = malloc((size_t)(x1 - x0) * 4);
    if (tmp == NULL) mp_raise_OSError(MP_ENOMEM);
    for (int y = y0; y < y1; y++) {
        uint32_t syy = ((uint32_t)(y - dy) * stepy) >> 16;
        if (syy >= (uint32_t)src->height) syy = src->height - 1;
        if (flipy) syy = src->height - 1 - syy;
        const uint32_t *sr = row32(src, (int)syy);
        uint32_t fx = (uint32_t)(x0 - dx) * stepx;
        uint32_t last = (uint32_t)src->width - 1;
        for (int x = x0; x < x1; x++, fx += stepx) {
            uint32_t sxx = fx >> 16;
            if (sxx > last) sxx = last;
            tmp[x - x0] = sr[flipx ? last - sxx : sxx];
        }
        uint32_t *d = row32(dst, y) + x0;
        if (mode == 0) {
            memcpy(d, tmp, (size_t)(x1 - x0) * 4);
        } else {
            blit_row32(dst, d, tmp, x1 - x0, mode, src);
        }
    }
    free(tmp);
    mark(dst, x0, y0, x1, y1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_sblit_obj, 6, 8, fbdev_sblit);

// dirty(x, y, w, h): have the next show() copy this rectangle (clipped), for
// pixels written through the buffer interface.
static mp_obj_t fbdev_dirty(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    int x0 = mp_obj_get_int(args[1]), y0 = mp_obj_get_int(args[2]);
    int x1 = x0 + mp_obj_get_int(args[3]), y1 = y0 + mp_obj_get_int(args[4]);
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > s->width) x1 = s->width;
    if (y1 > s->height) y1 = s->height;
    if (x1 > x0 && y1 > y0) {
        mark(s, x0, y0, x1, y1);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_dirty_obj, 5, 5, fbdev_dirty);

// save_ppm(path): the back buffer as a binary PPM (for previews and tests).
static mp_obj_t fbdev_save_ppm(mp_obj_t self_in, mp_obj_t path_in) {
    fbdev_obj_t *s = get_fb(self_in);
    FILE *f = fopen(mp_obj_str_get_str(path_in), "wb");
    if (f == NULL) {
        mp_raise_OSError(errno);
    }
    fprintf(f, "P6\n%d %d\n255\n", s->width, s->height);
    uint8_t *row = malloc((size_t)s->width * 3);
    if (row == NULL) {
        fclose(f);
        mp_raise_OSError(MP_ENOMEM);
    }
    for (int y = 0; y < s->height; y++) {
        for (int x = 0; x < s->width; x++) {
            uint32_t px = s->bpp == 32
                ? ((uint32_t *)(s->back + (size_t)y * s->stride))[x]
                : ((uint16_t *)(s->back + (size_t)y * s->stride))[x];
            uint32_t r = (px >> s->roff) & ((1u << s->rlen) - 1);
            uint32_t g = (px >> s->goff) & ((1u << s->glen) - 1);
            uint32_t b = (px >> s->boff) & ((1u << s->blen) - 1);
            row[x * 3] = (uint8_t)(r << (8 - s->rlen));
            row[x * 3 + 1] = (uint8_t)(g << (8 - s->glen));
            row[x * 3 + 2] = (uint8_t)(b << (8 - s->blen));
        }
        fwrite(row, 1, (size_t)s->width * 3, f);
    }
    free(row);
    fclose(f);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(fbdev_save_ppm_obj, fbdev_save_ppm);

static mp_obj_t fbdev_close(mp_obj_t self_in) {
    fbdev_obj_t *s = MP_OBJ_TO_PTR(self_in);
    pages_close(s);
    if (s->map != NULL) {
        munmap(s->map, s->map_len);
        s->map = NULL;
        s->screen = NULL;
    }
    if (s->fd >= 0) {
        close(s->fd);
        s->fd = -1;
    }
    free(s->back);
    s->back = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(fbdev_close_obj, fbdev_close);

// fb.road() and fb.precip(), for the racer
#include "racer.c"
// fb.mesh(), a flat-shaded 3D model
#include "mesh.c"

static void fbdev_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        dest[1] = MP_OBJ_SENTINEL; // read-only: fall back to the locals dict
        return;
    }
    fbdev_obj_t *s = MP_OBJ_TO_PTR(self_in);
    switch (attr) {
        case MP_QSTR_width: dest[0] = mp_obj_new_int(s->width); return;
        case MP_QSTR_height: dest[0] = mp_obj_new_int(s->height); return;
        case MP_QSTR_bpp: dest[0] = mp_obj_new_int(s->bpp); return;
        case MP_QSTR_stride: dest[0] = mp_obj_new_int(s->stride); return;
        case MP_QSTR_synced: dest[0] = mp_obj_new_bool(s->flip != NULL || (s->screen != NULL && !s->nosync)); return;
        default: dest[1] = MP_OBJ_SENTINEL; return; // methods
    }
}

// The buffer interface: the back buffer's bytes (read and write).
static mp_int_t fbdev_get_buffer(mp_obj_t self_in, mp_buffer_info_t *bufinfo, mp_uint_t flags) {
    (void)flags;
    fbdev_obj_t *s = MP_OBJ_TO_PTR(self_in);
    if (s->back == NULL) {
        return 1; // closed
    }
    bufinfo->buf = s->back;
    bufinfo->len = (size_t)s->stride * s->height;
    bufinfo->typecode = 'B';
    return 0;
}

static const mp_rom_map_elem_t fbdev_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&fbdev_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill), MP_ROM_PTR(&fbdev_fill_obj) },
    { MP_ROM_QSTR(MP_QSTR_rect), MP_ROM_PTR(&fbdev_rect_obj) },
    { MP_ROM_QSTR(MP_QSTR_rrect), MP_ROM_PTR(&fbdev_rrect_obj) },
    { MP_ROM_QSTR(MP_QSTR_gradient), MP_ROM_PTR(&fbdev_gradient_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame), MP_ROM_PTR(&fbdev_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_measure), MP_ROM_PTR(&fbdev_measure_obj) },
    { MP_ROM_QSTR(MP_QSTR_text), MP_ROM_PTR(&fbdev_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit), MP_ROM_PTR(&fbdev_blit_obj) },
    { MP_ROM_QSTR(MP_QSTR_sblit), MP_ROM_PTR(&fbdev_sblit_obj) },
    { MP_ROM_QSTR(MP_QSTR_tri), MP_ROM_PTR(&fbdev_tri_obj) },
    { MP_ROM_QSTR(MP_QSTR_quad), MP_ROM_PTR(&fbdev_quad_obj) },
    { MP_ROM_QSTR(MP_QSTR_line), MP_ROM_PTR(&fbdev_line_obj) },
    { MP_ROM_QSTR(MP_QSTR_disc), MP_ROM_PTR(&fbdev_disc_obj) },
    { MP_ROM_QSTR(MP_QSTR_ring), MP_ROM_PTR(&fbdev_ring_obj) },
    { MP_ROM_QSTR(MP_QSTR_glow), MP_ROM_PTR(&fbdev_glow_obj) },
    { MP_ROM_QSTR(MP_QSTR_blend), MP_ROM_PTR(&fbdev_blend_obj) },
    { MP_ROM_QSTR(MP_QSTR_road), MP_ROM_PTR(&fbdev_road_obj) },
    { MP_ROM_QSTR(MP_QSTR_precip), MP_ROM_PTR(&fbdev_precip_obj) },
    { MP_ROM_QSTR(MP_QSTR_mesh), MP_ROM_PTR(&fbdev_mesh_obj) },
    { MP_ROM_QSTR(MP_QSTR_dirty), MP_ROM_PTR(&fbdev_dirty_obj) },
    { MP_ROM_QSTR(MP_QSTR_begin), MP_ROM_PTR(&fbdev_begin_obj) },
    { MP_ROM_QSTR(MP_QSTR_show), MP_ROM_PTR(&fbdev_show_obj) },
    { MP_ROM_QSTR(MP_QSTR_wait), MP_ROM_PTR(&fbdev_wait_obj) },
    { MP_ROM_QSTR(MP_QSTR_lend), MP_ROM_PTR(&fbdev_lend_obj) },
    { MP_ROM_QSTR(MP_QSTR_save_ppm), MP_ROM_PTR(&fbdev_save_ppm_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&fbdev_close_obj) },
};
static MP_DEFINE_CONST_DICT(fbdev_locals, fbdev_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    fbdev_type,
    MP_QSTR_FB,
    MP_TYPE_FLAG_NONE,
    make_new, fbdev_make_new,
    attr, fbdev_attr,
    buffer, fbdev_get_buffer,
    locals_dict, &fbdev_locals
    );

static const mp_rom_map_elem_t fbdev_module_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_fbdev) },
    { MP_ROM_QSTR(MP_QSTR_FB), MP_ROM_PTR(&fbdev_type) },
};
static MP_DEFINE_CONST_DICT(fbdev_module_globals, fbdev_module_table);

const mp_obj_module_t fbdev_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&fbdev_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_fbdev, fbdev_user_cmodule);
