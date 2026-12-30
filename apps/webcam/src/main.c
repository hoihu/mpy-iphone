// The Webcam app's server: the camera as H.264 for whoever knows the code.
//
//   webcam -c CODE [-s STATE FILE] [-p PORT] [-f FILE.h264] [-v PREVIEW FILE] [-a]
//
//   http://PHONE/CODE/           a page that shows it, in any browser
//   http://PHONE/CODE/live.mp4   the stream itself, an endless MP4; ?sound: with sound,
//                                if the phone allows it
//   http://PHONE/CODE/state      what is going on, as JSON
//   http://PHONE/CODE/events     the same again and again, at every change
//
// The camera runs only while somebody watches. One thread does it all: the
// pictures never pass through the CPU's hands before they are H.264
// (video.c), and what is left is some megabits of copying.
//
// The app (../main.py) starts it and talks to it over stdin, a word and a
// value a line, and reads the state file, the same JSON, once a second:
//   camera rear|front    quality low|medium|high
//   side top|left|bottom|right     (of the phone, that points up)
//   preview on|off    code NEW             quit (as does the end of stdin)
//   sound on|off             (may viewers hear it? also -a; a page can change it too)
//
// With the preview on the camera runs too, and the preview file has its small
// pictures for the phone's own screen (preview.h).
//
// Every picture is kept once, in a ring. A viewer has a place in it, and is
// sent the next one when the last has gone out; who falls behind goes on at
// the next key frame, so that a slow one sees less, not later.
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#include "pack.h"
#include "page.h"
#include "preview.h"
#include "sound.h"
#include "video.h"

#define RING 320            // kept: four seconds of 30 pictures and 47 packets of sound
#define BEHIND_US 500000    // so far behind, a viewer is slow
#define VIEWERS 8
#define PEERS 24            // a page has two connections
#define ASK_MS 10000        // to say what it wants
#define STUCK_MS 10000      // without taking a byte
#define WAIT_MS 6000        // for the camera's first picture
#define LINGER_MS 3000      // the camera runs on after the last viewer

typedef struct {
    int fd;
    enum { ASKING, ANSWERED, MP4, EVENTS } kind;
    char in[4096];
    int in_len;
    buf_t out;
    int64_t since_ms, moved_ms;
    uint64_t next;                          // the picture it gets next
    int need_key, started;
    int64_t t0_us, last_us;
    uint32_t number;
    int listens, sound;                     // it asked for some; it was promised some
    int64_t t0_48;                          // t0_us in samples
} peer_t;

static const struct { const char *name; int rear[2], front[2], rear_bits, front_bits; } qualities[] = {
    { "low", { 640, 360 }, { 640, 360 }, 800000, 800000 },
    { "medium", { 1280, 720 }, { 1280, 720 }, 3000000, 3000000 },
    { "high", { 1920, 1080 }, { 1280, 960 }, 7000000, 5000000 },
};

static peer_t *peers[PEERS];
static unit_t *ring[RING];
static uint64_t head;                       // number of pictures so far
static params_t params;
static char code[40];
static int front, quality = 1, side;     // side: 0 the top is up, 90 the left ...
static int rotation[2] = { 90, 90 };     // clockwise, to stand a picture of the upright phone up
static int http_fd = -1, http_port = 80;

static video_t video;
static int on;
static char trouble[120];
static int64_t again_ms, idle_ms, key_ms, opened_ms;
static unsigned count_frames, count_bytes;
static double now_fps, now_kbit;
static int sound, sound_fd = -1, sound_on;  // wanted; its packets; some have come
static int64_t sound_again_ms;
static int preview;                         // the phone's own screen shows it
static int changed;                         // something the pages want to know at once

static uint8_t *file;                       // -f: made-up camera
static size_t file_len, file_at;
static int64_t file_next_us, file_start_us, file_count;

static int64_t now_ms(void) {
    return now_us() / 1000;
}

static int is(const char *a, const char *b) {
    return strcmp(a, b) == 0;
}

// --- pictures ------------------------------------------------------------------

static void drop(peer_t *p, int i) {
    close(p->fd);
    free(p->out.p);
    free(p);
    peers[i] = NULL;
}

