// nv12: what the camera's frames need on their way to the screen and to a
// file. Plain C with no MicroPython in it, so tools/test-nv12.sh can run it on
// the build machine.
//
// A frame is NV12, full range BT.601 (what JPEG uses too): `height` rows of
// luma, then height/2 rows of interleaved Cb/Cr at half resolution, every row
// `stride` bytes apart.
//
// `rot` turns the picture clockwise by 0, 90, 180 or 270 degrees, `mirror`
// then flips it left to right. `zoom` (256 = 1x) keeps the middle of the
// picture only: at 512, the middle half of its width and of its height.
#ifndef NV12_H
#define NV12_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

typedef struct {
    const uint8_t *data;
    int width, height, stride;
} nv12_frame_t;

// The picture's size once turned.
void nv12_turned_size(const nv12_frame_t *f, int rot, int *w, int *h);

// Draw the frame into a w x h rectangle of 32-bit 0x00RRGGBB pixels whose
// rows are dst_stride bytes apart, scaled (nearest neighbour) to fill the
// rectangle and cropped evenly where the shapes differ. Returns 0, or -1 when
// out of memory.
int nv12_to_xrgb(const nv12_frame_t *f, uint8_t *dst, int dst_stride, int w, int h,
    int rot, int mirror, int zoom);

// Write the frame as a baseline JPEG (4:2:0, quality 1..100): at a zoom,
// the middle of the picture at its own resolution, a smaller picture.
// Returns the number of bytes written, or -1 with errno set.
long nv12_write_jpeg(const nv12_frame_t *f, FILE *out, int quality, int rot, int mirror,
    int zoom);

#endif
