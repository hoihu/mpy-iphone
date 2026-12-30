// See video.h.
#include "video.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#include <linux/videodev2.h>

#define CAM V4L2_BUF_TYPE_VIDEO_CAPTURE
#define RAW V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE       // into the encoder
#define COD V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE      // out of it
#define CID_AE_MIN_FPS (V4L2_CID_USER_BASE | 0x1f02)    // t8010_isp's own (kernel/patches)

int64_t now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

static int xioctl(int fd, unsigned long req, void *arg) {
    int r;
    do {
        r = ioctl(fd, req, arg);
    } while (r < 0 && errno == EINTR);
    return r;
}

int video_ctrl(int fd, unsigned id, int value) {
    struct v4l2_control c = { id, value };
    return xioctl(fd, VIDIOC_S_CTRL, &c);
}

int video_rotation(const video_t *v) {
    struct v4l2_control c = { V4L2_CID_CAMERA_SENSOR_ROTATION, 0 };
    return xioctl(v->cam, VIDIOC_G_CTRL, &c) < 0 ? -1 : (360 - c.value) % 360;
}

// By the driver and card names, which every V4L2 device has to say.
int video_device(const char *name) {
    DIR *d = opendir("/dev");
    int found = -1;
    if (d == NULL) {
        return -1;
    }
    for (struct dirent *e; found < 0 && (e = readdir(d)) != NULL;) {
        char path[300];
        struct v4l2_capability cap;
        if (strncmp(e->d_name, "video", 5) != 0) {
            continue;
        }
        snprintf(path, sizeof(path), "/dev/%s", e->d_name);
        int fd = open(path, O_RDWR | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0) {
            continue;
        }
        if (xioctl(fd, VIDIOC_QUERYCAP, &cap) == 0
            && (strstr((char *)cap.driver, name) != NULL || strstr((char *)cap.card, name) != NULL)) {
            found = fd;
        } else {
            close(fd);
        }
    }
    closedir(d);
    if (found < 0) {
        errno = ENODEV;
    }
    return found;
}

static int queue_out(video_t *v, int i) {
    struct v4l2_plane p = { .length = (unsigned)v->out_size[i] };
    struct v4l2_buffer b = { .type = COD, .memory = V4L2_MEMORY_MMAP, .index = (unsigned)i, .length = 1, .m.planes = &p };
    return xioctl(v->enc, VIDIOC_QBUF, &b);
}

static int queue_cam(video_t *v, int i) {
    struct v4l2_buffer b = { .type = CAM, .memory = V4L2_MEMORY_MMAP, .index = (unsigned)i };
    return xioctl(v->cam, VIDIOC_QBUF, &b);
}

