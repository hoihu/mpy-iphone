// See pack.h.
#include "pack.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// --- the picture ---------------------------------------------------------------

unit_t *unit_new(const uint8_t *data, size_t len, int key, int64_t t_us) {
    unit_t *u = malloc(sizeof(*u) + len);
    if (u == NULL) {
        return NULL;
    }
    memcpy(u->data, data, len);         // first: the encoder's memory is slow to read twice
    u->key = key;
    u->sound = 0;
    u->t_us = t_us;
    u->len = (uint32_t)len;
    u->n = 0;
    const uint8_t *d = u->data, *end = d + len, *p = d;
    int picture = 0;
    while (p + 3 < end) {
        p = memchr(p, 1, (size_t)(end - p));
        if (p == NULL) {
            break;
        }
        if (p - d < 2 || p[-1] || p[-2]) {
            p++;
            continue;
        }
        // p is the 1 of a start code: the unit before it ends in front of the zeros
        uint32_t here = (uint32_t)(p + 1 - d);
        if (u->n) {
            uint32_t to = here - 3;
            while (to > u->at[u->n - 1] && d[to - 1] == 0) {
                to--;
            }
            u->size[u->n - 1] = to - u->at[u->n - 1];
        }
        if (u->n == NALS) {
            break;
        }
        u->at[u->n] = here;
        u->size[u->n++] = (uint32_t)(len - here);
        p++;
    }
    if (u->n) {                         // cabac_zero_words or padding at the end
        uint32_t *z = &u->size[u->n - 1];
        while (*z && d[u->at[u->n - 1] + *z - 1] == 0) {
            (*z)--;
        }
    }
    for (int i = 0; i < u->n; i++) {
        int type = u->size[i] ? d[u->at[i]] & 31 : 0;
        picture |= type >= 1 && type <= 5;
    }
    if (!picture) {
        free(u);
        return NULL;
    }
    return u;
}

unit_t *unit_sound(const uint8_t *data, size_t len, int64_t at48) {
    unit_t *u = malloc(sizeof(*u) + len);
    if (u != NULL) {
        memcpy(u->data, data, len);
        u->key = u->n = 0;
        u->sound = 1;
        u->len = (uint32_t)len;
        u->at48 = at48;
        u->t_us = at48 * 125 / 6;
    }
    return u;
}

int params_take(params_t *p, const unit_t *u, int width, int height) {
    params_t was = *p;
    for (int i = 0; i < u->n; i++) {
        const uint8_t *d = u->data + u->at[i];
        int n = (int)u->size[i], type = n ? d[0] & 31 : 0;
        if (type == 7 && n >= 4 && n <= (int)sizeof(p->sps)) {
            memcpy(p->sps, d, (size_t)n);
            p->sps_len = n;
        } else if (type == 8 && n <= (int)sizeof(p->pps)) {
            memcpy(p->pps, d, (size_t)n);
            p->pps_len = n;
        }
    }
    p->width = width;
    p->height = height;
    return was.sps_len != p->sps_len || was.pps_len != p->pps_len
        || memcmp(was.sps, p->sps, (size_t)p->sps_len) || memcmp(was.pps, p->pps, (size_t)p->pps_len);
}

// --- a buffer ------------------------------------------------------------------

int buf_room(buf_t *b, size_t more) {
    if (b->at == b->len) {
        b->at = b->len = 0;
    }
    if (b->len + more <= b->cap) {
        return 0;
    }
    size_t cap = b->len + more + 4096;
    uint8_t *p = realloc(b->p, cap);
    if (p == NULL) {
        return -1;
    }
    b->p = p;
    b->cap = cap;
    return 0;
}

int buf_add(buf_t *b, const void *p, size_t n) {
    if (buf_room(b, n) < 0) {
        return -1;
    }
    memcpy(b->p + b->len, p, n);
    b->len += n;
    return 0;
}

int buf_say(buf_t *b, const char *fmt, ...) {
    char s[2048];
    va_list a;
    va_start(a, fmt);
    int n = vsnprintf(s, sizeof(s), fmt, a);
    va_end(a);
    return n < 0 || n >= (int)sizeof(s) ? -1 : buf_add(b, s, (size_t)n);
}

// --- MP4 -----------------------------------------------------------------------
// Boxes are written front to back; a box's size is filled in when it ends.
// The room is made beforehand, so nothing here can fail.

