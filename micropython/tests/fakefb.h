// A screen for tools/test-pages.sh, included by fbdev.c: a plain
// file stands in for /dev/fb0, and its ioctls answer like the iPhone's display
// pipe, with a refresh every 16.7 ms. The environment says what it is like:
//   FAKEFB_PAGES=1|2    how many screens the memory holds (default 2)
//   FAKEFB_NOPAN=N      the Nth turn of the page fails, and all after it
//   FAKEFB_NOSYNC=1     no waiting for the refresh
//   FAKEFB_LOG=FILE     a line per event: when (us), what, the page
#include <errno.h>
#include <linux/fb.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>

#define FAKE_W 750
#define FAKE_H 1334
#define FAKE_STRIDE 3008

static int fake_int(const char *name, int other) {
    const char *v = getenv(name);
    return v ? atoi(v) : other;
}

static long long fake_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000LL + t.tv_nsec / 1000;
}

static void fake_refresh(void) {
    long long us = 16667 - fake_us() % 16667;
    struct timespec t = {0, us * 1000};
    nanosleep(&t, NULL);
}

static void fake_log(const char *what, int page) {
    const char *path = getenv("FAKEFB_LOG");
    FILE *f = path ? fopen(path, "a") : NULL;
    if (f) {
        fprintf(f, "%lld %s %d\n", fake_us(), what, page);
        fclose(f);
    }
}

static int fake_ioctl(int fd, unsigned long what, void *arg) {
    static int page, turns;
    (void)fd;
    int pages = fake_int("FAKEFB_PAGES", 2);
    if (what == FBIOGET_VSCREENINFO) {
        struct fb_var_screeninfo *v = arg;
        memset(v, 0, sizeof(*v));
        v->xres = v->xres_virtual = FAKE_W;
        v->yres = FAKE_H;
        v->yres_virtual = FAKE_H * pages;
        v->yoffset = page * FAKE_H;
        v->bits_per_pixel = 32;
        v->red.offset = 16; v->green.offset = 8;
        v->red.length = v->green.length = v->blue.length = 8;
        return 0;
    }
    if (what == FBIOGET_FSCREENINFO) {
        struct fb_fix_screeninfo *f = arg;
        memset(f, 0, sizeof(*f));
        f->line_length = FAKE_STRIDE;
        f->smem_len = FAKE_STRIDE * FAKE_H * pages;
        f->ypanstep = 1;
        return 0;
    }
    if (what == FBIOPAN_DISPLAY) {
        int no = fake_int("FAKEFB_NOPAN", 0);
        if (no && ++turns >= no) {
            errno = EBUSY;
            return -1;
        }
        int to = ((struct fb_var_screeninfo *)arg)->yoffset / FAKE_H;
        fake_log("turn", to);
        fake_refresh();
        page = to;
        fake_log("glass", to);
        return 0;
    }
    if (what == FBIO_WAITFORVSYNC && !fake_int("FAKEFB_NOSYNC", 0)) {
        fake_refresh();
        fake_log("vsync", page);
        return 0;
    }
    errno = ENOTTY;
    return -1;
}
#define ioctl(fd, what, arg) fake_ioctl(fd, what, arg)