static void new_picture(const uint8_t *data, size_t len, int key, int64_t t_us) {
    unit_t *u = unit_new(data, len, key, t_us);
    if (u == NULL) {
        return;
    }
    count_frames++;
    count_bytes += (unsigned)len;
    if (key) {
        int w = file != NULL ? 1280 : video.width, h = file != NULL ? 720 : video.height, had = params.sps_len;
        if (params_take(&params, u, w, h) && had) {
            // another size: viewers have to start over (the page does by itself)
            for (int i = 0; i < PEERS; i++) {
                if (peers[i] != NULL && peers[i]->started) {
                    drop(peers[i], i);
                }
            }
        }
    }
    free(ring[head % RING]);
    ring[head % RING] = u;
    head++;
}

// Listeners start over when the sound comes or goes: what the stream has is
// said at its start. The page does it by itself.
static void restart(void) {
    for (int i = 0; i < PEERS; i++) {
        if (peers[i] != NULL && peers[i]->listens && peers[i]->started && peers[i]->sound != sound_on) {
            drop(peers[i], i);
        }
    }
}

static void sound_off(void) {
    if (sound_fd >= 0) {
        sound_stop();
    }
    if (sound_on) {
        sound_on = 0;
        restart();
    }
    sound_fd = -1;
}

static void from_sound(void) {
    sound_t s;
    while (sound_fd >= 0 && read(sound_fd, &s, sizeof(s)) == sizeof(s)) {
        if (s.len < 0) {
            fprintf(stderr, "webcam: sound: %s\n", strerror((int)s.at));
            sound_off();
            sound_again_ms = now_ms() + 2000;
            return;
        }
        unit_t *u = unit_sound(s.data, (size_t)s.len, s.at);
        if (u == NULL) {
            continue;
        }
        if (!sound_on) {
            sound_on = 1;
            changed = 1;
            restart();
        }
        count_bytes += (unsigned)s.len;
        free(ring[head % RING]);
        ring[head % RING] = u;
        head++;
    }
}

static void from_camera(void *arg, const video_unit_t *u) {
    (void)arg;
    new_picture(u->data, u->len, u->key, u->taken_us);
}

// The next picture of the file, 30 a second, round and round. A picture is
// all up to its one slice, which is how the encoder writes them.
static void look(const uint8_t *frame) {
    if (preview) {
        preview_make(frame, video.width, video.height, video.stride, rotation[front], front);
    }
}

static void from_file(void) {
    int64_t now = now_us();
    if (preview) {
        preview_made_up(rotation[front], front);
    }
    while (file_next_us <= now) {
        size_t at = file_at, from = file_at;
        int key = 0, seen = 0;
        for (;; at++) {
            if (at + 4 >= file_len) {
                at = file_len;
                break;
            }
            if (file[at] == 0 && file[at + 1] == 0 && file[at + 2] == 1) {
                if (seen) {
                    break;
                }
                int type = file[at + 3] & 31;
                seen = type == 1 || type == 5;
                key |= type == 5;
            }
        }
        if (seen) {
            new_picture(file + from, at - from, key, file_next_us);
        }
        file_at = at >= file_len ? 0 : at;
        file_next_us = file_start_us + ++file_count * 100000 / 3;
    }
}

static void want_key(void) {
    if (on && file == NULL && now_ms() - key_ms > 250) {
        key_ms = now_ms();
        video_key(&video);
    }
}

static void camera_on(void) {
    const char *what = "";
    if (file != NULL) {
        on = 1;
        file_next_us = file_start_us = (now_us() / 1000000 + 1) * 1000000;     // key frames when the made-up sound clicks
        file_count = 0;
        file_at = 0;
        return;
    }
    const int *size = front ? qualities[quality].front : qualities[quality].rear;
    video_conf_t c = {
        .width = size[0], .height = size[1], .fps = 30, .gop = 60, .front = front, .min_fps = 15,
        .bitrate = front ? qualities[quality].front_bits : qualities[quality].rear_bits,
    };
    if (video_open(&video, &c, &what) < 0) {
        int e = errno;
        snprintf(trouble, sizeof(trouble), "%s", e == EBUSY ? "the camera is in use" : is(what, "encoder") ? "this system has no video encoder" : "");
        if (!trouble[0]) {
            snprintf(trouble, sizeof(trouble), "%s: %s", what, strerror(e));
        }
        again_ms = now_ms() + 1000;
        return;
    }
    on = 1;
    video.look = look;
    int r = video_rotation(&video);
    rotation[front] = r >= 0 ? r : rotation[front];
    trouble[0] = 0;
    opened_ms = now_ms();
}