static void u8(buf_t *b, unsigned v) {
    b->p[b->len++] = (uint8_t)v;
}
static void u16(buf_t *b, unsigned v) {
    u8(b, v >> 8);
    u8(b, v);
}
static void u32(buf_t *b, uint32_t v) {
    u16(b, v >> 16);
    u16(b, v & 0xffff);
}
static void u64(buf_t *b, uint64_t v) {
    u32(b, (uint32_t)(v >> 32));
    u32(b, (uint32_t)v);
}
static void bytes(buf_t *b, const void *p, size_t n) {
    memcpy(b->p + b->len, p, n);
    b->len += n;
}
static void zeros(buf_t *b, size_t n) {
    memset(b->p + b->len, 0, n);
    b->len += n;
}
static size_t box(buf_t *b, const char *name) {
    size_t at = b->len;
    u32(b, 0);
    bytes(b, name, 4);
    return at;
}
static size_t full(buf_t *b, const char *name, uint32_t version_flags) {
    size_t at = box(b, name);
    u32(b, version_flags);
    return at;
}
static void end(buf_t *b, size_t at) {
    uint32_t n = (uint32_t)(b->len - at);
    b->p[at] = (uint8_t)(n >> 24);
    b->p[at + 1] = (uint8_t)(n >> 16);
    b->p[at + 2] = (uint8_t)(n >> 8);
    b->p[at + 3] = (uint8_t)n;
}
static void matrix(buf_t *b) {
    static const uint32_t m[9] = { 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000 };
    for (int i = 0; i < 9; i++) {
        u32(b, m[i]);
    }
}

static void track(buf_t *b, uint32_t id, unsigned volume, unsigned width, unsigned height) {
    size_t a = full(b, "tkhd", 3);
    zeros(b, 8);
    u32(b, id);
    zeros(b, 4 + 4 + 8 + 4);
    u16(b, volume);
    u16(b, 0);
    matrix(b);
    u32(b, width << 16);
    u32(b, height << 16);
    end(b, a);
}

static void media(buf_t *b, uint32_t scale, const char *kind, const char *name) {
    size_t a = full(b, "mdhd", 0);
    zeros(b, 8);
    u32(b, scale);
    u32(b, 0);
    u16(b, 0x55c4);                     // no language
    u16(b, 0);
    end(b, a);
    a = full(b, "hdlr", 0);
    u32(b, 0);
    bytes(b, kind, 4);
    zeros(b, 12);
    bytes(b, name, strlen(name) + 1);
    end(b, a);
}

static void here(buf_t *b) {            // the data is in this file
    size_t dinf = box(b, "dinf"), a = full(b, "dref", 0);
    u32(b, 1);
    size_t url = full(b, "url ", 1);
    end(b, url);
    end(b, a);
    end(b, dinf);
}

static void no_samples(buf_t *b) {      // they come in fragments
    static const char *const empty[] = { "stts", "stsc", "stco" };
    size_t a;
    for (int i = 0; i < 3; i++) {
        a = full(b, empty[i], 0);
        u32(b, 0);
        end(b, a);
    }
    a = full(b, "stsz", 0);
    zeros(b, 8);
    end(b, a);
}

static void extends(buf_t *b, uint32_t id) {
    size_t a = full(b, "trex", 0);
    u32(b, id);
    u32(b, 1);
    zeros(b, 12);
    end(b, a);
}

static void sound_track(buf_t *b) {
    size_t trak = box(b, "trak");
    track(b, 2, 0x100, 0, 0);
    size_t mdia = box(b, "mdia");
    media(b, 48000, "soun", "microphone");
    size_t minf = box(b, "minf"), a = full(b, "smhd", 0);
    zeros(b, 4);
    end(b, a);
    here(b);
    size_t stbl = box(b, "stbl");
    a = full(b, "stsd", 0);
    u32(b, 1);
    size_t mp4a = box(b, "mp4a");
    zeros(b, 6);
    u16(b, 1);
    zeros(b, 8);
    u16(b, 1);                          // channels
    u16(b, 16);
    zeros(b, 4);
    u32(b, 48000u << 16);
    size_t c = full(b, "esds", 0);
    // descriptors: the stream, its decoder (AAC, up to 96 kbit/s, 64 on
    // average), what that has to know (LC, 48 kHz, mono), how it is packed
    bytes(b, "\x03\x19\0\2\0" "\x04\x11\x40\x15\0\3\0" "\0\1\x77\0" "\0\0\xfa\0" "\x05\2\x11\x88" "\x06\1\2", 27);
    end(b, c);
    end(b, mp4a);
    end(b, a);
    no_samples(b);
    end(b, stbl);
    end(b, minf);
    end(b, mdia);
    end(b, trak);
}