int video_open(video_t *v, const video_conf_t *c, const char **what) {
#define STEP(name, call) do { *what = name; if ((call) < 0) { goto failed; } } while (0)
    memset(v, 0, sizeof(*v));
    v->cam = v->enc = -1;
    memset(v->dmabuf, -1, sizeof(v->dmabuf));

    STEP("camera", v->cam = open(c->front ? "/dev/video1" : "/dev/video0", O_RDWR | O_NONBLOCK | O_CLOEXEC));
    STEP("encoder", v->enc = video_device("apple-ave"));

    struct v4l2_format f = { .type = CAM };
    f.fmt.pix.width = (unsigned)c->width;
    f.fmt.pix.height = (unsigned)c->height;
    f.fmt.pix.pixelformat = V4L2_PIX_FMT_NV12;
    STEP("camera format", xioctl(v->cam, VIDIOC_S_FMT, &f));
    v->width = (int)f.fmt.pix.width;
    v->height = (int)f.fmt.pix.height;
    v->stride = (int)f.fmt.pix.bytesperline;
    struct v4l2_streamparm sp = { .type = CAM };
    sp.parm.capture.timeperframe = (struct v4l2_fract){ 1, (unsigned)c->fps };
    xioctl(v->cam, VIDIOC_S_PARM, &sp);
    if (c->min_fps > 0) {
        video_ctrl(v->cam, CID_AE_MIN_FPS, c->min_fps);     // (a kernel without it: as it is)
    }

    // the encoder: what comes out, then what goes in
    struct v4l2_format o = { .type = COD };
    o.fmt.pix_mp.width = (unsigned)v->width;
    o.fmt.pix_mp.height = (unsigned)v->height;
    o.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_H264;
    o.fmt.pix_mp.num_planes = 1;
    STEP("encoder format", xioctl(v->enc, VIDIOC_S_FMT, &o));
    struct v4l2_format r = { .type = RAW };
    r.fmt.pix_mp.width = (unsigned)v->width;
    r.fmt.pix_mp.height = (unsigned)v->height;
    r.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12;
    r.fmt.pix_mp.num_planes = 1;
    r.fmt.pix_mp.plane_fmt[0].bytesperline = (unsigned)v->stride;
    r.fmt.pix_mp.colorspace = f.fmt.pix.colorspace;
    r.fmt.pix_mp.ycbcr_enc = (uint8_t)f.fmt.pix.ycbcr_enc;
    r.fmt.pix_mp.quantization = (uint8_t)f.fmt.pix.quantization;
    r.fmt.pix_mp.xfer_func = (uint8_t)f.fmt.pix.xfer_func;
    STEP("encoder source format", xioctl(v->enc, VIDIOC_S_FMT, &r));
    if ((int)r.fmt.pix_mp.plane_fmt[0].bytesperline != v->stride || (int)r.fmt.pix_mp.width != v->width
        || (int)r.fmt.pix_mp.height != v->height) {
        errno = EINVAL;
        *what = "encoder's rows are not the camera's";
        goto failed;
    }
    memset(&sp, 0, sizeof(sp));
    sp.type = RAW;
    sp.parm.output.timeperframe = (struct v4l2_fract){ 1, (unsigned)c->fps };
    STEP("encoder rate", xioctl(v->enc, VIDIOC_S_PARM, &sp));
    static const struct { unsigned id; int value; } fixed[] = {
        { V4L2_CID_MPEG_VIDEO_FRAME_RC_ENABLE, 1 },
        { V4L2_CID_MPEG_VIDEO_BITRATE_MODE, V4L2_MPEG_VIDEO_BITRATE_MODE_CBR },
        { V4L2_CID_MPEG_VIDEO_B_FRAMES, 0 },                // they would cost a frame of delay each
        { V4L2_CID_MPEG_VIDEO_PREPEND_SPSPPS_TO_IDR, 1 },   // a viewer may start at any key frame
        { V4L2_CID_MPEG_VIDEO_H264_PROFILE, V4L2_MPEG_VIDEO_H264_PROFILE_HIGH },
        { V4L2_CID_MPEG_VIDEO_H264_LEVEL, V4L2_MPEG_VIDEO_H264_LEVEL_4_0 },
    };
    for (size_t i = 0; i < sizeof(fixed) / sizeof(fixed[0]); i++) {
        STEP("encoder setting", video_ctrl(v->enc, fixed[i].id, fixed[i].value));
    }
    STEP("encoder bit rate", video_ctrl(v->enc, V4L2_CID_MPEG_VIDEO_BITRATE, c->bitrate));
    STEP("encoder key frames", video_ctrl(v->enc, V4L2_CID_MPEG_VIDEO_GOP_SIZE, c->gop));

    // The camera's buffers, as big as the encoder wants them: it reads whole
    // macroblock rows, for 1080 lines 8 more than there are.
    size_t need = r.fmt.pix_mp.plane_fmt[0].sizeimage;
    struct v4l2_create_buffers cb = { .count = CAM_BUFS, .memory = V4L2_MEMORY_MMAP, .format = f };
    if (cb.format.fmt.pix.sizeimage < need) {
        cb.format.fmt.pix.sizeimage = (unsigned)need;
    }
    STEP("camera buffers", xioctl(v->cam, VIDIOC_CREATE_BUFS, &cb));
    v->n_cam = (int)cb.count;
    for (int i = 0; i < v->n_cam; i++) {
        struct v4l2_buffer b = { .type = CAM, .memory = V4L2_MEMORY_MMAP, .index = (unsigned)i };
        STEP("camera buffer", xioctl(v->cam, VIDIOC_QUERYBUF, &b));
        v->cam_size[i] = b.length;
        void *m = mmap(NULL, b.length, PROT_READ, MAP_SHARED, v->cam, b.m.offset);
        if (m == MAP_FAILED) {
            goto failed;
        }
        v->cam_map[i] = m;
        struct v4l2_exportbuffer e = { .type = CAM, .index = (unsigned)i, .flags = O_RDWR | O_CLOEXEC };
        STEP("camera buffer's export", xioctl(v->cam, VIDIOC_EXPBUF, &e));
        v->dmabuf[i] = e.fd;
    }
    struct v4l2_requestbuffers rq = { .count = (unsigned)v->n_cam, .type = RAW, .memory = V4L2_MEMORY_DMABUF };
    STEP("encoder's import", xioctl(v->enc, VIDIOC_REQBUFS, &rq));
    if ((int)rq.count < v->n_cam) {
        errno = ENOMEM;
        goto failed;
    }
    rq = (struct v4l2_requestbuffers){ .count = ENC_BUFS, .type = COD, .memory = V4L2_MEMORY_MMAP };
    STEP("encoder buffers", xioctl(v->enc, VIDIOC_REQBUFS, &rq));
    for (int i = 0; i < ENC_BUFS && i < (int)rq.count; i++) {
        struct v4l2_plane p = { 0 };
        struct v4l2_buffer b = { .type = COD, .memory = V4L2_MEMORY_MMAP, .index = (unsigned)i, .length = 1, .m.planes = &p };
        STEP("encoder buffer", xioctl(v->enc, VIDIOC_QUERYBUF, &b));
        v->out_size[i] = p.length;
        void *m = mmap(NULL, p.length, PROT_READ | PROT_WRITE, MAP_SHARED, v->enc, p.m.mem_offset);
        if (m == MAP_FAILED) {
            goto failed;
        }
        v->out[i] = m;
        STEP("encoder buffer's place", queue_out(v, i));
    }
    int t = COD;
    STEP("encoder start", xioctl(v->enc, VIDIOC_STREAMON, &t));
    t = RAW;
    STEP("encoder start", xioctl(v->enc, VIDIOC_STREAMON, &t));
    for (int i = 0; i < v->n_cam; i++) {
        STEP("camera buffer's place", queue_cam(v, i));
    }
    t = CAM;
    STEP("camera start", xioctl(v->cam, VIDIOC_STREAMON, &t));
    *what = "";
    return 0;
failed:;
    int e = errno;
    video_close(v);
    errno = e;
    return -1;
#undef STEP
}

