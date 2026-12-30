// How well the camera, the encoder and the network do on the phone.
//   bench video [-s 1280x720] [-r fps] [-b bits] [-t seconds] [-f] [-o FILE | -n HOST:PORT]
//   bench net HOST:PORT SECONDS          how much TCP gets through
// One line of JSON at the end.
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <unistd.h>

#include "video.h"

#define MAX 20000
static int32_t late[MAX], size[MAX], gap[MAX];
static int n, keys, sock = -1;
static int64_t bytes, key_bytes, last_taken;
static FILE *out;

static int cmp(const void *a, const void *b) {
    return *(const int32_t *)a - *(const int32_t *)b;
}

static void spread(const char *name, int32_t *v, int c) {
    double sum = 0;
    if (c < 1) {
        return;
    }
    for (int i = 0; i < c; i++) {
        sum += v[i];
    }
    qsort(v, (size_t)c, sizeof(*v), cmp);
    printf(", \"%s\": {\"mean\": %.0f, \"p50\": %d, \"p95\": %d, \"max\": %d}", name, sum / c, v[c / 2], v[c * 95 / 100], v[c - 1]);
}

static void busy(uint64_t *work, uint64_t *all) {   // both CPUs, everything that runs
    unsigned long long t[8] = { 0 };
    FILE *f = fopen("/proc/stat", "r");
    if (f != NULL && fscanf(f, "cpu %llu %llu %llu %llu %llu %llu %llu %llu", t, t + 1, t + 2, t + 3, t + 4, t + 5, t + 6, t + 7) == 8) {
        *all = t[0] + t[1] + t[2] + t[3] + t[4] + t[5] + t[6] + t[7];
        *work = *all - t[3] - t[4];
    }
    if (f != NULL) {
        fclose(f);
    }
}

static int dial(const char *to) {
    char host[64];
    const char *c = strrchr(to, ':');
    struct sockaddr_in a = { .sin_family = AF_INET };
    if (c == NULL || c - to > 60) {
        return -1;
    }
    memcpy(host, to, (size_t)(c - to));
    host[c - to] = 0;
    a.sin_port = htons((uint16_t)atoi(c + 1));
    inet_pton(AF_INET, host, &a.sin_addr);
    int s = socket(AF_INET, SOCK_STREAM, 0), one = 1;
    setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    if (connect(s, (struct sockaddr *)&a, sizeof(a)) < 0) {
        perror("connect");
        exit(1);
    }
    return s;
}

static void unit(void *arg, const video_unit_t *u) {
    (void)arg;
    if (n < MAX) {
        late[n] = (int32_t)(u->ready_us - u->taken_us);
        size[n] = (int32_t)u->len;
        gap[n] = n ? (int32_t)(u->taken_us - last_taken) : 33333;
        n++;
    }
    last_taken = u->taken_us;
    bytes += (int64_t)u->len;
    keys += u->key;
    key_bytes += u->key ? (int64_t)u->len : 0;
    if (out != NULL) {
        fwrite(u->data, 1, u->len, out);
    }
    for (size_t at = 0; sock >= 0 && at < u->len;) {
        ssize_t w = send(sock, u->data + at, u->len - at, MSG_NOSIGNAL);
        if (w <= 0) {
            perror("send");
            exit(1);
        }
        at += (size_t)w;
    }
}

int main(int argc, char **argv) {
    uint64_t w0 = 0, a0 = 1, w1 = 0, a1 = 1;
    struct rusage ru;
    signal(SIGPIPE, SIG_IGN);
    if (argc == 4 && !strcmp(argv[1], "net")) {
        static char buf[1 << 16];
        sock = dial(argv[2]);
        busy(&w0, &a0);
        int64_t t0 = now_us(), end = t0 + atoi(argv[3]) * 1000000LL, sum = 0, t = t0;
        while (t < end) {
            ssize_t w = send(sock, buf, sizeof(buf), MSG_NOSIGNAL);
            if (w <= 0) {
                break;
            }
            sum += w;
            t = now_us();
        }
        busy(&w1, &a1);
        printf("{\"mbit_s\": %.1f, \"cpu_both\": %.3f}\n", (double)sum * 8 / (double)(t - t0), (double)(w1 - w0) / (double)(a1 - a0));
        return 0;
    }
    video_conf_t c = { 1280, 720, 30, 4000000, 30, 0, 30 };
    int secs = 10;
    for (int o; (o = getopt(argc - 1, argv + 1, "s:r:b:t:g:m:fo:n:")) != -1;) {
        switch (o) {
            case 's': sscanf(optarg, "%dx%d", &c.width, &c.height); break;
            case 'r': c.fps = atoi(optarg); break;
            case 'b': c.bitrate = atoi(optarg); break;
            case 't': secs = atoi(optarg); break;
            case 'g': c.gop = atoi(optarg); break;
            case 'm': c.min_fps = atoi(optarg); break;
            case 'f': c.front = 1; break;
            case 'o': out = fopen(optarg, "wb"); break;
            case 'n': sock = dial(optarg); break;
            default: return 2;
        }
    }
    video_t v;
    const char *what;
    int64_t t0 = now_us();
    if (video_open(&v, &c, &what) < 0) {
        printf("{\"failed\": \"%s\", \"errno\": \"%s\"}\n", what, strerror(errno));
        return 1;
    }
    int64_t opened = now_us(), first = 0, end = opened + secs * 1000000LL;
    int fds[2];
    video_fds(&v, fds);
    while (now_us() < end) {
        struct pollfd p[2] = { { fds[0], POLLIN, 0 }, { fds[1], POLLIN | POLLOUT, 0 } };
        // the encoder says POLLOUT while a frame of ours has been read
        int r = poll(p, 2, 2000);
        if (r <= 0) {
            printf("{\"failed\": \"no frame for 2 s\", \"frames\": %u}\n", v.frames);
            video_close(&v);
            return 1;
        }
        if (video_step(&v, unit, NULL) < 0) {
            printf("{\"failed\": \"step\", \"errno\": \"%s\", \"frames\": %u}\n", strerror(errno), v.frames);
            video_close(&v);
            return 1;
        }
        if (n && !first) {
            first = now_us();
            busy(&w0, &a0);
        }
    }
    int64_t took = now_us() - first;
    busy(&w1, &a1);
    getrusage(RUSAGE_SELF, &ru);
    double cpu = (double)(ru.ru_utime.tv_sec + ru.ru_stime.tv_sec) + (double)(ru.ru_utime.tv_usec + ru.ru_stime.tv_usec) / 1e6;
    video_close(&v);
    printf("{\"size\": \"%dx%d\", \"asked_fps\": %d, \"asked_mbit\": %.2f, \"units\": %d, \"fps\": %.2f, \"mbit_s\": %.2f, \"keys\": %d, \"key_kb\": %.0f, "
        "\"lost\": %u, \"errors\": %u, \"open_ms\": %.0f, \"first_ms\": %.0f, \"own_cpu\": %.4f, \"cpu_both\": %.3f",
        v.width, v.height, c.fps, c.bitrate / 1e6, n, (n - 1) * 1e6 / (double)took, (double)bytes * 8 / (double)took, keys, keys ? (double)key_bytes / keys / 1000 : 0.0,
        v.lost, v.errors, (double)(opened - t0) / 1000, (double)(first - t0) / 1000, cpu / ((double)took / 1e6), (double)(w1 - w0) / (double)(a1 - a0));
    spread("sensor_to_h264_us", late, n);
    spread("bytes", size, n);
    spread("gap_us", gap, n);
    printf("}\n");
    return 0;
}
