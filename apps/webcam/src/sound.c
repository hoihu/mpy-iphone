// See sound.h.
#include "sound.h"

#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <poll.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include <fdk-aac/aacenc_lib.h>
#include <sound/asound.h>

#define DEVICE "/dev/snd/pcmC0D1c"
#define SLOTS 8             // of the bus they share with the speaker: 4 bottom, 5 front, 6 back
#define PERIOD 512          // samples a step, 10.7 ms
#define PERIODS 16
#define BITRATE 64000
#define SETTLE 24           // steps until the clock is known
#define LOUDEST 16.0f       // what a quiet room is amplified by, at most (24 dB)

static pthread_t thread;
static int running, wake[2] = { -1, -1 }, out[2] = { -1, -1 }, pcm = -1, fake;
static atomic_int slot = 6;

static int64_t clock_samples(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * SOUND_RATE + (int64_t)t.tv_nsec * (SOUND_RATE / 1000) / 1000000;
}

static int pcm_open(void) {
    int fd = open(DEVICE, O_RDWR | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        errno = errno == EAGAIN ? EBUSY : errno;
        return -1;
    }
    struct snd_pcm_hw_params h;
    memset(&h, 0, sizeof(h));
    memset(h.masks, 0xff, sizeof(h.masks));
    for (unsigned i = 0; i < sizeof(h.intervals) / sizeof(h.intervals[0]); i++) {
        h.intervals[i].max = ~0u;
    }
    h.rmask = h.info = ~0u;
    static const struct { int what; unsigned v; } is[] = {
        { SNDRV_PCM_HW_PARAM_CHANNELS, SLOTS }, { SNDRV_PCM_HW_PARAM_RATE, SOUND_RATE },
        { SNDRV_PCM_HW_PARAM_PERIOD_SIZE, PERIOD }, { SNDRV_PCM_HW_PARAM_PERIODS, PERIODS },
    };
    for (int i = 0; i < 4; i++) {
        struct snd_interval *v = &h.intervals[is[i].what - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];
        v->min = v->max = is[i].v;
        v->integer = 1;
    }
    memset(h.masks, 0, 2 * sizeof(h.masks[0]));
    h.masks[SNDRV_PCM_HW_PARAM_ACCESS].bits[0] = 1u << SNDRV_PCM_ACCESS_RW_INTERLEAVED;
    h.masks[SNDRV_PCM_HW_PARAM_FORMAT].bits[0] = 1u << SNDRV_PCM_FORMAT_S16_LE;
    struct snd_pcm_sw_params s = { .period_step = 1, .avail_min = PERIOD, .start_threshold = 1,
        .stop_threshold = PERIOD * PERIODS, .boundary = PERIOD * PERIODS };
    while (s.boundary * 2 <= ~0ul >> 1) {
        s.boundary *= 2;
    }
    if (ioctl(fd, SNDRV_PCM_IOCTL_HW_PARAMS, &h) < 0 || ioctl(fd, SNDRV_PCM_IOCTL_SW_PARAMS, &s) < 0
        || ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0 || ioctl(fd, SNDRV_PCM_IOCTL_START) < 0) {
        int e = errno;
        close(fd);
        errno = e;
        return -1;
    }
    return fd;
}

// The next PERIOD samples. 1: some were lost before them; -1: no more.
static int hear(int16_t *x, int64_t *made) {
    static int16_t raw[PERIOD * SLOTS];
    int lost = 0, got = 0, from = atomic_load(&slot);
    while (got < PERIOD) {
        struct pollfd f[2] = { { wake[0], POLLIN, 0 }, { pcm, POLLIN, 0 } };
        int wait = 1000;
        if (fake) {
            wait = (int)((*made + PERIOD - clock_samples()) / 48) + 1;
            wait = wait < 0 ? 0 : wait;
        }
        int n = poll(f, fake ? 1 : 2, wait);
        if (f[0].revents || (n < 0 && errno != EINTR)) {
            errno = 0;
            return -1;
        }
        if (fake) {
            if (clock_samples() < *made + PERIOD) {
                continue;
            }
            for (int i = 0; i < PERIOD; i++) {      // 5 ms of 1 kHz, and a faint hiss
                int64_t in = (*made + i) % SOUND_RATE;
                x[i] = (int16_t)((in < 240 ? 16000 * cosf((float)in * .1309f) : 0) + (float)(rand() % 21 - 10));
            }
            *made += PERIOD;
            return 0;
        }
        if (n == 0) {
            errno = EIO;
            return -1;
        }
        struct snd_xferi r = { .buf = raw + got * SLOTS, .frames = (snd_pcm_uframes_t)(PERIOD - got) };
        if (ioctl(pcm, SNDRV_PCM_IOCTL_READI_FRAMES, &r) < 0) {
            if (errno == EPIPE) {
                if (ioctl(pcm, SNDRV_PCM_IOCTL_PREPARE) < 0 || ioctl(pcm, SNDRV_PCM_IOCTL_START) < 0) {
                    return -1;
                }
                lost = 1;
                got = 0;
            } else if (errno != EAGAIN && errno != EINTR) {
                return -1;
            }
            continue;
        }
        got += (int)r.result;
    }
    for (int i = 0; i < PERIOD; i++) {
        x[i] = raw[i * SLOTS + from];
    }
    return lost;
}