int mp4_head(buf_t *b, const params_t *p, int sound) {
    if (buf_room(b, 2000) < 0) {
        return -1;
    }
    size_t a = box(b, "ftyp");
    bytes(b, "iso5\0\0\2\0iso5iso6mp41", 20);
    end(b, a);
    size_t moov = box(b, "moov");
    a = full(b, "mvhd", 0);
    zeros(b, 8);
    u32(b, 90000);
    u32(b, 0);
    u32(b, 0x10000);                    // rate, volume
    u16(b, 0x100);
    zeros(b, 10);
    matrix(b);
    zeros(b, 24);
    u32(b, 3);
    end(b, a);
    size_t trak = box(b, "trak");
    track(b, 1, 0, (unsigned)p->width, (unsigned)p->height);
    size_t mdia = box(b, "mdia");
    media(b, 90000, "vide", "camera");
    size_t minf = box(b, "minf");
    a = full(b, "vmhd", 1);
    zeros(b, 8);
    end(b, a);
    here(b);
    size_t stbl = box(b, "stbl");
    a = full(b, "stsd", 0);
    u32(b, 1);
    size_t avc1 = box(b, "avc1");
    zeros(b, 6);
    u16(b, 1);
    zeros(b, 16);
    u16(b, (unsigned)p->width);
    u16(b, (unsigned)p->height);
    u32(b, 0x480000);
    u32(b, 0x480000);
    u32(b, 0);
    u16(b, 1);
    zeros(b, 32);
    u16(b, 24);
    u16(b, 0xffff);
    size_t c = box(b, "avcC");
    u8(b, 1);
    bytes(b, p->sps + 1, 3);
    u8(b, 0xff);                        // NAL sizes take 4 bytes
    u8(b, 0xe1);
    u16(b, (unsigned)p->sps_len);
    bytes(b, p->sps, (size_t)p->sps_len);
    u8(b, 1);
    u16(b, (unsigned)p->pps_len);
    bytes(b, p->pps, (size_t)p->pps_len);
    if (p->sps[1] == 100) {             // High: 4:2:0, 8 bits, no SPS extension
        u8(b, 0xfd);
        u8(b, 0xf8);
        u8(b, 0xf8);
        u8(b, 0);
    }
    end(b, c);
    c = box(b, "colr");                 // what the SPS says too: full range, BT.601
    bytes(b, "nclx", 4);
    u16(b, 1);
    u16(b, 13);
    u16(b, 6);
    u8(b, 0x80);
    end(b, c);
    end(b, avc1);
    end(b, a);
    no_samples(b);
    end(b, stbl);
    end(b, minf);
    end(b, mdia);
    end(b, trak);
    if (sound) {
        sound_track(b);
    }
    size_t mvex = box(b, "mvex");
    extends(b, 1);
    if (sound) {
        extends(b, 2);
    }
    end(b, mvex);
    end(b, moov);
    return 0;
}

static int in_mp4(const unit_t *u, int i) {     // the parameter sets are in the head
    int type = u->size[i] ? u->data[u->at[i]] & 31 : 0;
    return type >= 1 && type <= 6;
}

// One sample as a fragment, up to the data itself
static void fragment(buf_t *b, uint32_t id, uint32_t number, uint64_t t, uint32_t dur, uint32_t size, uint32_t flags) {
    size_t moof = box(b, "moof");
    size_t a = full(b, "mfhd", 0);
    u32(b, number);
    end(b, a);
    size_t traf = box(b, "traf");
    a = full(b, "tfhd", 0x020000);      // offsets count from the moof
    u32(b, id);
    end(b, a);
    a = full(b, "tfdt", 0x01000000);
    u64(b, t);
    end(b, a);
    a = full(b, "trun", 0x000701);      // offset; each sample's duration, size, flags
    u32(b, 1);
    size_t offset = b->len;
    u32(b, 0);
    u32(b, dur);
    u32(b, size);
    u32(b, flags);
    end(b, a);
    end(b, traf);
    end(b, moof);
    uint32_t to = (uint32_t)(b->len - moof) + 8;
    size_t len = b->len;
    b->len = offset;
    u32(b, to);
    b->len = len;
    u32(b, size + 8);
    bytes(b, "mdat", 4);
}

