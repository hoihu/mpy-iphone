// v4l2: camera capture for MicroPython's unix port, on the Linux V4L2 ioctls
// directly (no libv4l). Made for the iPhone 6's cameras (Orchard's t8010_isp
// driver: /dev/video0 rear, /dev/video1 front), which deliver NV12.
//
//   import v4l2
//   v4l2.sizes("/dev/video0")            # [(1920, 1080), (1280, 720), ...]
//   cam = v4l2.Capture("/dev/video0", 1280, 720, 30)   # path, size, fps
//   cam.width, cam.height, cam.stride    # what the driver settled on
//   cam.start(4)                         # 4 buffers; boots the camera
//   if cam.grab(200):                    # wait up to 200 ms; keeps the newest frame
//       cam.draw(fb, x, y, w, h, 90, False)     # into an fbdev.FB: fill the
//                                               # rectangle, turned 90 degrees
//                                               # clockwise, not mirrored
//       cam.draw(fb, x, y, w, h, 90, False, 2.0)      # the middle, at 2x
//       cam.save_jpeg("/data/p.jpg", 90, 90, False)   # quality, turn, mirror
//       cam.save_jpeg("/data/p.jpg", 90, 90, False, 2.0)   # the middle half
//       cam.luma()                       # mean brightness 0..255
//       cam.readinto(buf)                # the raw NV12 bytes
//       cam.stats(hist)                  # (mean, share of white, share of
//                                        # black, brightening the scene wants),
//                                        # and 64 columns of a histogram
//   cam.ctrl(id) / cam.ctrl(id, value)   # a V4L2 control
//   cam.stop()                           # powers the camera down
//   cam.close()
//
// A photo made of several frames (photo.h), worked on in the background:
//
//   p = v4l2.Photo(8)                    # of up to 8 frames
//   cam.grab(200); p.add(cam)            # as often as wanted
//   look = (0, .5, .1, 1.1, .8, 1.1, 0, 0)   # photo_look_t, in its order
//   p.save("/data/p.jpg", 95, 90, False, 1.0, look, exif)   # returns at once
//   p.busy()                             # still at it?
//   p.result()                           # (bytes, reference, frames merged,
//                                        # noise, gain, shift), or OSError
//   p.draw(fb, x, y, w, h, 90, False)    # the finished picture
//   p.close()                            # waits for the work to end
//   j = v4l2.Jpeg("/data/p.jpg", 2)      # a photo read back, at half its size
//   j.width, j.height, j.draw(fb, x, y, w, h, 0, False, 2.0, None, 0.1, 0), j.close()
//   v4l2.tables(look)                    # the look for the viewfinder: the
//                                        # last argument of cam.draw()
//
// JPEGs are written and read by the A8's own JPEG block if the kernel has a
// driver for it (hwjpeg.h), otherwise in software.
//
// draw() writes 32-bit pixels straight into the FB's buffer: call
// fb.dirty(x, y, w, h) after drawing into the screen's own FB.

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <linux/videodev2.h>

#include "py/runtime.h"
#include "py/mperrno.h"
#include "nv12.h"
#include "hwjpeg.h"
#include "photo.h"

#define MAX_BUFFERS 8

typedef struct _capture_obj_t {
    mp_obj_base_t base;
    int fd;
    int width, height, stride;
    size_t frame_size;
    int n_bufs;
    void *map[MAX_BUFFERS];
    size_t map_len[MAX_BUFFERS];
    int held;       // index of the dequeued buffer we show, -1 if none
    // The camera's buffers are uncached memory: reading one pixel by pixel,
    // out of order as a turned picture needs, takes four times as long as
    // copying the frame out in one go and working on the copy.
    uint8_t *copy;
    int copied;     // `copy` holds the held frame
    uint8_t *half;  // the held frame at half its size, if `halved`
    int halved;
    int streaming;
    uint32_t frames; // dequeued since start()
} capture_obj_t;

static const mp_obj_type_t capture_type;

static int xioctl(int fd, unsigned long req, void *arg) {
    int r;
    do {
        r = ioctl(fd, req, arg);
    } while (r < 0 && errno == EINTR);
    return r;
}

static capture_obj_t *get_cam(mp_obj_t self_in) {
    capture_obj_t *s = MP_OBJ_TO_PTR(self_in);
    if (s->fd < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("camera closed"));
    }
    return s;
}

// Capture(path, width, height, fps=30)
static mp_obj_t capture_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 3, 4, false);
    const char *path = mp_obj_str_get_str(args[0]);
    int fps = n_args > 3 ? mp_obj_get_int(args[3]) : 30;
    int fd = open(path, O_RDWR | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        mp_raise_OSError(errno);
    }
    struct v4l2_format fmt;
    memset(&fmt, 0, sizeof(fmt));
    fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    fmt.fmt.pix.width = mp_obj_get_int(args[1]);
    fmt.fmt.pix.height = mp_obj_get_int(args[2]);
    fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_NV12;
    fmt.fmt.pix.field = V4L2_FIELD_NONE;
    if (xioctl(fd, VIDIOC_S_FMT, &fmt) < 0) {
        int e = errno;
        close(fd);
        mp_raise_OSError(e);
    }
    if (fmt.fmt.pix.pixelformat != V4L2_PIX_FMT_NV12) {
        close(fd);
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("camera has no NV12"));
    }
    if (fps > 0) {
        struct v4l2_streamparm parm;
        memset(&parm, 0, sizeof(parm));
        parm.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        parm.parm.capture.timeperframe.numerator = 1;
        parm.parm.capture.timeperframe.denominator = fps;
        xioctl(fd, VIDIOC_S_PARM, &parm); // the driver picks the nearest rate
    }
    capture_obj_t *s = mp_obj_malloc(capture_obj_t, type);
    s->fd = fd;
    s->width = fmt.fmt.pix.width;
    s->height = fmt.fmt.pix.height;
    s->stride = fmt.fmt.pix.bytesperline ? (int)fmt.fmt.pix.bytesperline : s->width;
    s->frame_size = (size_t)s->stride * s->height * 3 / 2;
    s->n_bufs = 0;
    s->held = -1;
    s->copy = NULL;
    s->copied = 0;
    s->half = NULL;
    s->halved = 0;
    s->streaming = 0;
    s->frames = 0;
    return MP_OBJ_FROM_PTR(s);
}

