// See hwjpeg.h. The driver's two devices, "apple-jpeg-enc" and
// "apple-jpeg-dec", are V4L2 mem2mem devices: a buffer goes into one queue,
// its result comes out of the other. One of each does for a photo.
#include "hwjpeg.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#include <linux/videodev2.h>

#define IN V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE    // V4L2 names it from the program's side
#define OUT V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE

typedef struct {
    int fd;
    uint8_t *map[2];        // of IN and of OUT
    size_t size[2];
    int width, height, stride;  // of the raw side
} codec_t;

static int xioctl(int fd, unsigned long req, void *arg) {
    int r;
    do {
        r = ioctl(fd, req, arg);
    } while (r < 0 && errno == EINTR);
    return r;
}

static int open_device(const char *want) {
    DIR *d = opendir("/sys/class/video4linux");
    int fd = -1;
    if (d == NULL) {
        return -1;
    }
    for (struct dirent *e; fd < 0 && (e = readdir(d)) != NULL;) {
        char path[320], name[64];
        snprintf(path, sizeof(path), "/sys/class/video4linux/%s/name", e->d_name);
        FILE *f = strncmp(e->d_name, "video", 5) == 0 ? fopen(path, "r") : NULL;
        if (f == NULL) {
            continue;
        }
        if (fgets(name, sizeof(name), f) != NULL && strncmp(name, want, strlen(want)) == 0) {
            snprintf(path, sizeof(path), "/dev/%s", e->d_name);
            fd = open(path, O_RDWR | O_NONBLOCK | O_CLOEXEC);
        }
        fclose(f);
    }
    closedir(d);
    return fd;
}

static void codec_close(codec_t *c) {
    for (int i = 0; i < 2; i++) {
        if (c->map[i] != NULL) {
            munmap(c->map[i], c->size[i]);
        }
    }
    if (c->fd >= 0) {
        close(c->fd);
    }
}

// One queue's format and its buffer, mapped.
static int set_up(codec_t *c, unsigned type, unsigned fourcc, int w, int h, size_t size) {
    struct v4l2_format f = { .type = type };
    f.fmt.pix_mp.width = (unsigned)w;
    f.fmt.pix_mp.height = (unsigned)h;
    f.fmt.pix_mp.pixelformat = fourcc;
    f.fmt.pix_mp.num_planes = 1;
    f.fmt.pix_mp.plane_fmt[0].sizeimage = (unsigned)size;
    if (xioctl(c->fd, VIDIOC_S_FMT, &f) < 0) {
        return -1;
    }
    if (f.fmt.pix_mp.pixelformat != fourcc || (int)f.fmt.pix_mp.width != w || (int)f.fmt.pix_mp.height != h) {
        errno = EINVAL;
        return -1;
    }
    if (fourcc == V4L2_PIX_FMT_NV12) {
        c->stride = (int)f.fmt.pix_mp.plane_fmt[0].bytesperline;
    }
    struct v4l2_requestbuffers rb = { .count = 1, .type = type, .memory = V4L2_MEMORY_MMAP };
    if (xioctl(c->fd, VIDIOC_REQBUFS, &rb) < 0) {
        return -1;
    }
    struct v4l2_plane p = { 0 };
    struct v4l2_buffer b = { .type = type, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &p };
    if (xioctl(c->fd, VIDIOC_QUERYBUF, &b) < 0) {
        return -1;
    }
    void *m = mmap(NULL, p.length, PROT_READ | PROT_WRITE, MAP_SHARED, c->fd, p.m.mem_offset);
    if (m == MAP_FAILED) {
        return -1;
    }
    c->map[type == OUT] = m;
    c->size[type == OUT] = p.length;
    return 0;
}

// Put `len` bytes in, wait for what comes out. Returns its size, or -1.
static long run(codec_t *c, size_t len) {
    for (int i = 0; i < 2; i++) {
        struct v4l2_plane p = { .bytesused = i ? 0 : (unsigned)len, .length = (unsigned)c->size[i] };
        struct v4l2_buffer b = { .type = i ? OUT : IN, .memory = V4L2_MEMORY_MMAP, .length = 1,
                                 .field = V4L2_FIELD_NONE, .m.planes = &p };
        if (xioctl(c->fd, VIDIOC_QBUF, &b) < 0) {
            return -1;
        }
    }
    for (int i = 0; i < 2; i++) {
        int type = i ? OUT : IN;
        if (xioctl(c->fd, VIDIOC_STREAMON, &type) < 0) {
            return -1;
        }
    }
    struct pollfd pf = { c->fd, POLLIN, 0 };
    int r;
    do {
        r = poll(&pf, 1, 3000);
    } while (r < 0 && errno == EINTR);
    if (r <= 0 || !(pf.revents & POLLIN)) {
        errno = r == 0 ? ETIMEDOUT : EIO;
        return -1;
    }
    struct v4l2_plane p = { 0 };
    struct v4l2_buffer b = { .type = OUT, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &p };
    if (xioctl(c->fd, VIDIOC_DQBUF, &b) < 0) {
        return -1;
    }
    if ((b.flags & V4L2_BUF_FLAG_ERROR) || p.bytesused == 0 || p.bytesused > c->size[1]) {
        errno = EIO;
        return -1;
    }
    return (long)p.bytesused;
}