static void camera_off(void) {
    if (on && file == NULL) {
        video_close(&video);
    }
    on = 0;
    now_fps = now_kbit = 0;
}

// --- a viewer's pictures ---------------------------------------------------------

static int push(peer_t *p) {                // what is in its buffer; -1: it is gone
    while (p->out.at < p->out.len) {
        ssize_t n = send(p->fd, p->out.p + p->out.at, p->out.len - p->out.at, MSG_NOSIGNAL | MSG_DONTWAIT);
        if (n < 0) {
            return errno == EAGAIN || errno == EINTR ? 0 : -1;
        }
        p->out.at += (size_t)n;
        p->moved_ms = now_ms();
    }
    p->moved_ms = now_ms();
    return 0;
}

static const unit_t *pick(peer_t *p) {      // its next picture, or NULL
    if (p->next + RING <= head) {
        p->next = head;
        p->need_key = 1;
    }
    if (!p->need_key && p->next < head && ring[(head - 1) % RING]->t_us - ring[p->next % RING]->t_us > BEHIND_US) {
        uint64_t k = head;
        while (k > p->next + 1 && !ring[(k - 1) % RING]->key) {
            k--;
        }
        if (k > p->next + 1) {
            p->next = k - 1;
        } else {
            want_key();                     // there is none: one comes soon
        }
    }
    while (p->next < head) {
        const unit_t *u = ring[p->next % RING];
        if (u->sound && (!p->sound || !p->started || u->at48 < p->t0_48)) {
            p->next++;
            continue;
        }
        if (!p->need_key || u->key) {
            p->need_key = 0;
            p->next++;
            return u;
        }
        p->next++;
    }
    if (p->need_key) {
        want_key();
    }
    return NULL;
}

static int feed(peer_t *p) {
    if (push(p) < 0) {
        return -1;
    }
    if (p->kind != MP4) {
        return p->kind == ANSWERED && p->out.at == p->out.len ? -1 : 0;
    }
    if (p->listens && !p->started && sound && !sound_on && now_ms() >= sound_again_ms && now_ms() - p->since_ms < 3000) {
        p->next = head;                     // the microphones need a moment
        return 0;
    }
    while (p->out.at == p->out.len) {
        const unit_t *u = pick(p);
        if (u == NULL) {
            return 0;
        }
        if (!p->started) {
            p->started = 1;
            p->sound = sound_on && p->listens;
            p->t0_us = u->t_us;
            p->t0_48 = u->t_us * 6 / 125;
            p->last_us = u->t_us - 33333;
            buf_say(&p->out, "HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nCache-Control: no-store\r\nConnection: close\r\n"
                "X-Codec: avc1.%02x%02x%02x%s\r\n\r\n", params.sps[1], params.sps[2], params.sps[3], p->sound ? ",mp4a.40.2" : "");
            if (mp4_head(&p->out, &params, p->sound) < 0) {
                return -1;
            }
        }
        if (u->sound) {
            if (mp4_sound(&p->out, u, ++p->number, (uint64_t)(u->at48 - p->t0_48)) < 0 || push(p) < 0) {
                return -1;
            }
            continue;
        }
        uint64_t t = (uint64_t)(u->t_us - p->t0_us) * 9 / 100;
        // as long as the one before took: its own time is not over yet
        int64_t took = u->t_us - p->last_us;
        took = took < 5000 ? 5000 : took > 200000 ? 200000 : took;
        if (mp4_unit(&p->out, u, ++p->number, t, (uint32_t)(took * 9 / 100)) < 0) {
            return -1;
        }
        p->last_us = u->t_us;
        if (push(p) < 0) {
            return -1;
        }
    }
    return 0;
}

// --- what is asked for -------------------------------------------------------------

static int watchers(void) {
    int n = 0;
    for (int i = 0; i < PEERS; i++) {
        n += peers[i] != NULL && peers[i]->kind == MP4;
    }
    return n;
}

static unsigned page_id(void) {             // another page has another one (FNV-1a)
    static unsigned h;
    if (h == 0) {
        h = 2166136261u;
        for (unsigned i = 0; i < page_html_len; i++) {
            h = (h ^ page_html[i]) * 16777619u;
        }
    }
    return h;
}

