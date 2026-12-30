// See preview.h.
#include "preview.h"

#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#include "nv12.h"
#include "video.h"

#define WIDEST 1920

static uint32_t *head;          // the file
static uint8_t *small;          // the frame at 1/k of its size
static size_t small_len;
static int64_t made_us;

int preview_open(const char *path) {
    size_t len = 16 + 2 * FULL_W * FULL_H * 4;
    int fd = open(path, O_RDWR | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    if (fd < 0) {
        return -1;
    }
    void *m = ftruncate(fd, (off_t)len) < 0 ? MAP_FAILED : mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (m == MAP_FAILED) {
        return -1;
    }
    head = m;
    return 0;
}

// The frame at 1/k (1 or 2) of its size, a pair of colours for every pixel.
// The camera's memory is slow, not cached: of the rows, two in k are read.
static void shrink(const uint8_t *f, int w, int h, int stride, int k) {
    uint8_t a[WIDEST], b[WIDEST];
    int sw = w / k, sh = h / k;
    for (int y = 0; y < sh; y++) {
        uint8_t *o = small + (size_t)y * (size_t)sw;
        memcpy(a, f + (size_t)(y * k) * (size_t)stride, (size_t)w);
        if (k == 1) {
            memcpy(o, a, (size_t)w);
            continue;
        }
        memcpy(b, f + (size_t)(y * k + k / 2) * (size_t)stride, (size_t)w);
        for (int x = 0; x < sw; x++) {
            int sum = 0;
            for (int i = 0; i < k; i++) {
                sum += a[x * k + i] + b[x * k + i];
            }
            o[x] = (uint8_t)(sum / (2 * k));
        }
    }
    const uint8_t *c = f + (size_t)stride * (size_t)h;
    uint8_t *o = small + (size_t)sw * (size_t)sh;
    for (int y = 0; y < sh; y++, o += 2 * sw) {
        if (k > 1 || y % 2 == 0) {
            memcpy(a, c + (size_t)(y * k / 2) * (size_t)stride, (size_t)w);
        }
        for (int x = 0; x < sw; x++) {
            int at = x * k / 2 * 2;
            o[2 * x] = a[at];
            o[2 * x + 1] = a[at + 1];
        }
    }
}

static uint32_t mean(uint32_t a, uint32_t b) {      // of each colour
    return (a & b) + (((a ^ b) & 0xfefefe) >> 1);
}

// Twice as wide and as high, with the means in between. Many pixels go through
// at a time, which makes this far cheaper than nv12_to_xrgb at the full size.
__attribute__((optimize("O3"))) static void twice(const uint32_t *restrict from, uint32_t *restrict to, int w, int h) {
    for (int y = 0; y < h; y++) {
        const uint32_t *restrict s = from + (size_t)y * (size_t)w;
        uint32_t *restrict o = to + (size_t)y * (size_t)w * 4;
        for (int x = 0; x < w - 1; x++) {
            o[2 * x] = s[x];
            o[2 * x + 1] = mean(s[x], s[x + 1]);
        }
        o[2 * w - 2] = o[2 * w - 1] = s[w - 1];
        if (y > 0) {
            uint32_t *restrict m = o - 2 * w;
            const uint32_t *restrict a = m - 2 * w;
            for (int x = 0; x < 2 * w; x++) {
                m[x] = mean(a[x], o[x]);
            }
        }
    }
    memcpy(to + (size_t)(2 * h - 1) * (size_t)w * 2, to + (size_t)(2 * h - 2) * (size_t)w * 2, (size_t)w * 8);
}

void preview_make(const uint8_t *frame, int width, int height, int stride, int rot, int mirror) {
    static uint32_t half[(FULL_W / 2) * (FULL_H / 2)];
    int64_t now = now_us();
    if (head == NULL || width > WIDEST || now - made_us < (PREVIEW_MS - 5) * 1000) {
        return;
    }
    made_us = now;
    int k = width > 640 ? 2 : 1;
    nv12_frame_t f = { NULL, width / k, height / k, width / k, 1 };
    size_t need = (size_t)f.width * (size_t)f.height * 3;
    if (need > small_len) {
        uint8_t *p = realloc(small, need);
        if (p == NULL) {
            return;
        }
        small = p;
        small_len = need;
    }
    shrink(frame, width, height, stride, k);
    f.data = small;
    int tw, th;
    nv12_turned_size(&f, rot, &tw, &th);    // all of it, as large as there is room
    int w = FULL_W / 2, h = (w * th + tw / 2) / tw;
    if (h > FULL_H / 2) {
        h = FULL_H / 2;
        w = (h * tw + th / 2) / th;
    }
    uint32_t n = head[0] + 1;
    n += n == 0;
    if (nv12_to_xrgb(&f, (uint8_t *)half, w * 4, w, h, rot, mirror, 256, 0, 0, NULL) < 0) {
        return;
    }
    twice(half, head + 4 + (n % 2) * FULL_W * FULL_H, w, h);
    head[1] = (uint32_t)(2 * w);
    head[2] = (uint32_t)(2 * h);
    __atomic_store_n(head, n, __ATOMIC_RELEASE);
}

void preview_made_up(int rot, int mirror) {
    enum { W = 1280, H = 720 };
    static uint8_t *f;
    static int t;
    if (f == NULL && (f = malloc(W * H * 3 / 2)) == NULL) {
        return;
    }
    t += 8;
    for (int y = 0; y < H; y++) {           // brighter to the right, a bar that moves, a corner that is marked
        for (int x = 0; x < W; x++) {
            f[y * W + x] = (uint8_t)(x < 200 && y < 200 ? 255 : x / 40 == t / 40 % 32 ? 20 : 60 + x / 12);
        }
    }
    for (int i = 0; i < W * H / 2; i += 2) {
        f[W * H + i] = (uint8_t)(90 + i / W / 6);
        f[W * H + i + 1] = 140;
    }
    preview_make(f, W, H, W, rot, mirror);
}