long hw_write_jpeg(const nv12_frame_t *f, FILE *out, int quality, int rot, int mirror,
    int zoom, int aspect, const uint8_t *exif, size_t exif_len) {
    codec_t c = { .fd = -1 };
    long total = -1;
    if (nv12_turn(f, rot, mirror, zoom, aspect, 16, NULL, 0, &c.width, &c.height) < 0
        || (exif != NULL && exif_len > 65533) || (c.fd = open_device("apple-jpeg-enc")) < 0) {
        return -1;
    }
    int w = c.width, h = c.height;
    struct v4l2_control q = { V4L2_CID_JPEG_COMPRESSION_QUALITY, quality < 1 ? 1 : quality > 100 ? 100 : quality };
    if (set_up(&c, IN, V4L2_PIX_FMT_NV12, w, h, 0) < 0 || xioctl(c.fd, VIDIOC_S_CTRL, &q) < 0
        || set_up(&c, OUT, V4L2_PIX_FMT_JPEG, w, h, (size_t)w * h * 3 / 2) < 0
        || nv12_turn(f, rot, mirror, zoom, aspect, 16, c.map[0], c.stride, &w, &h) < 0) {
        goto done;
    }
    long n = run(&c, (size_t)c.stride * h * 3 / 2);
    const uint8_t *p = c.map[1];
    if (n < 0) {
        goto done;
    }
    if (n < 256 || p[0] != 0xff || p[1] != 0xd8 || p[2] != 0xff) {
        errno = EIO;
        goto done;
    }
    // our own first segments, then its picture; a JFIF segment of its own goes
    long at = 2;
    if (p[3] == 0xe0) {
        at += 2 + (p[4] << 8 | p[5]);
    }
    static const uint8_t jfif[] = { 0xff, 0xd8, 0xff, 0xe0, 0, 16, 'J', 'F', 'I', 'F', 0, 1, 1, 0, 0, 1, 0, 1, 0, 0 };
    uint8_t app1[4] = { 0xff, 0xe1, (uint8_t)((exif_len + 2) >> 8), (uint8_t)(exif_len + 2) };
    total = (long)sizeof(jfif) + n - at;
    int ok = fwrite(jfif, 1, sizeof(jfif), out) == sizeof(jfif);
    if (exif != NULL && exif_len) {
        ok = ok && fwrite(app1, 1, 4, out) == 4 && fwrite(exif, 1, exif_len, out) == exif_len;
        total += 4 + (long)exif_len;
    }
    ok = ok && fwrite(p + at, 1, (size_t)(n - at), out) == (size_t)(n - at) && fflush(out) == 0;
    if (!ok) {
        // as if nothing had been written: the software may yet try
        int e = errno;
        rewind(out);
        ok = ftruncate(fileno(out), 0);
        errno = e;
        total = -1;
    }
done:
    codec_close(&c);
    return total;
}

// The size of a JPEG the block can read: baseline, grey or YCbCr.
static int jpeg_size(const uint8_t *d, size_t len, int *w, int *h) {
    size_t i = 2;
    while (len > 4 && d[0] == 0xff && d[1] == 0xd8 && i + 10 < len && d[i] == 0xff) {
        unsigned n = (unsigned)d[i + 2] << 8 | d[i + 3];
        if (d[i + 1] == 0xc0) {
            *h = d[i + 5] << 8 | d[i + 6];
            *w = d[i + 7] << 8 | d[i + 8];
            return d[i + 4] == 8 && (d[i + 9] == 1 || d[i + 9] == 3) ? 0 : -1;
        }
        if (d[i + 1] == 0xda || (d[i + 1] > 0xc0 && d[i + 1] < 0xd0 && d[i + 1] != 0xc4)) {
            return -1;
        }
        i += 2 + n;
    }
    return -1;
}

int hw_read_jpeg(const uint8_t *data, size_t len, int scale, nv12_frame_t *out, uint8_t **owner) {
    codec_t c = { .fd = -1 };
    int w, h, ret = -1;
    // small ones are as quick in software
    if ((scale != 1 && scale != 2) || jpeg_size(data, len, &w, &h) < 0 || w < 640 || h < 640
        || (int64_t)w * h > 64000000 || (c.fd = open_device("apple-jpeg-dec")) < 0) {
        return -1;
    }
    // even in size for the rest of the program: a last odd row or column goes
    int ew = w & ~1, eh = h & ~1;
    uint8_t *pic = NULL;
    if (set_up(&c, IN, V4L2_PIX_FMT_JPEG, w, h, len) < 0 || c.size[0] < len
        || set_up(&c, OUT, V4L2_PIX_FMT_NV12, w, h, 0) < 0) {
        goto done;
    }
    memcpy(c.map[0], data, len);
    if (run(&c, len) < 0 || (pic = malloc((size_t)ew * eh * 3 / 2)) == NULL) {
        goto done;
    }
    for (int y = 0; y < eh; y++) {
        memcpy(pic + (size_t)y * ew, c.map[1] + (size_t)y * c.stride, (size_t)ew);
    }
    for (int y = 0; y < eh / 2; y++) {
        memcpy(pic + (size_t)(eh + y) * ew, c.map[1] + (size_t)(h + y) * c.stride, (size_t)ew);
    }
    *out = (nv12_frame_t) { pic, ew, eh, ew, 0 };
    if (scale == 2) {
        uint8_t *half = malloc((size_t)(ew / 2) * (eh / 2) * 3);
        if (half == NULL) {
            goto done;
        }
        nv12_half(out, half, out);
        free(pic);
        pic = half;
    }
    *owner = pic;
    pic = NULL;
    ret = 0;
done:
    free(pic);
    codec_close(&c);
    return ret;
}
