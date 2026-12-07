// alsa: minimal Linux ALSA PCM playback/capture C module for MicroPython unix port.
// Talks directly to /dev/snd/pcmC*D*p|c via <sound/asound.h> ioctls (no libasound).
//
//   import alsa
//   pcm = alsa.PCM("/dev/snd/pcmC0D0p", rate=48000, channels=2)
//   pcm.write(buf)                # S16_LE interleaved frames
//   pcm.tone(440, 200, 0.25)      # built-in sine tone (freq_hz, ms, volume 0..1)
//   pcm.close()
//
//   mic = alsa.PCM("/dev/snd/pcmC1D0c", rate=48000, channels=2)
//   n = mic.readinto(buf)         # frames read into a bytearray (S16_LE)
//
//   alsa.channel(raw, 8, 4, mono)       # copy channel 4 of 8-channel frames
//   pcm.write_mono(mono, 2.0)            # play mono S16_LE on all channels, gain 2
//
//   alsa.ctl(1, "Capture Volume")        # read a mixer control of card 1
//   alsa.ctl(1, "Capture Volume", 40)    # write it (enums take the index)

#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <sound/asound.h>

#include "py/runtime.h"
#include "py/mperrno.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

typedef struct _alsa_pcm_t {
    mp_obj_base_t base;
    int fd;
    unsigned int rate;
    unsigned int channels;
    unsigned int period_frames;
    unsigned int buffer_frames;
} alsa_pcm_t;

static const mp_obj_type_t alsa_pcm_type;

static void mask_set(struct snd_mask *m, unsigned int bit) {
    m->bits[bit / 32] |= (1u << (bit % 32));
}

static void mask_any(struct snd_mask *m) {
    memset(m, 0xff, sizeof(*m));
}

static void interval_set(struct snd_interval *i, unsigned int min, unsigned int max) {
    memset(i, 0, sizeof(*i));
    i->min = min;
    i->max = max;
}

static void interval_any(struct snd_interval *i) {
    interval_set(i, 0, ~0u);
}

static void hw_params_any(struct snd_pcm_hw_params *p) {
    memset(p, 0, sizeof(*p));
    for (int i = SNDRV_PCM_HW_PARAM_FIRST_MASK; i <= SNDRV_PCM_HW_PARAM_LAST_MASK; i++) {
        mask_any(&p->masks[i - SNDRV_PCM_HW_PARAM_FIRST_MASK]);
    }
    for (int i = SNDRV_PCM_HW_PARAM_FIRST_INTERVAL; i <= SNDRV_PCM_HW_PARAM_LAST_INTERVAL; i++) {
        interval_any(&p->intervals[i - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL]);
    }
    p->rmask = ~0u;
    p->cmask = 0;
    p->info = ~0u;
}

static void hw_set_mask(struct snd_pcm_hw_params *p, int var, unsigned int bit) {
    struct snd_mask *m = &p->masks[var - SNDRV_PCM_HW_PARAM_FIRST_MASK];
    memset(m, 0, sizeof(*m));
    mask_set(m, bit);
}

static void hw_set_val(struct snd_pcm_hw_params *p, int var, unsigned int val) {
    struct snd_interval *i = &p->intervals[var - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];
    interval_set(i, val, val);
    i->integer = 1;
}

static void hw_set_minmax(struct snd_pcm_hw_params *p, int var, unsigned int min, unsigned int max) {
    struct snd_interval *i = &p->intervals[var - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];
    interval_set(i, min, max);
    i->integer = 1;
}

static unsigned int hw_get_val(const struct snd_pcm_hw_params *p, int var) {
    const struct snd_interval *i = &p->intervals[var - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];
    return i->min;
}

static alsa_pcm_t *get_pcm(mp_obj_t self_in) {
    alsa_pcm_t *s = MP_OBJ_TO_PTR(self_in);
    if (s->fd < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("PCM closed"));
    }
    return s;
}