static int listeners(void) {
    int n = 0;
    for (int i = 0; i < PEERS; i++) {
        n += peers[i] != NULL && peers[i]->kind == MP4 && peers[i]->listens;
    }
    return n;
}

static int state(char *s, size_t n) {
    const int *size = front ? qualities[quality].front : qualities[quality].rear;
    return snprintf(s, n, "{\"on\": %s, \"viewers\": %d, \"camera\": \"%s\", \"quality\": \"%s\", \"size\": \"%dx%d\", \"turn\": %d, "
        "\"sound\": %s, \"mic\": %s, \"fps\": %.1f, \"kbit\": %.0f, \"trouble\": \"%s\", \"page\": \"%08x\", \"http\": %d}",
        on ? "true" : "false", watchers(), front ? "front" : "rear", qualities[quality].name, size[0], size[1],
        (rotation[front] + (front ? 360 - side : side)) % 360,      // the front one looks the other way
        sound ? "true" : "false", sound_on ? "true" : "false", now_fps, now_kbit, trouble, page_id(), http_port);
}

static int set(const char *what, const char *to) {      // 0: done
    int f = front, q = quality;
    if (is(what, "camera") && (is(to, "rear") || is(to, "front"))) {
        f = is(to, "front");
    } else if (is(what, "quality")) {
        for (q = 0; q < 3 && !is(to, qualities[q].name); q++) {
        }
        if (q == 3) {
            return -1;
        }
    } else if (is(what, "sound") && (is(to, "on") || is(to, "off"))) {
        changed |= sound != is(to, "on");
        sound = is(to, "on");
        return 0;
    } else if (is(what, "side") || is(what, "preview")) {
        if (is(what, "preview")) {
            preview = is(to, "on");
            return 0;
        }
        int was = side;
        side = is(to, "left") ? 90 : is(to, "bottom") ? 180 : is(to, "right") ? 270 : 0;
        changed |= side != was;
        return 0;
    } else {
        return -1;
    }
    if (f != front || q != quality) {
        front = f;
        sound_front(front);
        quality = q;
        camera_off();                       // it comes back for who is watching
        again_ms = 0;
        changed = 1;
    }
    return 0;
}

static void tell_pages(void) {              // who has not taken the last one yet waits for the next
    char s[600];
    int n = state(s, sizeof(s));
    for (int i = 0; i < PEERS; i++) {
        if (peers[i] != NULL && peers[i]->kind == EVENTS && peers[i]->out.at == peers[i]->out.len) {
            buf_say(&peers[i]->out, "data: %.*s\n\n", n, s);
        }
    }
    changed = 0;
}

static void answer(peer_t *p, const char *status, const char *type, const char *body, size_t n) {
    buf_say(&p->out, "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\nCache-Control: no-store\r\n"
        "Referrer-Policy: no-referrer\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nConnection: close\r\n\r\n", status, type, n);
    buf_add(&p->out, body, n);
    p->kind = ANSWERED;
}

static void say(peer_t *p, const char *status, const char *text) {
    answer(p, status, "text/plain; charset=utf-8", text, strlen(text));
}

// Behind "/CODE", or NULL if that is not what the path starts with. Every
// letter is looked at, so that the time it takes tells nothing.
static char *behind_code(char *path) {
    size_t n = strlen(code), bad = 0;
    if (path[0] != '/' || strlen(path) < n + 1 || n == 0) {
        return NULL;
    }
    for (size_t i = 0; i < n; i++) {
        bad |= (size_t)(path[1 + i] ^ code[i]);
    }
    char *rest = path + 1 + n;
    return bad || (*rest && *rest != '/' && *rest != '?') ? NULL : rest;
}

static const char *header(const char *req, const char *name, char *out, size_t n) {
    size_t len = strlen(name);
    for (const char *l = strstr(req, "\r\n"); l != NULL && l[2] && l[2] != '\r'; l = strstr(l + 2, "\r\n")) {
        if (strncasecmp(l + 2, name, len) == 0 && l[2 + len] == ':') {
            const char *v = l + 3 + len, *e = strstr(v, "\r\n");
            while (*v == ' ') {
                v++;
            }
            size_t m = e != NULL ? (size_t)(e - v) : strlen(v);
            m = m < n - 1 ? m : n - 1;
            memcpy(out, v, m);
            out[m] = 0;
            return out;
        }
    }
    return NULL;
}

