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
//   cam.ctrl(id) / cam.ctrl(id, value)   # a V4L2 control
//   cam.stop()                           # powers the camera down
//   cam.close()
//
// draw() writes 32-bit pixels straight into the FB's buffer: call
// fb.dirty(x, y, w, h) after drawing into the screen's own FB.

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <linux/videodev2.h>

#include "py/runtime.h"
#include "py/mperrno.h"
#include "nv12.h"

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
        s->copied = 0;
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
    f->data = s->copy;
    f->width = s->width;
    f->height = s->height;
    f->stride = s->stride;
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

// draw(fb, x, y, w, h, rot=0, mirror=False, zoom=1.0): the current frame
// into a rectangle of an fbdev.FB (anything with .stride and a buffer of
// 32-bit pixels), scaled to fill it; at a zoom, its middle only.
static mp_obj_t capture_draw(size_t n_args, const mp_obj_t *args) {
    capture_obj_t *s = get_cam(args[0]);
    nv12_frame_t f;
    held_frame(s, &f);
    mp_buffer_info_t dst;
    mp_get_buffer_raise(args[1], &dst, MP_BUFFER_WRITE);
    int stride = mp_obj_get_int(mp_load_attr(args[1], MP_QSTR_stride));
    int x = mp_obj_get_int(args[2]), y = mp_obj_get_int(args[3]);
    int w = mp_obj_get_int(args[4]), h = mp_obj_get_int(args[5]);
    int rot = n_args > 6 ? get_rot(args[6]) : 0;
    int mirror = n_args > 7 ? mp_obj_is_true(args[7]) : 0;
    int zoom = n_args > 8 ? get_zoom(args[8]) : 256;
    if (x < 0 || y < 0 || w <= 0 || h <= 0 || stride < (x + w) * 4
        || (size_t)(y + h - 1) * stride + (size_t)(x + w) * 4 > dst.len) {
        mp_raise_ValueError(MP_ERROR_TEXT("rectangle outside the buffer"));
    }
    uint8_t *p = (uint8_t *)dst.buf + (size_t)y * stride + (size_t)x * 4;
    if (nv12_to_xrgb(&f, p, stride, w, h, rot, mirror, zoom) < 0) {
        mp_raise_OSError(MP_ENOMEM);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(capture_draw_obj, 6, 9, capture_draw);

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
    long n = nv12_write_jpeg(&f, out, quality, rot, mirror, zoom);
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

// luma(): the current frame's mean brightness, 0..255 (every 8th pixel).
static mp_obj_t capture_luma(mp_obj_t self_in) {
    capture_obj_t *s = get_cam(self_in);
    nv12_frame_t f;
    held_frame(s, &f);
    uint64_t sum = 0;
    uint32_t n = 0;
    for (int y = 4; y < f.height; y += 8) {
        const uint8_t *row = f.data + (size_t)y * f.stride;
        for (int x = 4; x < f.width; x += 8) {
            sum += row[x];
            n++;
        }
    }
    return mp_obj_new_float(n ? (mp_float_t)sum / n : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_1(capture_luma_obj, capture_luma);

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
    { MP_ROM_QSTR(MP_QSTR_sizes), MP_ROM_PTR(&v4l2_sizes_obj) },
};
static MP_DEFINE_CONST_DICT(v4l2_module_globals, v4l2_module_table);

const mp_obj_module_t v4l2_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&v4l2_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_v4l2, v4l2_user_cmodule);