int mp4_unit(buf_t *b, const unit_t *u, uint32_t number, uint64_t t, uint32_t dur) {
    uint32_t size = 0;
    if (buf_room(b, 200 + u->len + 4 * NALS) < 0) {
        return -1;
    }
    for (int i = 0; i < u->n; i++) {
        size += in_mp4(u, i) ? 4 + u->size[i] : 0;
    }
    fragment(b, 1, number, t, dur, size, u->key ? 0x02000000 : 0x01010000);
    for (int i = 0; i < u->n; i++) {
        if (in_mp4(u, i)) {
            u32(b, u->size[i]);
            bytes(b, u->data + u->at[i], u->size[i]);
        }
    }
    return 0;
}

int mp4_sound(buf_t *b, const unit_t *u, uint32_t number, uint64_t t) {
    if (buf_room(b, 200 + u->len) < 0) {
        return -1;
    }
    fragment(b, 2, number, t, 1024, u->len, 0x02000000);
    bytes(b, u->data, u->len);
    return 0;
}

// --- RTP (RFC 6184) ------------------------------------------------------------

#define MTU 1400

int rtp_unit(rtp_t *r, const unit_t *u, uint32_t t, int (*send)(void *, const uint8_t *, size_t), void *arg) {
    uint8_t p[12 + 2 + MTU];
    int last = u->n - 1;
    while (last > 0 && !u->size[last]) {
        last--;
    }
    for (int i = 0; i <= last; i++) {
        const uint8_t *d = u->data + u->at[i];
        size_t n = u->size[i], at = 0;
        if (n == 0) {
            continue;
        }
        int split = n > MTU;            // FU-A: the header byte goes into two of its own
        uint8_t head = d[0];
        if (split) {
            at = 1;
        }
        while (at < n) {
            size_t m = n - at < MTU ? n - at : MTU, h = 12;
            int done = at + m == n;
            p[0] = 0x80;
            p[1] = (uint8_t)(96 | (done && i == last ? 0x80 : 0));
            p[2] = (uint8_t)(r->seq >> 8);
            p[3] = (uint8_t)r->seq;
            for (int k = 0; k < 4; k++) {
                p[4 + k] = (uint8_t)(t >> (24 - 8 * k));
                p[8 + k] = (uint8_t)(r->ssrc >> (24 - 8 * k));
            }
            if (split) {
                p[h++] = (uint8_t)((head & 0xe0) | 28);
                p[h++] = (uint8_t)((at == 1 ? 0x80 : 0) | (done ? 0x40 : 0) | (head & 31));
            }
            memcpy(p + h, d + at, m);
            r->seq++;
            r->packets++;
            r->octets += (uint32_t)(h - 12 + m);
            if (send(arg, p, h + m) < 0) {
                return -1;
            }
            at += m;
        }
    }
    return 0;
}

size_t rtp_report(const rtp_t *r, uint8_t out[28], int64_t wall_us, uint32_t t) {
    uint32_t w[7] = {
        0x80c80006u, r->ssrc, (uint32_t)(wall_us / 1000000 + 2208988800ll),
        (uint32_t)((wall_us % 1000000 << 32) / 1000000), t, r->packets, r->octets,
    };
    for (int i = 0; i < 28; i++) {
        out[i] = (uint8_t)(w[i / 4] >> (24 - 8 * (i % 4)));
    }
    return 28;
}

void base64(char *out, const uint8_t *p, int n) {
    static const char c[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    for (int i = 0; i < n; i += 3) {
        uint32_t v = (uint32_t)p[i] << 16 | (i + 1 < n ? p[i + 1] : 0) << 8 | (i + 2 < n ? p[i + 2] : 0);
        *out++ = c[v >> 18];
        *out++ = c[v >> 12 & 63];
        *out++ = i + 1 < n ? c[v >> 6 & 63] : '=';
        *out++ = i + 2 < n ? c[v & 63] : '=';
    }
    *out = 0;
}