void video_close(video_t *v) {
    int t = CAM;
    if (v->cam >= 0) {
        xioctl(v->cam, VIDIOC_STREAMOFF, &t);
    }
    if (v->enc >= 0) {
        t = RAW;
        xioctl(v->enc, VIDIOC_STREAMOFF, &t);
        t = COD;
        xioctl(v->enc, VIDIOC_STREAMOFF, &t);
    }
    for (int i = 0; i < ENC_BUFS; i++) {
        if (v->out[i] != NULL) {
            munmap(v->out[i], v->out_size[i]);
            v->out[i] = NULL;
        }
    }
    if (v->enc >= 0) {      // it lets go of the camera's buffers first
        close(v->enc);
        v->enc = -1;
    }
    for (int i = 0; i < CAM_BUFS; i++) {
        if (v->dmabuf[i] >= 0) {
            close(v->dmabuf[i]);
            v->dmabuf[i] = -1;
        }
        if (v->cam_map[i] != NULL) {
            munmap((void *)v->cam_map[i], v->cam_size[i]);
            v->cam_map[i] = NULL;
        }
    }
    if (v->cam >= 0) {
        close(v->cam);
        v->cam = -1;
    }
}

void video_fds(const video_t *v, int fds[2]) {
    fds[0] = v->cam;
    fds[1] = v->enc;
}