static void http(peer_t *p, char *method, char *path, const char *req) {
    char *rest = behind_code(path), s[600], *q;
    int get = is(method, "GET");
    if (rest == NULL) {
        say(p, "404 Not Found", "There is nothing here. The address is in the Webcam app on the phone, with its code.\n");
    } else if (get && *rest == 0) {         // the page's own links need the slash
        buf_say(&p->out, "HTTP/1.1 301 Moved Permanently\r\nLocation: /%s/\r\nContent-Length: 0\r\nConnection: close\r\n\r\n", code);
        p->kind = ANSWERED;
    } else if (get && is(rest, "/")) {
        answer(p, "200 OK", "text/html; charset=utf-8", (const char *)page_html, page_html_len);
    } else if (get && is(rest, "/state")) {
        int n = state(s, sizeof(s));
        answer(p, "200 OK", "application/json", s, (size_t)n);
    } else if (get && is(rest, "/events")) {
        int n = state(s, sizeof(s));
        buf_say(&p->out, "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\nConnection: close\r\n\r\ndata: %.*s\n\n", n, s);
        p->kind = EVENTS;
    } else if (get && strncmp(rest, "/live.mp4", 9) == 0 && (rest[9] == 0 || rest[9] == '?')) {
        // A page from before an update goes on asking, and lacks what is new. Its
        // text for the viewer is what it gets as an answer. Pages say which they are.
        q = rest + 9;
        if (strstr(q, "page=") == NULL && header(req, "Sec-Fetch-Dest", s, sizeof(s)) != NULL && is(s, "empty")) {
            say(p, "409 Conflict", "The Webcam app was updated. Please reload this page.\n");
            return;
        }
        if (watchers() >= VIEWERS) {
            say(p, "503 Service Unavailable", "Too many are watching already.\n");
            return;
        }
        p->kind = MP4;
        p->listens = strstr(q, "sound") != NULL;
        p->need_key = 1;
        p->next = head;
        p->since_ms = now_ms();
        want_key();
    } else if (is(method, "POST") && (strncmp(rest, "/set?camera=", 12) == 0 || strncmp(rest, "/set?quality=", 13) == 0
        || strncmp(rest, "/set?sound=", 11) == 0)) {
        char *to = strchr(rest + 5, '=');
        *to++ = 0;
        if (set(rest + 5, to) == 0) {
            int n = state(s, sizeof(s));
            answer(p, "200 OK", "application/json", s, (size_t)n);
        } else {
            say(p, "400 Bad Request", "No such setting.\n");
        }
    } else {
        say(p, "404 Not Found", "There is nothing here.\n");
    }
}

static int hear(peer_t *p) {                // -1: it is gone
    ssize_t n = recv(p->fd, p->in + p->in_len, sizeof(p->in) - 1 - (size_t)p->in_len, MSG_DONTWAIT);
    if (n == 0 || (n < 0 && errno != EAGAIN && errno != EINTR)) {
        return -1;
    }
    if (n < 0) {
        return 0;
    }
    p->in_len += (int)n;
    p->in[p->in_len] = 0;
    if (p->kind != ASKING) {                // one question a connection
        p->in_len = 0;
        return 0;
    }
    char *e = strstr(p->in, "\r\n\r\n"), method[16], url[300];
    if (e == NULL) {
        return p->in_len >= (int)sizeof(p->in) - 1 ? -1 : 0;
    }
    e[2] = 0;
    if (sscanf(p->in, "%15s %299s", method, url) != 2) {
        return -1;
    }
    http(p, method, url, p->in);
    p->in_len = 0;
    return 0;
}

// --- the doors -----------------------------------------------------------------

static int door(int *port, int other) {
    int one = 1;
    for (int i = 0; i < 2; i++) {
        struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons((uint16_t)*port) };
        int fd = socket(AF_INET, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
        if (bind(fd, (struct sockaddr *)&a, sizeof(a)) == 0 && listen(fd, 8) == 0) {
            return fd;
        }
        close(fd);
        *port = other;
    }
    return -1;
}

