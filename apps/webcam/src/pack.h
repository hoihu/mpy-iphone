// One picture's H.264, and how it goes on the wire: as fragments of an MP4
// (browsers) or as RTP packets (RTSP players).
#ifndef PACK_H
#define PACK_H

#include <stddef.h>
#include <stdint.h>

#define NALS 40

typedef struct {
    int key;
    int sound;                          // AAC, all of data; none of the NAL units
    int64_t t_us;                       // when it was taken
    int64_t at48;                       // sound: the same in 1/48000 s, to the sample
    int n;                              // NAL units, without start codes
    uint32_t at[NALS], size[NALS];
    uint32_t len;
    uint8_t data[];
} unit_t;

// A copy of an access unit in Annex B form, its NAL units found; NULL if there
// is no picture in it or no memory. free() it.
unit_t *unit_new(const uint8_t *data, size_t len, int key, int64_t t_us);

unit_t *unit_sound(const uint8_t *data, size_t len, int64_t at48);

typedef struct {
    uint8_t sps[128], pps[64];
    int sps_len, pps_len;
    int width, height;
} params_t;

// The parameter sets of a key frame. 1: they are others than before.
int params_take(params_t *p, const unit_t *u, int width, int height);

typedef struct {                        // bytes to send
    uint8_t *p;
    size_t len, at, cap;
} buf_t;

int buf_room(buf_t *b, size_t more);    // 0, or -1 without memory
int buf_add(buf_t *b, const void *p, size_t n);
int buf_say(buf_t *b, const char *fmt, ...) __attribute__((format(printf, 2, 3)));

int mp4_head(buf_t *b, const params_t *p, int sound);
// t and dur in 1/90000 s
int mp4_unit(buf_t *b, const unit_t *u, uint32_t number, uint64_t t, uint32_t dur);
// t in 1/48000 s
int mp4_sound(buf_t *b, const unit_t *u, uint32_t number, uint64_t t);

typedef struct {
    uint16_t seq;
    uint32_t ssrc, packets, octets;
} rtp_t;

// Hands every packet of the picture to send(); -1 as soon as that does.
int rtp_unit(rtp_t *r, const unit_t *u, uint32_t t, int (*send)(void *arg, const uint8_t *p, size_t n), void *arg);
size_t rtp_report(const rtp_t *r, uint8_t out[28], int64_t wall_us, uint32_t t);

void base64(char *out, const uint8_t *p, int n);    // out: 4 * ((n + 2) / 3) + 1

#endif