int video_step(video_t *v, void (*unit)(void *arg, const video_unit_t *u), void *arg) {
    // the camera's new frames go to the encoder
    for (;;) {
        struct v4l2_buffer b = { .type = CAM, .memory = V4L2_MEMORY_MMAP };
        if (xioctl(v->cam, VIDIOC_DQBUF, &b) < 0) {
            if (errno == EAGAIN) {
                break;
            }
            return -1;
        }
        if (v->frames && b.sequence > v->last_seq + 1) {
            v->lost += b.sequence - v->last_seq - 1;
        }
        v->last_seq = b.sequence;
        v->frames++;
        int i = (int)b.index;
        if (b.flags & V4L2_BUF_FLAG_ERROR) {
            v->errors++;
            if (queue_cam(v, i) < 0) {
                return -1;
            }
            continue;
        }
        struct v4l2_plane p = { .length = (unsigned)v->cam_size[i], .m.fd = v->dmabuf[i],
                                .bytesused = (unsigned)(v->stride * v->height * 3 / 2) };
        struct v4l2_buffer q = { .type = RAW, .memory = V4L2_MEMORY_DMABUF, .index = (unsigned)i, .length = 1,
                                 .field = V4L2_FIELD_NONE, .timestamp = b.timestamp, .m.planes = &p };
        if (xioctl(v->enc, VIDIOC_QBUF, &q) < 0) {
            return -1;
        }
        v->at_enc[i] = 1;
        if (v->look != NULL) {
            v->look(v->cam_map[i]);
        }
    }
    // frames it has read go back to the camera
    for (;;) {
        struct v4l2_plane p = { 0 };
        struct v4l2_buffer b = { .type = RAW, .memory = V4L2_MEMORY_DMABUF, .length = 1, .m.planes = &p };
        if (xioctl(v->enc, VIDIOC_DQBUF, &b) < 0) {
            if (errno == EAGAIN) {
                break;
            }
            return -1;
        }
        v->at_enc[b.index] = 0;
        if (queue_cam(v, (int)b.index) < 0) {
            return -1;
        }
    }
    // and what has become of them goes to the caller
    for (;;) {
        struct v4l2_plane p = { 0 };
        struct v4l2_buffer b = { .type = COD, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = &p };
        if (xioctl(v->enc, VIDIOC_DQBUF, &b) < 0) {
            if (errno == EAGAIN) {
                break;
            }
            return -1;
        }
        if ((b.flags & V4L2_BUF_FLAG_ERROR) || p.bytesused == 0) {
            v->errors++;
        } else if (unit != NULL) {
            video_unit_t u = {
                .data = v->out[b.index], .len = p.bytesused, .key = (b.flags & V4L2_BUF_FLAG_KEYFRAME) != 0,
                .taken_us = (int64_t)b.timestamp.tv_sec * 1000000 + b.timestamp.tv_usec, .ready_us = now_us(),
            };
            unit(arg, &u);
        }
        if (queue_out(v, (int)b.index) < 0) {
            return -1;
        }
    }
    return 0;
}

void video_key(video_t *v) {
    video_ctrl(v->enc, V4L2_CID_MPEG_VIDEO_FORCE_KEY_FRAME, 1);
}

int video_bitrate(video_t *v, int bitrate) {
    return video_ctrl(v->enc, V4L2_CID_MPEG_VIDEO_BITRATE, bitrate);
}
