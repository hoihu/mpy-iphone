// fbdev: fast drawing on a Linux framebuffer (/dev/fb0) for MicroPython's unix port.
//
// All drawing goes to an off-screen back buffer in the framebuffer's own pixel
// format; show() copies only the rectangle that changed since the last show()
// to the screen. Colours are 0xRRGGBB integers. Text uses MicroPython's 8x8
// font, scaled by an integer factor.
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

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <linux/fb.h>

#include "py/runtime.h"
#include "py/mperrno.h"
#include "extmod/font_petme128_8x8.h"

typedef struct _fbdev_obj_t {
    mp_obj_base_t base;
    int fd;
    uint8_t *map;          // mmap of the framebuffer, NULL when off-screen
    size_t map_len;
    uint8_t *screen;       // first visible pixel inside map
    uint8_t *back;         // back buffer, same layout as the screen
    int width, height, bpp, stride;
    uint8_t roff, goff, boff, aoff, rlen, glen, blen, alen;
    int dx0, dy0, dx1, dy1; // dirty rectangle, empty when dx1 <= dx0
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
        uint32_t *first = (uint32_t *)(s->back + (size_t)y0 * s->stride) + x0;
        for (int i = 0; i < x1 - x0; i++) {
            first[i] = px;
        }
        for (int yy = y0 + 1; yy < y1; yy++) {
            memcpy(s->back + (size_t)yy * s->stride + x0 * 4, first, (size_t)(x1 - x0) * 4);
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

// FB(path="/dev/fb0") or FB(None, width, height): an off-screen XRGB8888 buffer.
static mp_obj_t fbdev_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 0, 3, false);
    fbdev_obj_t *s = mp_obj_malloc(fbdev_obj_t, type);
    s->fd = -1;
    s->map = NULL;
    s->screen = NULL;
    s->dx0 = s->dy0 = s->dx1 = s->dy1 = 0;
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
    // Start from what is on the screen, so a partial show() never wipes the rest.
    memcpy(s->back, s->screen, (size_t)s->stride * s->height);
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

// text(s, x, y, color, scale=1, bg=None) -> x after the last character.
// Characters outside ASCII 32..126 are drawn as '?'; '\n' is not handled.
static mp_obj_t fbdev_text(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    size_t len;
    const char *str = mp_obj_str_get_data(args[1], &len);
    int x = mp_obj_get_int(args[2]), y = mp_obj_get_int(args[3]);
    uint32_t fg = pack(s, mp_obj_get_int(args[4]));
    int scale = n_args > 5 ? mp_obj_get_int(args[5]) : 1;
    if (scale < 1) {
        scale = 1;
    }
    bool has_bg = n_args > 6 && args[6] != mp_const_none;
    uint32_t bg = has_bg ? pack(s, mp_obj_get_int(args[6])) : 0;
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
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_text_obj, 5, 7, fbdev_text);

// blit(src, dx, dy): copy another FB's back buffer into this one at (dx, dy), clipped.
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
    int sx = 0, sy = 0, w = src->width, h = src->height;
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
        memcpy(dst->back + (size_t)(dy + y) * dst->stride + (size_t)dx * bytes,
            src->back + (size_t)(sy + y) * src->stride + (size_t)sx * bytes,
            row_bytes);
    }
    mark(dst, dx, dy, dx + w, dy + h);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_blit_obj, 4, 4, fbdev_blit);

// show(full=False): copy the changed rectangle (or everything) to the screen.
static mp_obj_t fbdev_show(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    if (n_args > 1 && mp_obj_is_true(args[1])) {
        mark(s, 0, 0, s->width, s->height);
    }
    if (s->dx1 > s->dx0 && s->screen != NULL) {
        int bytes = s->bpp / 8;
        size_t off = (size_t)s->dx0 * bytes, n = (size_t)(s->dx1 - s->dx0) * bytes;
        for (int y = s->dy0; y < s->dy1; y++) {
            memcpy(s->screen + (size_t)y * s->stride + off, s->back + (size_t)y * s->stride + off, n);
        }
    }
    s->dx0 = s->dy0 = s->dx1 = s->dy1 = 0;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_show_obj, 1, 2, fbdev_show);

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
        default: dest[1] = MP_OBJ_SENTINEL; return; // methods
    }
}

static const mp_rom_map_elem_t fbdev_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_fill), MP_ROM_PTR(&fbdev_fill_obj) },
    { MP_ROM_QSTR(MP_QSTR_rect), MP_ROM_PTR(&fbdev_rect_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame), MP_ROM_PTR(&fbdev_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_text), MP_ROM_PTR(&fbdev_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_blit), MP_ROM_PTR(&fbdev_blit_obj) },
    { MP_ROM_QSTR(MP_QSTR_show), MP_ROM_PTR(&fbdev_show_obj) },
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