static int pcm_write_frames(alsa_pcm_t *s, const int16_t *frames, size_t nframes) {
    const int16_t *p = frames;
    size_t rem = nframes;
    while (rem > 0) {
        struct snd_xferi x;
        memset(&x, 0, sizeof(x));
        x.buf = (void *)p;
        x.frames = rem;
        if (ioctl(s->fd, SNDRV_PCM_IOCTL_WRITEI_FRAMES, &x) < 0) {
            if (errno == EPIPE || errno == ESTRPIPE) {
                if (ioctl(s->fd, SNDRV_PCM_IOCTL_PREPARE) < 0) {
                    return -errno;
                }
                continue;
            }
            if (errno == EINTR) {
                continue;
            }
            return -errno;
        }
        if (x.result == 0) {
            break;
        }
        p += (size_t)x.result * s->channels;
        rem -= (size_t)x.result;
    }
    return 0;
}

// PCM(device="/dev/snd/pcmC0D0p", rate=48000, channels=2, period=1024)
static mp_obj_t alsa_pcm_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    enum { ARG_device, ARG_rate, ARG_channels, ARG_period };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_device,   MP_ARG_OBJ, {.u_rom_obj = MP_ROM_QSTR(MP_QSTR_)} },
        { MP_QSTR_rate,     MP_ARG_INT, {.u_int = 48000} },
        { MP_QSTR_channels, MP_ARG_INT, {.u_int = 2} },
        { MP_QSTR_period,   MP_ARG_INT, {.u_int = 1024} },
    };
    mp_arg_val_t vals[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, MP_ARRAY_SIZE(allowed), allowed, vals);

    const char *path = "/dev/snd/pcmC0D0p";
    if (vals[ARG_device].u_obj != MP_ROM_QSTR(MP_QSTR_)) {
        path = mp_obj_str_get_str(vals[ARG_device].u_obj);
    }
    unsigned int rate = (unsigned int)vals[ARG_rate].u_int;
    unsigned int channels = (unsigned int)vals[ARG_channels].u_int;
    unsigned int period = (unsigned int)vals[ARG_period].u_int;

    // Non-blocking open: a device another process holds fails with EAGAIN
    // right away instead of waiting for it. Reads and writes then block.
    int fd = open(path, O_RDWR | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) {
        mp_raise_OSError(errno == EAGAIN ? EBUSY : errno);
    }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) & ~O_NONBLOCK);

    struct snd_pcm_hw_params hw;
    hw_params_any(&hw);
    hw_set_mask(&hw, SNDRV_PCM_HW_PARAM_ACCESS, SNDRV_PCM_ACCESS_RW_INTERLEAVED);
    hw_set_mask(&hw, SNDRV_PCM_HW_PARAM_FORMAT, SNDRV_PCM_FORMAT_S16_LE);
    hw_set_val(&hw, SNDRV_PCM_HW_PARAM_CHANNELS, channels);
    hw_set_val(&hw, SNDRV_PCM_HW_PARAM_RATE, rate);
    hw_set_minmax(&hw, SNDRV_PCM_HW_PARAM_PERIOD_SIZE, period / 2 > 64 ? period / 2 : 64, period * 4);
    hw_set_minmax(&hw, SNDRV_PCM_HW_PARAM_PERIODS, 2, 8);
    if (ioctl(fd, SNDRV_PCM_IOCTL_HW_PARAMS, &hw) < 0) {
        int e = errno;
        close(fd);
        mp_raise_OSError(e);
    }

    unsigned int act_period = hw_get_val(&hw, SNDRV_PCM_HW_PARAM_PERIOD_SIZE);
    unsigned int act_buf = hw_get_val(&hw, SNDRV_PCM_HW_PARAM_BUFFER_SIZE);

    struct snd_pcm_sw_params sw;
    memset(&sw, 0, sizeof(sw));
    sw.tstamp_mode = SNDRV_PCM_TSTAMP_NONE;
    sw.period_step = 1;
    sw.avail_min = act_period;
    // capture starts with the first read, playback once a period is queued
    size_t plen = strlen(path);
    sw.start_threshold = plen > 0 && path[plen - 1] == 'c' ? 1 : act_period;
    sw.stop_threshold = act_buf;
    sw.boundary = act_buf;
    while (sw.boundary * 2 <= (snd_pcm_uframes_t)(~0UL >> 1)) {
        sw.boundary *= 2;
    }
    if (ioctl(fd, SNDRV_PCM_IOCTL_SW_PARAMS, &sw) < 0) {
        int e = errno;
        close(fd);
        mp_raise_OSError(e);
    }

    if (ioctl(fd, SNDRV_PCM_IOCTL_PREPARE) < 0) {
        int e = errno;
        close(fd);
        mp_raise_OSError(e);
    }

    alsa_pcm_t *s = mp_obj_malloc(alsa_pcm_t, type);
    s->fd = fd;
    s->rate = hw_get_val(&hw, SNDRV_PCM_HW_PARAM_RATE);
    s->channels = hw_get_val(&hw, SNDRV_PCM_HW_PARAM_CHANNELS);
    s->period_frames = act_period;
    s->buffer_frames = act_buf;
    return MP_OBJ_FROM_PTR(s);
}

