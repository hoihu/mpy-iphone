// Host-side driver for modules/v4l2/nv12.c (see tools/test-nv12.sh):
//   nv12_tool jpeg IN.nv12 W H STRIDE ROT MIRROR QUALITY OUT.jpg [ZOOM]
//   nv12_tool xrgb IN.nv12 W H STRIDE ROT MIRROR DW DH OUT.xrgb [ZOOM]
// ZOOM is in 256ths (256 = 1x).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "nv12.h"

int main(int argc, char **argv) {
    if (argc < 10) {
        return 2;
    }
    nv12_frame_t f;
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
            argc > 10 ? atoi(argv[10]) : 256) : -1;
        if (n < 0 || fclose(out) != 0) {
            return 1;
        }
        printf("%ld\n", n);
        return 0;
    }
    if (argc < 11) {
        return 2;
    }
    int dw = atoi(argv[8]), dh = atoi(argv[9]);
    uint8_t *dst = malloc((size_t)dw * dh * 4);
    if (dst == NULL || nv12_to_xrgb(&f, dst, dw * 4, dw, dh, rot, mirror,
        argc > 11 ? atoi(argv[11]) : 256) < 0) {
        return 1;
    }
    FILE *out = fopen(argv[10], "wb");
    if (out == NULL || fwrite(dst, 4, (size_t)dw * dh, out) != (size_t)dw * dh || fclose(out) != 0) {
        return 1;
    }
    return 0;
}