static void welcome(void) {
    for (;;) {
        int fd = accept4(http_fd, NULL, NULL, SOCK_NONBLOCK | SOCK_CLOEXEC), at = -1, one = 1, low = 32768, idle = 10;
        if (fd < 0) {
            return;
        }
        for (int i = 0; i < PEERS && at < 0; i++) {
            at = peers[i] == NULL ? i : -1;
        }
        peer_t *p = at >= 0 ? calloc(1, sizeof(*p)) : NULL;
        if (p == NULL) {
            close(fd);
            continue;
        }
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
        // what waits in the kernel is old by the time it leaves: little of it
        setsockopt(fd, IPPROTO_TCP, TCP_NOTSENT_LOWAT, &low, sizeof(low));
        setsockopt(fd, SOL_SOCKET, SO_KEEPALIVE, &one, sizeof(one));
        setsockopt(fd, IPPROTO_TCP, TCP_KEEPIDLE, &idle, sizeof(idle));
        p->fd = fd;
        p->since_ms = p->moved_ms = now_ms();
        peers[at] = p;
    }
}

static int patience(peer_t *p) {            // -1: enough of this one
    int64_t now = now_ms();
    if (p->out.at < p->out.len && now - p->moved_ms > STUCK_MS) {
        return -1;
    }
    if (p->kind == ASKING && now - p->since_ms > ASK_MS) {
        return -1;
    }
    if (p->kind == MP4 && !p->started && now - p->since_ms > WAIT_MS) {
        char s[200];
        int n = snprintf(s, sizeof(s), "No picture: %s.\n", trouble[0] ? trouble : "the camera does not answer");
        answer(p, "503 Service Unavailable", "text/plain; charset=utf-8", s, (size_t)n);
    }
    return 0;
}

static int obey(char *line) {               // the app's word; -1: quit
    char *to = strchr(line, ' ');
    if (to != NULL) {
        *to++ = 0;
    }
    if (is(line, "quit")) {
        return -1;
    }
    if (is(line, "code") && to != NULL && strlen(to) < sizeof(code)) {
        strcpy(code, to);                   // and out with those who came with the old one
        for (int i = 0; i < PEERS; i++) {
            if (peers[i] != NULL) {
                drop(peers[i], i);
            }
        }
    } else if (to != NULL) {
        set(line, to);
    }
    return 0;
}

