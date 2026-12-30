// The camera's pictures as H.264, without the CPU touching a pixel: the ISP
// (t8010_isp) writes each frame into a buffer that the A8's video encoder
// (apple-ave) reads itself (V4L2 dma-buf export and import).
#ifndef VIDEO_H
#define VIDEO_H

#include <stddef.h>
#include <stdint.h>

#define CAM_BUFS 6
#define ENC_BUFS 6

typedef struct {
    const uint8_t *data;    // Annex B; a key frame starts with SPS and PPS
    size_t len;
    int key;
    int64_t taken_us;       // CLOCK_MONOTONIC, when the sensor's frame arrived
    int64_t ready_us;       // when its H.264 did
} video_unit_t;

typedef struct {
    int width, height, fps;
    int bitrate;            // bits a second
    int gop;                // frames from one key frame to the next
    int front;              // the front camera
    int min_fps;            // how slow a dim scene may make it; 0: leave it
} video_conf_t;

typedef struct {
    int cam, enc;
    int width, height, stride;
    int n_cam;
    int dmabuf[CAM_BUFS];
    size_t cam_size[CAM_BUFS];
    int at_enc[CAM_BUFS];
    const uint8_t *cam_map[CAM_BUFS];       // uncached memory: read it row after row, and once
    uint8_t *out[ENC_BUFS];
    size_t out_size[ENC_BUFS];
    uint32_t last_seq;
    // counted for whoever asks
    unsigned frames, lost, skipped, errors;
    // Called with every frame (NV12, stride apart) if set, while the encoder
    // reads it too.
    void (*look)(const uint8_t *frame);
} video_t;

int64_t now_us(void);

// A V4L2 device by the start of its name in sysfs, opened; -1 if there is none.
int video_device(const char *name);

// Both running, or -1 with errno, and *what says which step it was.
int video_open(video_t *v, const video_conf_t *c, const char **what);
void video_close(video_t *v);

// The descriptors to poll (POLLIN), and what to call then: it moves frames on
// and hands every finished one to `unit`. -1: the camera or the encoder died.
void video_fds(const video_t *v, int fds[2]);
int video_step(video_t *v, void (*unit)(void *arg, const video_unit_t *u), void *arg);

// Degrees clockwise that stand a picture upright when the phone is; -1: unknown.
int video_rotation(const video_t *v);

void video_key(video_t *v);                 // a key frame next
int video_bitrate(video_t *v, int bitrate); // takes effect at the next frame
int video_ctrl(int fd, unsigned id, int value);

#endif