// No rumble, and a level one can hear: up slowly, down at once
static void level(int16_t *x) {
    static float was, low, gain = 4;
    float y[PERIOD], peak = 1;
    for (int i = 0; i < PERIOD; i++) {
        low = .9896f * (low + x[i] - was);          // 80 Hz
        was = x[i];
        y[i] = low;
        peak = fmaxf(peak, fabsf(low));
    }
    float to = fminf(fminf(12000 / peak, LOUDEST), gain * 1.004f);     // 3 dB a second
    float step = (to - gain) / PERIOD;
    for (int i = 0; i < PERIOD; i++) {
        gain += step;
        float v = y[i] * gain;
        x[i] = (int16_t)(v > 32000 ? 32000 : v < -32000 ? -32000 : v);
    }
}

static HANDLE_AACENCODER aac_open(int *delay) {
    HANDLE_AACENCODER h;
    AACENC_InfoStruct info;
    if (aacEncOpen(&h, 1, 1) != AACENC_OK) {
        return NULL;
    }
    aacEncoder_SetParam(h, AACENC_AOT, 2);
    aacEncoder_SetParam(h, AACENC_SAMPLERATE, SOUND_RATE);
    aacEncoder_SetParam(h, AACENC_CHANNELMODE, MODE_1);
    aacEncoder_SetParam(h, AACENC_BITRATE, BITRATE);
    aacEncoder_SetParam(h, AACENC_TRANSMUX, 0);
    aacEncoder_SetParam(h, AACENC_AFTERBURNER, 1);
    if (aacEncEncode(h, NULL, NULL, NULL, NULL) != AACENC_OK || aacEncInfo(h, &info) != AACENC_OK) {
        aacEncClose(&h);
        return NULL;
    }
    *delay = (int)info.nDelay;
    return h;
}

static void *work(void *arg) {
    (void)arg;
    int16_t x[SOUND_FRAME];
    sound_t s = { .len = -1, .at = ENOMEM };
    int delay = 0, steps = 0, e = 0;
    int64_t heard = 0, zero = 0, best = INT64_MAX, made = clock_samples();
    HANDLE_AACENCODER h = aac_open(&delay);
    while (h != NULL) {
        int half = steps % 2, r = hear(x + half * PERIOD, &made);
        if (r < 0) {
            e = errno;
            break;
        }
        if (r > 0) {                        // a hole: the clock starts over
            steps = half;
            best = INT64_MAX;
        }
        level(x + half * PERIOD);
        // When sample 0 was taken: heard by the step that came through fastest,
        // the others were only noticed later. The microphones and
        // CLOCK_MONOTONIC run off the same crystal, so this does not move.
        heard += PERIOD;
        int64_t z = (fake ? made : clock_samples()) - heard;
        best = z < best ? z : best;
        steps++;
        if (steps <= SETTLE) {
            zero = best;
        }
        if (half == 0) {
            continue;
        }
        void *ip = x, *op = s.data;
        int in = IN_AUDIO_DATA, on = OUT_BITSTREAM_DATA, is = sizeof(x), os = sizeof(s.data), ie = 2, oe = 1;
        AACENC_BufDesc ib = { 1, &ip, &in, &is, &ie }, ob = { 1, &op, &on, &os, &oe };
        AACENC_InArgs ia = { SOUND_FRAME, 0 };
        AACENC_OutArgs oa = { 0 };
        if (aacEncEncode(h, &ib, &ob, &ia, &oa) != AACENC_OK) {
            e = EIO;
            break;
        }
        if (oa.numOutBytes <= 0 || steps < SETTLE) {
            continue;
        }
        s.at = zero + heard - SOUND_FRAME - delay;
        s.len = oa.numOutBytes;
        if (write(out[1], &s, sizeof(s)) < 0 && errno != EAGAIN) {     // full: the server is busy, this one is lost
            break;
        }
    }
    if (h != NULL) {
        aacEncClose(&h);
        s.at = e;
    }
    s.len = -1;
    (void)!write(out[1], &s, sizeof(s));
    return NULL;
}

int sound_start(int made_up) {
    _Static_assert(sizeof(sound_t) <= 4096, "a pipe takes it in one piece");
    fake = made_up;
    pcm = fake ? -1 : pcm_open();
    if (pcm < 0 && !fake) {
        return -1;
    }
    if (pipe2(wake, O_CLOEXEC) < 0 || pipe2(out, O_CLOEXEC | O_NONBLOCK) < 0 || pthread_create(&thread, NULL, work, NULL) != 0) {
        sound_stop();
        errno = ENOMEM;
        return -1;
    }
    running = 1;
    return out[0];
}

void sound_stop(void) {
    if (running) {
        (void)!write(wake[1], "", 1);
        pthread_join(thread, NULL);
        running = 0;
    }
    int *all[] = { &wake[0], &wake[1], &out[0], &out[1], &pcm };
    for (int i = 0; i < 5; i++) {
        if (*all[i] >= 0) {
            close(*all[i]);
        }
        *all[i] = -1;
    }
}

void sound_front(int front) {
    atomic_store(&slot, front ? 5 : 6);
}