int main(int argc, char **argv) {
    char line[200], s[600], state_new[210];
    const char *state_file = NULL;
    int line_len = 0, bye = 0, o;
    while ((o = getopt(argc, argv, "c:s:p:f:v:a")) != -1) {
        if (o == 'c') {
            snprintf(code, sizeof(code), "%s", optarg);
        } else if (o == 's') {
            state_file = optarg;
            snprintf(state_new, sizeof(state_new), "%.200s.new", optarg);
        } else if (o == 'a') {
            sound = 1;
        } else if (o == 'v') {
            if (preview_open(optarg) < 0) {
                perror(optarg);             // then there is none
            }
        } else if (o == 'p') {
            http_port = atoi(optarg);
        } else if (o == 'f') {
            FILE *f = fopen(optarg, "rb");
            if (f == NULL) {
                perror(optarg);
                return 1;
            }
            fseek(f, 0, SEEK_END);
            file_len = (size_t)ftell(f);
            rewind(f);
            file = malloc(file_len);
            if (file == NULL || fread(file, 1, file_len, f) != file_len) {
                return 1;
            }
            fclose(f);
        } else {
            return 2;
        }
    }
    if (!code[0]) {
        fprintf(stderr, "webcam: -c CODE\n");
        return 2;
    }
    signal(SIGPIPE, SIG_IGN);
    fcntl(0, F_SETFL, O_NONBLOCK);
    http_fd = door(&http_port, 8080);
    if (http_fd < 0) {
        fprintf(stderr, "webcam: no free port\n");
        return 1;
    }
    int64_t said_ms = 0;
    idle_ms = now_ms();
    while (!bye) {
        struct pollfd f[5 + PEERS];
        int who[5 + PEERS], n = 0, wait = 200, watching = watchers() + (preview != 0);
        int64_t now = now_ms();
        if (watching) {
            idle_ms = now;
            if (!on && now >= again_ms) {
                camera_on();
            }
        } else if (on && now - idle_ms > LINGER_MS) {
            camera_off();
        } else if (!on) {
            trouble[0] = 0;
        }
        // The microphones are open while somebody hears them, and no longer
        int ears = sound ? listeners() : 0;
        if (sound_fd >= 0 && !ears) {
            sound_off();
            changed = 1;
        } else if (ears && on && sound_fd < 0 && now >= sound_again_ms) {
            sound_fd = sound_start(file != NULL);
            if (sound_fd < 0) {
                sound_again_ms = now + 2000;
            }
        }
#define LISTEN(what, ev, id) do { f[n].fd = (what); f[n].events = (ev); f[n].revents = 0; who[n++] = (id); } while (0)
        LISTEN(0, POLLIN, -1);
        LISTEN(http_fd, POLLIN, -2);
        if (on && file == NULL) {
            int v[2];
            video_fds(&video, v);
            LISTEN(v[0], POLLIN, -3);
            LISTEN(v[1], POLLIN | POLLOUT, -3);
        } else if (on) {
            int64_t left = (file_next_us - now_us()) / 1000;
            wait = left < 0 ? 0 : left < wait ? (int)left + 1 : wait;
        }
        if (sound_fd >= 0) {
            LISTEN(sound_fd, POLLIN, -4);
        }
        for (int i = 0; i < PEERS; i++) {
            if (peers[i] != NULL) {
                LISTEN(peers[i]->fd, POLLIN | (peers[i]->out.at < peers[i]->out.len ? POLLOUT : 0), i);
            }
        }
        if (poll(f, (nfds_t)n, wait) < 0 && errno != EINTR) {
            break;
        }
        int pictures = 0;
        for (int i = 0; i < n; i++) {
            if (!f[i].revents) {
                continue;
            }
            if (who[i] >= 0) {
                peer_t *p = peers[who[i]];
                if (p != NULL && p->fd == f[i].fd && (f[i].revents & (POLLIN | POLLHUP | POLLERR)) && hear(p) < 0) {
                    drop(p, who[i]);
                }
            } else if (who[i] == -1) {
                ssize_t r = read(0, line + line_len, sizeof(line) - 1 - (size_t)line_len);
                if (r == 0 || (r < 0 && errno != EAGAIN)) {
                    bye = 1;                // the app is gone
                }
                line_len += r > 0 ? (int)r : 0;
                line[line_len] = 0;
                for (char *e; (e = strchr(line, '\n')) != NULL;) {
                    *e = 0;
                    bye |= obey(line) < 0;
                    line_len -= (int)(e + 1 - line);
                    memmove(line, e + 1, (size_t)line_len + 1);
                }
                line_len = line_len >= (int)sizeof(line) - 1 ? 0 : line_len;
            } else if (who[i] == -2) {
                welcome();
            } else if (who[i] == -3) {
                pictures = 1;
            }
        }
        from_sound();
        if (changed || now_ms() - said_ms >= 1000) {
            tell_pages();
        }
        if (on && file != NULL) {
            from_file();
        } else if (on && ((pictures && video_step(&video, from_camera, NULL) < 0)
            || (video.frames == 0 && now_ms() - opened_ms > 4000))) {
            snprintf(trouble, sizeof(trouble), "the camera stopped");
            camera_off();
            again_ms = now_ms() + 1000;
        }
        for (int i = 0; i < PEERS; i++) {
            peer_t *p = peers[i];
            if (p == NULL) {
                continue;
            }
            if (patience(p) < 0 || feed(p) < 0) {
                drop(p, i);
            }
        }
        now = now_ms();
        if (now - said_ms >= 1000) {
            if (said_ms) {
                now_fps = on ? count_frames * 1000.0 / (double)(now - said_ms) : 0;
                now_kbit = on ? count_bytes * 8.0 / (double)(now - said_ms) : 0;
            }
            count_frames = count_bytes = 0;
            said_ms = now;
            state(s, sizeof(s));
            FILE *f = state_file != NULL ? fopen(state_new, "w") : stdout;
            if (f != NULL) {
                fprintf(f, "%s\n", s);
                if (f == stdout) {
                    fflush(f);
                } else {
                    fclose(f);
                    rename(state_new, state_file);
                }
            }
        }
    }
    sound_off();
    camera_off();
    return 0;
}