// write(buf): write S16_LE interleaved PCM bytes
static mp_obj_t alsa_pcm_write(mp_obj_t self_in, mp_obj_t buf_in) {
    alsa_pcm_t *s = get_pcm(self_in);
    mp_buffer_info_t info;
    mp_get_buffer_raise(buf_in, &info, MP_BUFFER_READ);
    size_t frame_bytes = (size_t)s->channels * 2;
    size_t nframes = info.len / frame_bytes;
    int rc = pcm_write_frames(s, (const int16_t *)info.buf, nframes);
    if (rc < 0) {
        mp_raise_OSError(-rc);
    }
    return mp_obj_new_int(nframes);
}
static MP_DEFINE_CONST_FUN_OBJ_2(alsa_pcm_write_obj, alsa_pcm_write);

// readinto(buf): record S16_LE interleaved frames into buf; returns frames read
static mp_obj_t alsa_pcm_readinto(mp_obj_t self_in, mp_obj_t buf_in) {
    alsa_pcm_t *s = get_pcm(self_in);
    mp_buffer_info_t info;
    mp_get_buffer_raise(buf_in, &info, MP_BUFFER_WRITE);
    size_t frame_bytes = (size_t)s->channels * 2;
    size_t rem = info.len / frame_bytes;
    uint8_t *p = info.buf;
    size_t done = 0;
    while (rem > 0) {
        struct snd_xferi x;
        memset(&x, 0, sizeof(x));
        x.buf = p;
        x.frames = rem;
        if (ioctl(s->fd, SNDRV_PCM_IOCTL_READI_FRAMES, &x) < 0) {
            if (errno == EPIPE || errno == ESTRPIPE) {
                // overrun: restart and keep what was read so far
                if (ioctl(s->fd, SNDRV_PCM_IOCTL_PREPARE) < 0) {
                    mp_raise_OSError(errno);
                }
                continue;
            }
            if (errno == EINTR) {
                continue;
            }
            mp_raise_OSError(errno);
        }
        if (x.result <= 0) {
            break;
        }
        p += (size_t)x.result * frame_bytes;
        rem -= (size_t)x.result;
        done += (size_t)x.result;
    }
    return mp_obj_new_int(done);
}
static MP_DEFINE_CONST_FUN_OBJ_2(alsa_pcm_readinto_obj, alsa_pcm_readinto);