static int queue_buffer(capture_obj_t *s, int index) {
    struct v4l2_buffer b;
    memset(&b, 0, sizeof(b));
    b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    b.memory = V4L2_MEMORY_MMAP;
    b.index = index;
    return xioctl(s->fd, VIDIOC_QBUF, &b);
}

// Stream off, buffers unmapped and given back (the driver then powers the
// camera down).
static void release_buffers(capture_obj_t *s) {
    if (s->streaming) {
        int type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        xioctl(s->fd, VIDIOC_STREAMOFF, &type);
        s->streaming = 0;
    }
    for (int i = 0; i < s->n_bufs; i++) {
        if (s->map[i] != NULL) {
            munmap(s->map[i], s->map_len[i]);
            s->map[i] = NULL;
        }
    }
    if (s->n_bufs) {
        struct v4l2_requestbuffers req;
        memset(&req, 0, sizeof(req));
        req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        req.memory = V4L2_MEMORY_MMAP;
        xioctl(s->fd, VIDIOC_REQBUFS, &req);
        s->n_bufs = 0;
    }
    s->held = -1;
    free(s->copy);
    s->copy = NULL;
    s->copied = 0;
    free(s->half);
    s->half = NULL;
    s->halved = 0;
}

// start(buffers=4)
static mp_obj_t capture_start(size_t n_args, const mp_obj_t *args) {
    capture_obj_t *s = get_cam(args[0]);
    int want = n_args > 1 ? mp_obj_get_int(args[1]) : 4;
    if (s->streaming) {
        return mp_const_none;
    }
    if (want < 3 || want > MAX_BUFFERS) {
        mp_raise_ValueError(MP_ERROR_TEXT("3 to 8 buffers"));
    }
    struct v4l2_requestbuffers req;
    memset(&req, 0, sizeof(req));
    req.count = want;
    req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    req.memory = V4L2_MEMORY_MMAP;
    if (xioctl(s->fd, VIDIOC_REQBUFS, &req) < 0) {
        mp_raise_OSError(errno);
    }
    int e = 0;
    s->n_bufs = req.count > MAX_BUFFERS ? MAX_BUFFERS : (int)req.count;
    for (int i = 0; i < s->n_bufs; i++) {
        s->map[i] = NULL;
    }
    for (int i = 0; i < s->n_bufs && !e; i++) {
        struct v4l2_buffer b;
        memset(&b, 0, sizeof(b));
        b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        b.memory = V4L2_MEMORY_MMAP;
        b.index = i;
        if (xioctl(s->fd, VIDIOC_QUERYBUF, &b) < 0) {
            e = errno;
            break;
        }
        if (b.length < s->frame_size) {
            e = EINVAL;
            break;
        }
        void *p = mmap(NULL, b.length, PROT_READ, MAP_SHARED, s->fd, b.m.offset);
        if (p == MAP_FAILED) {
            e = errno;
            break;
        }
        s->map[i] = p;
        s->map_len[i] = b.length;
        if (queue_buffer(s, i) < 0) {
            e = errno;
        }
    }
    if (!e) {
        int type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        if (xioctl(s->fd, VIDIOC_STREAMON, &type) < 0) {
            e = errno;
        }
    }
    if (e) {
        release_buffers(s);
        mp_raise_OSError(e);
    }
    s->streaming = 1;
    s->frames = 0;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(capture_start_obj, 1, 2, capture_start);

static mp_obj_t capture_stop(mp_obj_t self_in) {
    capture_obj_t *s = MP_OBJ_TO_PTR(self_in);
    if (s->fd >= 0) {
        release_buffers(s);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(capture_stop_obj, capture_stop);

static mp_obj_t capture_close(mp_obj_t self_in) {
    capture_obj_t *s = MP_OBJ_TO_PTR(self_in);
    if (s->fd >= 0) {
        release_buffers(s);
        close(s->fd);
        s->fd = -1;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(capture_close_obj, capture_close);

// grab(timeout_ms=0): take the newest frame the camera has finished, waiting
// up to timeout_ms for one. True if there is a new frame; the frame grabbed
// last stays the current one otherwise.
static mp_obj_t capture_grab(size_t n_args, const mp_obj_t *args) {
    capture_obj_t *s = get_cam(args[0]);
    int timeout = n_args > 1 ? mp_obj_get_int(args[1]) : 0;
    if (!s->streaming) {
        mp_raise_ValueError(MP_ERROR_TEXT("camera not started"));
    }
    if (timeout > 0) {
        struct pollfd p = { .fd = s->fd, .events = POLLIN };
        MP_THREAD_GIL_EXIT();
        int r = poll(&p, 1, timeout);
        MP_THREAD_GIL_ENTER();
        if (r < 0 && errno != EINTR) {
            mp_raise_OSError(errno);
        }
    }
    int got = 0;
    for (;;) {
        struct v4l2_buffer b;
        memset(&b, 0, sizeof(b));
        b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        b.memory = V4L2_MEMORY_MMAP;
        if (xioctl(s->fd, VIDIOC_DQBUF, &b) < 0) {
            if (errno == EAGAIN) {
                break;
            }
            mp_raise_OSError(errno);
        }
        if ((int)b.index >= s->n_bufs) {
            continue;
        }
        if ((b.flags & V4L2_BUF_FLAG_ERROR) || b.bytesused < s->frame_size) {
            queue_buffer(s, b.index); // a broken frame: back to the camera
            continue;
        }
        if (s->held >= 0) {
            queue_buffer(s, s->held);
        }
        s->held = b.index;
        s->copied = s->halved = 0;
        s->frames++;
        got = 1;
    }
    return mp_obj_new_bool(got);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(capture_grab_obj, 1, 2, capture_grab);

static void held_frame(capture_obj_t *s, nv12_frame_t *f) {
    if (s->held < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("no frame yet"));
    }
    if (!s->copied) {
        if (s->copy == NULL) {
            s->copy = malloc(s->frame_size);
            if (s->copy == NULL) {
                mp_raise_OSError(MP_ENOMEM);
            }
        }
        memcpy(s->copy, s->map[s->held], s->frame_size);
        s->copied = 1;
    }
    *f = (nv12_frame_t) { s->copy, s->width, s->height, s->stride, 0 };
}

// The held frame at half its size, straight from the camera's buffer.
static void held_half(capture_obj_t *s, nv12_frame_t *f) {
    if (s->held < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("no frame yet"));
    }
    int w = s->width / 2, h = s->height / 2;
    if (s->half == NULL && (s->half = malloc((size_t)w * h * 3)) == NULL) {
        mp_raise_OSError(MP_ENOMEM);
    }
    *f = (nv12_frame_t) { s->copied ? s->copy : s->map[s->held], s->width, s->height, s->stride, 0 };
    if (!s->halved) {
        nv12_half(f, s->half, f);
        s->halved = 1;
    }
    *f = (nv12_frame_t) { s->half, w, h, w, 1 };
}

// A zoom factor (1.0 and up) as 256ths.
static int get_zoom(mp_obj_t o) {
    mp_float_t z = mp_obj_get_float(o);
    return z < 1 ? 256 : z > 16 ? 16 * 256 : (int)(z * 256 + (mp_float_t)0.5);
}

static int get_rot(mp_obj_t o) {
    int rot = mp_obj_get_int(o);
    if (rot != 0 && rot != 90 && rot != 180 && rot != 270) {
        mp_raise_ValueError(MP_ERROR_TEXT("rot is 0, 90, 180 or 270"));
    }
    return rot;
}

typedef struct {
    uint8_t *p;
    int stride, w, h, rot, mirror, zoom, pan_x, pan_y;
    const uint8_t *tables;
} target_t;

static int get_pan(mp_obj_t o) {
    mp_float_t v = mp_obj_get_float(o);
    return (int)((v < -1 ? -1 : v > 1 ? 1 : v) * 65536);
}

// The arguments fb, x, y, w, h, rot=0, mirror=False, zoom=1.0, tables=None,
// pan_x=0, pan_y=0 (shares of the picture).
static void get_target(target_t *t, size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t dst;
    mp_get_buffer_raise(args[0], &dst, MP_BUFFER_WRITE);
    t->stride = mp_obj_get_int(mp_load_attr(args[0], MP_QSTR_stride));
    int x = mp_obj_get_int(args[1]), y = mp_obj_get_int(args[2]);
    t->w = mp_obj_get_int(args[3]);
    t->h = mp_obj_get_int(args[4]);
    t->rot = n_args > 5 ? get_rot(args[5]) : 0;
    t->mirror = n_args > 6 ? mp_obj_is_true(args[6]) : 0;
    t->zoom = n_args > 7 ? get_zoom(args[7]) : 256;
    t->tables = NULL;
    t->pan_x = n_args > 9 ? get_pan(args[9]) : 0;
    t->pan_y = n_args > 10 ? get_pan(args[10]) : 0;
    if (n_args > 8 && args[8] != mp_const_none) {
        mp_buffer_info_t tab;
        mp_get_buffer_raise(args[8], &tab, MP_BUFFER_READ);
        if (tab.len < 768) {
            mp_raise_ValueError(MP_ERROR_TEXT("tables are 768 bytes"));
        }
        t->tables = tab.buf;
    }
    if (x < 0 || y < 0 || t->w <= 0 || t->h <= 0 || t->stride < (x + t->w) * 4
        || (size_t)(y + t->h - 1) * t->stride + (size_t)(x + t->w) * 4 > dst.len) {
        mp_raise_ValueError(MP_ERROR_TEXT("rectangle outside the buffer"));
    }
    t->p = (uint8_t *)dst.buf + (size_t)y * t->stride + (size_t)x * 4;
}

// Whether a frame has more than two pixels for each of the target's.
static int is_large(const target_t *t, int width, int height) {
    int side = t->rot == 90 || t->rot == 270;
    int tw = side ? height : width, th = side ? width : height;
    return (int64_t)tw * 256 >= (int64_t)2 * t->w * t->zoom && (int64_t)th * 256 >= (int64_t)2 * t->h * t->zoom;
}

static void draw_frame(const nv12_frame_t *f, const target_t *t) {
    if (nv12_to_xrgb(f, t->p, t->stride, t->w, t->h, t->rot, t->mirror, t->zoom,
        t->pan_x, t->pan_y, t->tables) < 0) {
        mp_raise_OSError(MP_ENOMEM);
    }
}

// draw(fb, x, y, w, h, rot=0, mirror=False, zoom=1.0, tables=None, pan_x=0,
// pan_y=0): the
// current frame into a rectangle of an fbdev.FB (anything with .stride and a
// buffer of 32-bit pixels), scaled to fill it; at a zoom, its middle only.
static mp_obj_t capture_draw(size_t n_args, const mp_obj_t *args) {
    capture_obj_t *s = get_cam(args[0]);
    target_t t;
    get_target(&t, n_args - 1, args + 1);
    nv12_frame_t f;
    if (is_large(&t, s->width, s->height)) {
        held_half(s, &f);
    } else {
        held_frame(s, &f);
    }
    draw_frame(&f, &t);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(capture_draw_obj, 6, 12, capture_draw);

// save_jpeg(path, quality=90, rot=0, mirror=False, zoom=1.0) -> bytes written.
// At a zoom the picture is the frame's middle, so smaller.
static mp_obj_t capture_save_jpeg(size_t n_args, const mp_obj_t *args) {
    capture_obj_t *s = get_cam(args[0]);
    nv12_frame_t f;
    held_frame(s, &f);
    const char *path = mp_obj_str_get_str(args[1]);
    int quality = n_args > 2 ? mp_obj_get_int(args[2]) : 90;
    int rot = n_args > 3 ? get_rot(args[3]) : 0;
    int mirror = n_args > 4 ? mp_obj_is_true(args[4]) : 0;
    int zoom = n_args > 5 ? get_zoom(args[5]) : 256;
    FILE *out = fopen(path, "wb");
    if (out == NULL) {
        mp_raise_OSError(errno);
    }
    long n = hw_write_jpeg(&f, out, quality, rot, mirror, zoom, 0, NULL, 0);
    if (n < 0) {
        n = nv12_write_jpeg(&f, out, quality, rot, mirror, zoom, 0, NULL, 0);
    }
    int e = errno;
    if (fclose(out) != 0 && n >= 0) {
        n = -1;
        e = errno;
    }
    if (n < 0) {
        unlink(path);
        mp_raise_OSError(e);
    }
    return mp_obj_new_int(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(capture_save_jpeg_obj, 2, 6, capture_save_jpeg);

// How often each shade is in the current frame: every 8th pixel of every 8th
// row, from the copy at hand or from the camera's buffer.
static uint32_t count_shades(capture_obj_t *s, uint32_t *hist) {
    if (s->held < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("no frame yet"));
    }
    const uint8_t *data = s->copied ? s->copy : s->map[s->held];
    uint32_t n = 0;
    memset(hist, 0, 256 * sizeof(*hist));
    for (int y = 4; y < s->height; y += 8) {
        const uint8_t *row = data + (size_t)y * s->stride;
        for (int x = 4; x < s->width; x += 8) {
            hist[row[x]]++;
            n++;
        }
    }
    return n;
}

static mp_float_t mean_shade(const uint32_t *hist, uint32_t n) {
    uint64_t sum = 0;
    for (int i = 0; i < 256; i++) {
        sum += (uint64_t)hist[i] * i;
    }
    return n ? (mp_float_t)sum / n : 0;
}

// luma(): the current frame's mean brightness, 0..255 (every 8th pixel).
static mp_obj_t capture_luma(mp_obj_t self_in) {
    uint32_t hist[256], n = count_shades(get_cam(self_in), hist);
    return mp_obj_new_float(mean_shade(hist, n));
}
static MP_DEFINE_CONST_FUN_OBJ_1(capture_luma_obj, capture_luma);

// stats(columns=None) -> (mean 0..255, share of pixels that are white, share
// that are black, the gain a photo_look_t's 0 would pick). `columns`, a
// writable buffer, gets a histogram of as many columns as it has bytes, the
// highest at 255.
static mp_obj_t capture_stats(size_t n_args, const mp_obj_t *args) {
    uint32_t hist[256], n = count_shades(get_cam(args[0]), hist), white = 0, black = 0;
    for (int i = 0; i < 4; i++) {
        black += hist[i];
        white += hist[255 - i];
    }
    if (n_args > 1 && args[1] != mp_const_none) {
        mp_buffer_info_t b;
        mp_get_buffer_raise(args[1], &b, MP_BUFFER_WRITE);
        int cols = b.len > 256 ? 256 : (int)b.len;
        uint32_t top = 1, sum[256] = { 0 };
        for (int i = 0; i < 256 && cols; i++) {
            sum[i * cols / 256] += hist[i];
        }
        // the two ends may tower over the rest: they do not set the scale
        for (int i = 1; i < cols - 1; i++) {
            top = sum[i] > top ? sum[i] : top;
        }
        for (int i = 0; i < cols; i++) {
            ((uint8_t *)b.buf)[i] = sum[i] >= top ? 255 : (uint8_t)(sum[i] * 255ull / top);
        }
    }
    mp_obj_t t[4] = {
        mp_obj_new_float(mean_shade(hist, n)),
        mp_obj_new_float(n ? (mp_float_t)white / n : 0),
        mp_obj_new_float(n ? (mp_float_t)black / n : 0),
        mp_obj_new_float(photo_auto_gain(hist, n)),
    };
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(capture_stats_obj, 1, 2, capture_stats);

// readinto(buf): the current frame's NV12 bytes (rows cam.stride apart).
static mp_obj_t capture_readinto(mp_obj_t self_in, mp_obj_t buf_in) {
    capture_obj_t *s = get_cam(self_in);
    nv12_frame_t f;
    held_frame(s, &f);
    mp_buffer_info_t dst;
    mp_get_buffer_raise(buf_in, &dst, MP_BUFFER_WRITE);
    size_t n = dst.len < s->frame_size ? dst.len : s->frame_size;
    memcpy(dst.buf, f.data, n);
    return mp_obj_new_int_from_uint(n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(capture_readinto_obj, capture_readinto);

// ctrl(id) reads a control, ctrl(id, value) sets it.
static mp_obj_t capture_ctrl(size_t n_args, const mp_obj_t *args) {
    capture_obj_t *s = get_cam(args[0]);
    struct v4l2_control c;
    memset(&c, 0, sizeof(c));
    c.id = (uint32_t)mp_obj_get_int_truncated(args[1]);
    if (n_args > 2) {
        c.value = mp_obj_get_int(args[2]);
        if (xioctl(s->fd, VIDIOC_S_CTRL, &c) < 0) {
            mp_raise_OSError(errno);
        }
        return mp_const_none;
    }
    if (xioctl(s->fd, VIDIOC_G_CTRL, &c) < 0) {
        mp_raise_OSError(errno);
    }
    return mp_obj_new_int(c.value);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(capture_ctrl_obj, 2, 3, capture_ctrl);

static mp_obj_t capture_fileno(mp_obj_t self_in) {
    return mp_obj_new_int(get_cam(self_in)->fd);
}
static MP_DEFINE_CONST_FUN_OBJ_1(capture_fileno_obj, capture_fileno);

static void capture_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        dest[1] = MP_OBJ_SENTINEL; // read-only: fall back to the locals dict
        return;
    }
    capture_obj_t *s = MP_OBJ_TO_PTR(self_in);
    switch (attr) {
        case MP_QSTR_width: dest[0] = mp_obj_new_int(s->width); return;
        case MP_QSTR_height: dest[0] = mp_obj_new_int(s->height); return;
        case MP_QSTR_stride: dest[0] = mp_obj_new_int(s->stride); return;
        case MP_QSTR_frames: dest[0] = mp_obj_new_int_from_uint(s->frames); return;
        case MP_QSTR_streaming: dest[0] = mp_obj_new_bool(s->streaming); return;
        default: dest[1] = MP_OBJ_SENTINEL; return; // methods
    }
}

static const mp_rom_map_elem_t capture_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&capture_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&capture_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&capture_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_grab), MP_ROM_PTR(&capture_grab_obj) },
    { MP_ROM_QSTR(MP_QSTR_draw), MP_ROM_PTR(&capture_draw_obj) },
    { MP_ROM_QSTR(MP_QSTR_save_jpeg), MP_ROM_PTR(&capture_save_jpeg_obj) },
    { MP_ROM_QSTR(MP_QSTR_luma), MP_ROM_PTR(&capture_luma_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&capture_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_readinto), MP_ROM_PTR(&capture_readinto_obj) },
    { MP_ROM_QSTR(MP_QSTR_ctrl), MP_ROM_PTR(&capture_ctrl_obj) },
    { MP_ROM_QSTR(MP_QSTR_fileno), MP_ROM_PTR(&capture_fileno_obj) },
};
static MP_DEFINE_CONST_DICT(capture_locals, capture_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    capture_type,
    MP_QSTR_Capture,
    MP_TYPE_FLAG_NONE,
    make_new, capture_make_new,
    attr, capture_attr,
    locals_dict, &capture_locals
    );

// --- Photo ---------------------------------------------------------------

typedef struct _photo_obj_t {
    mp_obj_base_t base;
    int max, n;
    uint8_t *data[PHOTO_MAX_FRAMES];
    nv12_frame_t f[PHOTO_MAX_FRAMES];
    size_t size;            // of one frame's data
    uint8_t *out;           // the finished picture
    nv12_frame_t made;
    // for the worker
    pthread_t thread;
    int started, joined;
    volatile int working;
    char *path;
    int quality, rot, mirror, zoom, aspect;
    photo_look_t look;
    uint8_t *exif;
    size_t exif_len;
    long bytes;             // -1: failed, with `err`
    int err;
    photo_stats_t stats;
} photo_obj_t;

static void get_look(mp_obj_t o, photo_look_t *k) {
    mp_obj_t *v;
    size_t n;
    *k = photo_plain;
    if (o == mp_const_none) {
        return;
    }
    mp_obj_get_array(o, &n, &v);
    if (n != sizeof(*k) / sizeof(float)) {
        mp_raise_ValueError(MP_ERROR_TEXT("a look is 8 numbers"));
    }
    for (size_t i = 0; i < n; i++) {
        ((float *)k)[i] = (float)mp_obj_get_float(v[i]);
    }
}

// Photo(frames=8)
static mp_obj_t photo_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 0, 1, false);
    int max = n_args ? mp_obj_get_int(args[0]) : 8;
    if (max < 1 || max > PHOTO_MAX_FRAMES) {
        mp_raise_ValueError(MP_ERROR_TEXT("1 to 16 frames"));
    }
    photo_obj_t *p = mp_obj_malloc(photo_obj_t, type);
    memset((char *)p + sizeof(p->base), 0, sizeof(*p) - sizeof(p->base));
    p->max = max;
    return MP_OBJ_FROM_PTR(p);
}

static void photo_free_frames(photo_obj_t *p) {
    for (int i = 0; i < p->n; i++) {
        free(p->data[i]);
        p->data[i] = NULL;
    }
    p->n = 0;
}

// add(cam) -> frames so far: keep the camera's current frame.
static mp_obj_t photo_add(mp_obj_t self_in, mp_obj_t cam_in) {
    photo_obj_t *p = MP_OBJ_TO_PTR(self_in);
    if (!mp_obj_is_type(cam_in, &capture_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("a Capture"));
    }
    capture_obj_t *s = get_cam(cam_in);
    if (p->started || p->n >= p->max) {
        mp_raise_ValueError(MP_ERROR_TEXT("photo is full"));
    }
    if (s->held < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("no frame yet"));
    }
    if (p->n && (p->f[0].width != s->width || p->f[0].height != s->height)) {
        mp_raise_ValueError(MP_ERROR_TEXT("frames of two sizes"));
    }
    uint8_t *d = malloc(s->frame_size);
    if (d == NULL) {
        mp_raise_OSError(MP_ENOMEM);
    }
    memcpy(d, s->copied ? s->copy : s->map[s->held], s->frame_size);
    p->data[p->n] = d;
    p->f[p->n] = (nv12_frame_t) { d, s->width, s->height, s->stride, 0 };
    return MP_OBJ_NEW_SMALL_INT(++p->n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(photo_add_obj, photo_add);

static void *photo_work(void *arg) {
    photo_obj_t *p = arg;
    // below the viewfinder's and the screen's own work
    setpriority(PRIO_PROCESS, (id_t)syscall(SYS_gettid), 5);
    long n = -1;
    p->err = ENOMEM;
    if (photo_develop(p->f, p->n, &p->look, p->out, 2, &p->stats) == 0) {
        // under another name until it is whole
        size_t len = strlen(p->path);
        char *part = malloc(len + 6);
        FILE *out = NULL;
        if (part != NULL) {
            memcpy(part, p->path, len);
            memcpy(part + len, ".part", 6);
            out = fopen(part, "wb");
            p->err = errno;
        }
        if (out != NULL) {
            n = hw_write_jpeg(&p->made, out, p->quality, p->rot, p->mirror, p->zoom, p->aspect,
                p->exif, p->exif_len);
            if (n < 0) {
                n = nv12_write_jpeg(&p->made, out, p->quality, p->rot, p->mirror, p->zoom, p->aspect,
                    p->exif, p->exif_len);
            }
            p->err = errno;
            if (n >= 0 && (fflush(out) != 0 || fsync(fileno(out)) != 0)) {
                p->err = errno;
                n = -1;
            }
            if (fclose(out) != 0 && n >= 0) {
                p->err = errno;
                n = -1;
            }
            if (n >= 0 && rename(part, p->path) != 0) {
                p->err = errno;
                n = -1;
            }
            if (n < 0) {
                unlink(part);
            }
        }
        free(part);
    }
    p->bytes = n;
    __atomic_store_n(&p->working, 0, __ATOMIC_RELEASE);
    return NULL;
}

// save(path, quality=95, rot=0, mirror=False, zoom=1.0, look=None, exif=None,
// aspect=0): make the picture and write it, in the background. `aspect` cuts
// it to that many times as wide as high.
static mp_obj_t photo_save(size_t n_args, const mp_obj_t *args) {
    photo_obj_t *p = MP_OBJ_TO_PTR(args[0]);
    if (p->started || p->n == 0) {
        mp_raise_ValueError(MP_ERROR_TEXT(p->n ? "saved already" : "no frames"));
    }
    const char *path = mp_obj_str_get_str(args[1]);
    p->quality = n_args > 2 ? mp_obj_get_int(args[2]) : 95;
    p->rot = n_args > 3 ? get_rot(args[3]) : 0;
    p->mirror = n_args > 4 ? mp_obj_is_true(args[4]) : 0;
    p->zoom = n_args > 5 ? get_zoom(args[5]) : 256;
    get_look(n_args > 6 ? args[6] : mp_const_none, &p->look);
    mp_buffer_info_t e = { 0 };
    if (n_args > 7 && args[7] != mp_const_none) {
        mp_get_buffer_raise(args[7], &e, MP_BUFFER_READ);
    }
    p->aspect = n_args > 8 ? (int)(mp_obj_get_float(args[8]) * 256 + (mp_float_t)0.5) : 0;
    int w = p->f[0].width, h = p->f[0].height;
    p->out = malloc((size_t)w * h * 3 / 2);
    p->path = strdup(path);
    p->exif = e.len ? malloc(e.len) : NULL;
    if (p->out == NULL || p->path == NULL || (e.len && p->exif == NULL)) {
        mp_raise_OSError(MP_ENOMEM);
    }
    if (e.len) {
        memcpy(p->exif, e.buf, e.len);
    }
    p->exif_len = e.len;
    p->made = (nv12_frame_t) { p->out, w, h, w, 0 };
    p->working = 1;
    // the interpreter's signals are for its own threads
    sigset_t all, old;
    sigfillset(&all);
    pthread_sigmask(SIG_BLOCK, &all, &old);
    int err = pthread_create(&p->thread, NULL, photo_work, p);
    pthread_sigmask(SIG_SETMASK, &old, NULL);
    if (err) {
        p->working = 0;
        mp_raise_OSError(err);
    }
    p->started = 1;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(photo_save_obj, 2, 9, photo_save);

static void photo_join(photo_obj_t *p) {
    if (p->started && !p->joined) {
        pthread_join(p->thread, NULL);
        p->joined = 1;
        photo_free_frames(p);
    }
}

static mp_obj_t photo_busy(mp_obj_t self_in) {
    photo_obj_t *p = MP_OBJ_TO_PTR(self_in);
    return mp_obj_new_bool(__atomic_load_n(&p->working, __ATOMIC_ACQUIRE));
}
static MP_DEFINE_CONST_FUN_OBJ_1(photo_busy_obj, photo_busy);

// result() -> (bytes written, the reference frame's number, frames merged on
// average, noise of one frame, gain, shift in pixels). Waits for the end.
static mp_obj_t photo_result(mp_obj_t self_in) {
    photo_obj_t *p = MP_OBJ_TO_PTR(self_in);
    if (!p->started) {
        mp_raise_ValueError(MP_ERROR_TEXT("not saved yet"));
    }
    photo_join(p);
    if (p->bytes < 0) {
        mp_raise_OSError(p->err);
    }
    mp_obj_t t[6] = {
        mp_obj_new_int(p->bytes), mp_obj_new_int(p->stats.reference),
        mp_obj_new_float(p->stats.merged), mp_obj_new_float(p->stats.noise),
        mp_obj_new_float(p->stats.gain), mp_obj_new_float(p->stats.shift),
    };
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(photo_result_obj, photo_result);

// draw(fb, x, y, w, h, rot=0, mirror=False, zoom=1.0): the finished picture,
// or the newest frame before that.
static mp_obj_t photo_draw(size_t n_args, const mp_obj_t *args) {
    photo_obj_t *p = MP_OBJ_TO_PTR(args[0]);
    target_t t;
    get_target(&t, n_args - 1, args + 1);
    if (p->started && !p->working) {
        photo_join(p);
    }
    nv12_frame_t f;
    if (p->joined && p->bytes >= 0 && p->out != NULL) {
        f = p->made;
    } else if (p->n) {
        f = p->f[p->n - 1];
    } else {
        mp_raise_ValueError(MP_ERROR_TEXT("no frames"));
    }
    uint8_t *half = NULL;
    if (is_large(&t, f.width, f.height)) {
        half = malloc((size_t)(f.width / 2) * (f.height / 2) * 3);
        if (half != NULL) {
            nv12_half(&f, half, &f);
        }
    }
    int r = nv12_to_xrgb(&f, t.p, t.stride, t.w, t.h, t.rot, t.mirror, t.zoom, t.pan_x, t.pan_y, t.tables);
    free(half);
    if (r < 0) {
        mp_raise_OSError(MP_ENOMEM);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(photo_draw_obj, 6, 12, photo_draw);

static mp_obj_t photo_close(mp_obj_t self_in) {
    photo_obj_t *p = MP_OBJ_TO_PTR(self_in);
    photo_join(p);
    photo_free_frames(p);
    free(p->out);
    free(p->path);
    free(p->exif);
    p->out = p->exif = NULL;
    p->path = NULL;
    p->started = 1; // and stays shut
    p->joined = 1;
    p->bytes = -1;
    p->err = EBADF;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(photo_close_obj, photo_close);

static const mp_rom_map_elem_t photo_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_add), MP_ROM_PTR(&photo_add_obj) },
    { MP_ROM_QSTR(MP_QSTR_save), MP_ROM_PTR(&photo_save_obj) },
    { MP_ROM_QSTR(MP_QSTR_busy), MP_ROM_PTR(&photo_busy_obj) },
    { MP_ROM_QSTR(MP_QSTR_result), MP_ROM_PTR(&photo_result_obj) },
    { MP_ROM_QSTR(MP_QSTR_draw), MP_ROM_PTR(&photo_draw_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&photo_close_obj) },
};
static MP_DEFINE_CONST_DICT(photo_locals, photo_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    photo_type,
    MP_QSTR_Photo,
    MP_TYPE_FLAG_NONE,
    make_new, photo_make_new,
    locals_dict, &photo_locals
    );

// --- Jpeg ----------------------------------------------------------------

typedef struct _jpeg_obj_t {
    mp_obj_base_t base;
    nv12_frame_t f;
    uint8_t *data;
} jpeg_obj_t;

// Jpeg(path, scale=1): a photo from a file, at 1/scale of its size.
static mp_obj_t jpeg_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 1, 2, false);
    int scale = n_args > 1 ? mp_obj_get_int(args[1]) : 1;
    FILE *in = fopen(mp_obj_str_get_str(args[0]), "rb");
    if (in == NULL) {
        mp_raise_OSError(errno);
    }
    fseek(in, 0, SEEK_END);
    long len = ftell(in);
    rewind(in);
    uint8_t *file = len > 0 && len < 64 << 20 ? malloc((size_t)len) : NULL;
    int ok = file != NULL && fread(file, 1, (size_t)len, in) == (size_t)len;
    fclose(in);
    nv12_frame_t f;
    uint8_t *data = NULL;
    int e = ok ? 0 : EIO;
    if (ok && hw_read_jpeg(file, (size_t)len, scale, &f, &data) < 0
        && nv12_read_jpeg(file, (size_t)len, scale, &f, &data) < 0) {
        e = errno;
    }
    free(file);
    if (e) {
        mp_raise_OSError(e);
    }
    jpeg_obj_t *j = mp_obj_malloc(jpeg_obj_t, type);
    j->f = f;
    j->data = data;
    return MP_OBJ_FROM_PTR(j);
}

// draw(fb, x, y, w, h, rot=0, mirror=False, zoom=1.0, tables=None, pan_x=0,
// pan_y=0)
static mp_obj_t jpeg_draw(size_t n_args, const mp_obj_t *args) {
    jpeg_obj_t *j = MP_OBJ_TO_PTR(args[0]);
    target_t t;
    get_target(&t, n_args - 1, args + 1);
    if (j->data == NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("closed"));
    }
    draw_frame(&j->f, &t);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(jpeg_draw_obj, 6, 12, jpeg_draw);

static mp_obj_t jpeg_close(mp_obj_t self_in) {
    jpeg_obj_t *j = MP_OBJ_TO_PTR(self_in);
    free(j->data);
    j->data = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(jpeg_close_obj, jpeg_close);

static void jpeg_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    jpeg_obj_t *j = MP_OBJ_TO_PTR(self_in);
    if (dest[0] == MP_OBJ_NULL && attr == MP_QSTR_width) {
        dest[0] = mp_obj_new_int(j->f.width);
    } else if (dest[0] == MP_OBJ_NULL && attr == MP_QSTR_height) {
        dest[0] = mp_obj_new_int(j->f.height);
    } else {
        dest[1] = MP_OBJ_SENTINEL;
    }
}

static const mp_rom_map_elem_t jpeg_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_draw), MP_ROM_PTR(&jpeg_draw_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&jpeg_close_obj) },
};
static MP_DEFINE_CONST_DICT(jpeg_locals, jpeg_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    jpeg_type,
    MP_QSTR_Jpeg,
    MP_TYPE_FLAG_NONE,
    make_new, jpeg_make_new,
    attr, jpeg_attr,
    locals_dict, &jpeg_locals
    );

// tables(look) -> 768 bytes for draw(): how the look changes luma, Cb and Cr.
static mp_obj_t v4l2_tables(mp_obj_t look_in) {
    photo_look_t k;
    get_look(look_in, &k);
    uint8_t t[768];
    photo_tables(&k, t, t + 256, t + 512);
    return mp_obj_new_bytes(t, sizeof(t));
}
static MP_DEFINE_CONST_FUN_OBJ_1(v4l2_tables_obj, v4l2_tables);

// sizes(path) -> [(width, height), ...]: the NV12 frame sizes a camera offers.
static mp_obj_t v4l2_sizes(mp_obj_t path_in) {
    int fd = open(mp_obj_str_get_str(path_in), O_RDWR | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        mp_raise_OSError(errno);
    }
    mp_obj_t list = mp_obj_new_list(0, NULL);
    for (int i = 0; i < 64; i++) {
        struct v4l2_frmsizeenum fs;
        memset(&fs, 0, sizeof(fs));
        fs.index = i;
        fs.pixel_format = V4L2_PIX_FMT_NV12;
        if (xioctl(fd, VIDIOC_ENUM_FRAMESIZES, &fs) < 0) {
            break;
        }
        if (fs.type != V4L2_FRMSIZE_TYPE_DISCRETE) {
            break;
        }
        mp_obj_t pair[2] = {
            mp_obj_new_int(fs.discrete.width), mp_obj_new_int(fs.discrete.height),
        };
        mp_obj_list_append(list, mp_obj_new_tuple(2, pair));
    }
    close(fd);
    return list;
}
static MP_DEFINE_CONST_FUN_OBJ_1(v4l2_sizes_obj, v4l2_sizes);

static const mp_rom_map_elem_t v4l2_module_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_v4l2) },
    { MP_ROM_QSTR(MP_QSTR_Capture), MP_ROM_PTR(&capture_type) },
    { MP_ROM_QSTR(MP_QSTR_Jpeg), MP_ROM_PTR(&jpeg_type) },
    { MP_ROM_QSTR(MP_QSTR_Photo), MP_ROM_PTR(&photo_type) },
    { MP_ROM_QSTR(MP_QSTR_sizes), MP_ROM_PTR(&v4l2_sizes_obj) },
    { MP_ROM_QSTR(MP_QSTR_tables), MP_ROM_PTR(&v4l2_tables_obj) },
};
static MP_DEFINE_CONST_DICT(v4l2_module_globals, v4l2_module_table);

const mp_obj_module_t v4l2_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&v4l2_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_v4l2, v4l2_user_cmodule);
