// Host-side driver for modules/v4l2/nv12.c (see tools/test-nv12.sh):
//   nv12_tool jpeg IN.nv12 W H STRIDE ROT MIRROR QUALITY OUT.jpg [ZOOM [ASPECT]]
//   nv12_tool read IN.jpg SCALE OUT.nv12   (prints the size)
//   nv12_tool turn IN.nv12 W H STRIDE ROT MIRROR ZOOM ASPECT UNIT STRIDE2 OUT.nv12   (prints the size)
//   nv12_tool xrgb IN.nv12 W H STRIDE ROT MIRROR DW DH OUT.xrgb [ZOOM]
//   nv12_tool half ... the same, by way of the frame at half its size
//   nv12_tool photo IN.nv12 W H STRIDE FRAMES GAIN SHADOWS CONTRAST DETAIL
//       SHARPEN SATURATION WARMTH FADE THREADS OUT.nv12
// ZOOM is in 256ths (256 = 1x). `photo` reads FRAMES frames, one after the
// other, makes one picture of them (rows W apart) and prints what it found.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "nv12.h"
#include "photo.h"

static int photo(char **argv) {
    int w = atoi(argv[3]), h = atoi(argv[4]), stride = atoi(argv[5]), n = atoi(argv[6]);
    size_t size = (size_t)stride * h * 3 / 2;
    uint8_t *data = malloc(size * n), *out = malloc((size_t)w * h * 3 / 2);
    FILE *in = fopen(argv[2], "rb");
    if (n > PHOTO_MAX_FRAMES || data == NULL || out == NULL || in == NULL || fread(data, size, n, in) != (size_t)n) {
        return 1;
    }
    fclose(in);
    nv12_frame_t f[PHOTO_MAX_FRAMES];
    for (int i = 0; i < n; i++) {
        f[i] = (nv12_frame_t) { data + size * i, w, h, stride, 0 };
    }
    photo_look_t k = { atof(argv[7]), atof(argv[8]), atof(argv[9]), atof(argv[10]),
                       atof(argv[11]), atof(argv[12]), atof(argv[13]), atof(argv[14]) };
    photo_stats_t st;
    if (photo_develop(f, n, &k, out, atoi(argv[15]), &st) < 0) {
        return 1;
    }
    FILE *o = fopen(argv[16], "wb");
    if (o == NULL || fwrite(out, 1, (size_t)w * h * 3 / 2, o) != (size_t)w * h * 3 / 2 || fclose(o) != 0) {
        return 1;
    }
    printf("reference %d merged %.2f noise %.2f gain %.2f shift %.1f\n", st.reference, st.merged,
        st.noise, st.gain, st.shift);
    return 0;
}

static int turn(char **argv) {
    int w = atoi(argv[3]), h = atoi(argv[4]), stride = atoi(argv[5]), stride2 = atoi(argv[11]), tw, th;
    size_t size = (size_t)stride * h * 3 / 2;
    uint8_t *data = malloc(size);
    FILE *in = fopen(argv[2], "rb"), *out = fopen(argv[12], "wb");
    if (data == NULL || in == NULL || out == NULL || fread(data, 1, size, in) != size) {
        return 1;
    }
    nv12_frame_t f = { data, w, h, stride, 0 };
    int a[5];
    for (int i = 0; i < 5; i++) {
        a[i] = atoi(argv[6 + i]);
    }
    if (nv12_turn(&f, a[0], a[1], a[2], a[3], a[4], NULL, 0, &tw, &th) < 0 || tw > stride2) {
        return 1;
    }
    uint8_t *o = calloc(1, (size_t)stride2 * th * 3 / 2);
    if (nv12_turn(&f, a[0], a[1], a[2], a[3], a[4], o, stride2, &tw, &th) < 0) {
        return 1;
    }
    fwrite(o, 1, (size_t)stride2 * th * 3 / 2, out);
    printf("%d %d\n", tw, th);
    return fclose(out) != 0;
}

static int read_jpeg(char **argv) {
    FILE *in = fopen(argv[2], "rb");
    static uint8_t data[8 << 20];
    size_t n = in ? fread(data, 1, sizeof(data), in) : 0;
    nv12_frame_t f;
    uint8_t *owner;
    if (nv12_read_jpeg(data, n, atoi(argv[3]), &f, &owner) < 0) {
        perror("read");
        return 1;
    }
    FILE *out = fopen(argv[4], "wb");
    size_t size = (size_t)f.stride * f.height * 3 / 2;
    if (out == NULL || fwrite(f.data, 1, size, out) != size || fclose(out) != 0) {
        return 1;
    }
    printf("%d %d\n", f.width, f.height);
    free(owner);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 5 && strcmp(argv[1], "read") == 0) {
        return read_jpeg(argv);
    }
    if (argc == 13 && strcmp(argv[1], "turn") == 0) {
        return turn(argv);
    }
    if (argc == 17 && strcmp(argv[1], "photo") == 0) {
        return photo(argv);
    }
    if (argc < 10) {
        return 2;
    }
    nv12_frame_t f = { 0 };
    f.width = atoi(argv[3]);
    f.height = atoi(argv[4]);
    f.stride = atoi(argv[5]);
    int rot = atoi(argv[6]), mirror = atoi(argv[7]);
    size_t size = (size_t)f.stride * f.height * 3 / 2;
    uint8_t *data = malloc(size);
    FILE *in = fopen(argv[2], "rb");
    if (data == NULL || in == NULL || fread(data, 1, size, in) != size) {
        return 1;
    }
    fclose(in);
    f.data = data;
    if (strcmp(argv[1], "jpeg") == 0) {
        FILE *out = fopen(argv[9], "wb");
        long n = out ? nv12_write_jpeg(&f, out, atoi(argv[8]), rot, mirror,
            argc > 10 ? atoi(argv[10]) : 256, argc > 11 ? atoi(argv[11]) : 0, NULL, 0) : -1;
        if (n < 0 || fclose(out) != 0) {
            return 1;
        }
        printf("%ld\n", n);
        return 0;
    }
    if (argc < 11) {
        return 2;
    }
    if (strcmp(argv[1], "half") == 0) {
        nv12_frame_t half;
        nv12_half(&f, malloc((size_t)f.width * f.height), &half);
        f = half;
    }
    int dw = atoi(argv[8]), dh = atoi(argv[9]);
    uint8_t *dst = malloc((size_t)dw * dh * 4);
    if (dst == NULL || nv12_to_xrgb(&f, dst, dw * 4, dw, dh, rot, mirror,
        argc > 11 ? atoi(argv[11]) : 256, 0, 0, NULL) < 0) {
        return 1;
    }
    FILE *out = fopen(argv[10], "wb");
    if (out == NULL || fwrite(dst, 4, (size_t)dw * dh, out) != (size_t)dw * dh || fclose(out) != 0) {
        return 1;
    }
    return 0;
}