// write_mono(buf, gain=1.0): play S16_LE mono samples on every channel,
// scaled by gain and clipped; returns frames written
static mp_obj_t alsa_pcm_write_mono(size_t n_args, const mp_obj_t *args) {
    alsa_pcm_t *s = get_pcm(args[0]);
    mp_buffer_info_t info;
    mp_get_buffer_raise(args[1], &info, MP_BUFFER_READ);
    double gain = n_args > 2 ? mp_obj_get_float(args[2]) : 1.0;
    const uint8_t *in = info.buf;
    size_t total = info.len / 2;
    size_t chunk = 1024;
    int16_t *buf = malloc(chunk * s->channels * sizeof(int16_t));
    if (!buf) {
        mp_raise_OSError(MP_ENOMEM);
    }
    int32_t g = (int32_t)(gain * 256.0);
    size_t done = 0;
    while (done < total) {
        size_t n = total - done;
        if (n > chunk) n = chunk;
        for (size_t i = 0; i < n; i++) {
            const uint8_t *q = in + (done + i) * 2;
            int32_t v = (int16_t)(q[0] | (q[1] << 8));
            v = (v * g) / 256;
            if (v > 32767) v = 32767;
            if (v < -32768) v = -32768;
            for (unsigned int c = 0; c < s->channels; c++) {
                buf[i * s->channels + c] = (int16_t)v;
            }
        }
        int rc = pcm_write_frames(s, buf, n);
        if (rc < 0) {
            free(buf);
            mp_raise_OSError(-rc);
        }
        done += n;
    }
    free(buf);
    return mp_obj_new_int(done);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(alsa_pcm_write_mono_obj, 2, 3, alsa_pcm_write_mono);

// tone(freq_hz, ms, vol=0.25, drain=True): play a smooth cosine-enveloped sine tone
static mp_obj_t alsa_pcm_tone(size_t n_args, const mp_obj_t *args) {
    alsa_pcm_t *s = get_pcm(args[0]);
    double freq = mp_obj_get_float(args[1]);
    int ms = mp_obj_get_int(args[2]);
    double vol = n_args > 3 ? mp_obj_get_float(args[3]) : 0.25;
    bool do_drain = n_args > 4 ? mp_obj_is_true(args[4]) : true;
    if (vol < 0.0) vol = 0.0;
    if (vol > 1.0) vol = 1.0;
    if (ms <= 0) return mp_const_none;

    size_t total = (size_t)((uint64_t)s->rate * (uint64_t)ms / 1000);
    size_t pad = s->buffer_frames > 0 ? s->buffer_frames : 4800;
    if (pad < s->rate / 10) pad = s->rate / 10; // at least 100 ms silence to zero full ring
    size_t chunk = 1024;
    int16_t *buf = malloc(chunk * s->channels * sizeof(int16_t));
    if (!buf) {
        mp_raise_OSError(MP_ENOMEM);
    }
    double step = 2.0 * M_PI * freq / (double)s->rate;
    double amp = vol * 32767.0;
    size_t fade = s->rate * 15 / 1000; // 15 ms cosine attack/release
    if (fade * 2 > total) fade = total / 2;

    size_t done = 0;
    while (done < total) {
        size_t n = total - done;
        if (n > chunk) n = chunk;
        for (size_t i = 0; i < n; i++) {
            size_t idx = done + i;
            double env = 1.0;
            if (fade > 0 && idx < fade) {
                env = 0.5 * (1.0 - cos(M_PI * (double)idx / (double)fade));
            } else if (fade > 0 && idx >= total - fade) {
                env = 0.5 * (1.0 - cos(M_PI * (double)(total - idx) / (double)fade));
            }
            int16_t sample = (int16_t)(sin((double)idx * step) * amp * env);
            for (unsigned int c = 0; c < s->channels; c++) {
                buf[i * s->channels + c] = sample;
            }
        }
        int rc = pcm_write_frames(s, buf, n);
        if (rc < 0) {
            free(buf);
            mp_raise_OSError(-rc);
        }
        done += n;
    }
    if (do_drain) {
        // Zero the full DMA ring buffer (~100 ms silence) before draining so
        // CS35L19 powers down silently with zero pop/crack.
        memset(buf, 0, chunk * s->channels * sizeof(int16_t));
        size_t sil = pad;
        while (sil > 0) {
            size_t n = sil > chunk ? chunk : sil;
            if (pcm_write_frames(s, buf, n) < 0) break;
            sil -= n;
        }
        ioctl(s->fd, SNDRV_PCM_IOCTL_DRAIN);
        ioctl(s->fd, SNDRV_PCM_IOCTL_PREPARE);
    }
    free(buf);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(alsa_pcm_tone_obj, 3, 5, alsa_pcm_tone);

static mp_obj_t alsa_pcm_flush(mp_obj_t self_in) {
    alsa_pcm_t *s = get_pcm(self_in);
    ioctl(s->fd, SNDRV_PCM_IOCTL_DRAIN);
    ioctl(s->fd, SNDRV_PCM_IOCTL_PREPARE);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(alsa_pcm_flush_obj, alsa_pcm_flush);

static mp_obj_t alsa_pcm_close(mp_obj_t self_in) {
    alsa_pcm_t *s = MP_OBJ_TO_PTR(self_in);
    if (s->fd >= 0) {
        close(s->fd);
        s->fd = -1;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(alsa_pcm_close_obj, alsa_pcm_close);

static const mp_rom_map_elem_t alsa_pcm_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&alsa_pcm_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_readinto), MP_ROM_PTR(&alsa_pcm_readinto_obj) },
    { MP_ROM_QSTR(MP_QSTR_write_mono), MP_ROM_PTR(&alsa_pcm_write_mono_obj) },
    { MP_ROM_QSTR(MP_QSTR_tone),  MP_ROM_PTR(&alsa_pcm_tone_obj) },
    { MP_ROM_QSTR(MP_QSTR_flush), MP_ROM_PTR(&alsa_pcm_flush_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&alsa_pcm_close_obj) },
};
static MP_DEFINE_CONST_DICT(alsa_pcm_locals, alsa_pcm_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    alsa_pcm_type,
    MP_QSTR_PCM,
    MP_TYPE_FLAG_NONE,
    make_new, alsa_pcm_make_new,
    locals_dict, &alsa_pcm_locals
);

// channel(raw, channels, index, out[, frames]): copy one channel of S16_LE
// interleaved frames into out; returns the frames copied
static mp_obj_t alsa_channel(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t in, out;
    mp_get_buffer_raise(args[0], &in, MP_BUFFER_READ);
    mp_int_t channels = mp_obj_get_int(args[1]);
    mp_int_t index = mp_obj_get_int(args[2]);
    mp_get_buffer_raise(args[3], &out, MP_BUFFER_WRITE);
    if (channels <= 0 || index < 0 || index >= channels) {
        mp_raise_ValueError(MP_ERROR_TEXT("bad channel"));
    }
    size_t frames = in.len / ((size_t)channels * 2);
    if (n_args > 4) {
        mp_int_t want = mp_obj_get_int(args[4]);
        if (want >= 0 && (size_t)want < frames) {
            frames = (size_t)want;
        }
    }
    if (frames > out.len / 2) {
        frames = out.len / 2;
    }
    const uint8_t *p = (const uint8_t *)in.buf + (size_t)index * 2;
    uint8_t *q = out.buf;
    size_t step = (size_t)channels * 2;
    for (size_t i = 0; i < frames; i++) {
        q[0] = p[0];
        q[1] = p[1];
        q += 2;
        p += step;
    }
    return mp_obj_new_int(frames);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(alsa_channel_obj, 4, 5, alsa_channel);

// ctl(card, name[, value]): read or write the first value of a mixer control
static mp_obj_t alsa_ctl(size_t n_args, const mp_obj_t *args) {
    char path[32];
    snprintf(path, sizeof(path), "/dev/snd/controlC%d", (int)mp_obj_get_int(args[0]));
    const char *name = mp_obj_str_get_str(args[1]);

    int fd = open(path, O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        mp_raise_OSError(errno);
    }
    struct snd_ctl_elem_info info;
    memset(&info, 0, sizeof(info));
    info.id.iface = SNDRV_CTL_ELEM_IFACE_MIXER;
    strncpy((char *)info.id.name, name, sizeof(info.id.name) - 1);
    struct snd_ctl_elem_value val;
    memset(&val, 0, sizeof(val));
    val.id = info.id;
    int e = 0;
    long out = 0;
    if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_INFO, &info) < 0) {
        e = errno;
    } else if (n_args > 2) {
        long v = mp_obj_get_int(args[2]);
        for (unsigned int i = 0; i < info.count && i < 2; i++) {
            if (info.type == SNDRV_CTL_ELEM_TYPE_ENUMERATED) {
                val.value.enumerated.item[i] = (unsigned int)v;
            } else {
                val.value.integer.value[i] = v;
            }
        }
        if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_WRITE, &val) < 0) {
            e = errno;
        }
        out = v;
    } else if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_READ, &val) < 0) {
        e = errno;
    } else if (info.type == SNDRV_CTL_ELEM_TYPE_ENUMERATED) {
        out = val.value.enumerated.item[0];
    } else {
        out = val.value.integer.value[0];
    }
    close(fd);
    if (e) {
        mp_raise_OSError(e);
    }
    return mp_obj_new_int(out);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(alsa_ctl_obj, 2, 3, alsa_ctl);

static const mp_rom_map_elem_t alsa_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_alsa) },
    { MP_ROM_QSTR(MP_QSTR_PCM),      MP_ROM_PTR(&alsa_pcm_type) },
    { MP_ROM_QSTR(MP_QSTR_ctl),      MP_ROM_PTR(&alsa_ctl_obj) },
    { MP_ROM_QSTR(MP_QSTR_channel),  MP_ROM_PTR(&alsa_channel_obj) },
};
static MP_DEFINE_CONST_DICT(alsa_module_globals, alsa_module_globals_table);

const mp_obj_module_t alsa_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&alsa_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_alsa, alsa_user_cmodule);
