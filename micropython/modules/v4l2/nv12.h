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
    // set for what nv12_half() makes: a Cb/Cr pair for every pixel, those
    // rows 2 * stride apart
    int full_chroma;
} nv12_frame_t;

// The picture's size once turned.
void nv12_turned_size(const nv12_frame_t *f, int rot, int *w, int *h);

// The frame at half its size, every pixel the mean of four, into
// width/2 * height/2 * 3 bytes: a large frame on its way to a small screen,
// where picking every third pixel would make edges crawl.
void nv12_half(const nv12_frame_t *f, uint8_t *data, nv12_frame_t *half);

// Draw the frame into a w x h rectangle of 32-bit 0x00RRGGBB pixels whose
// rows are dst_stride bytes apart, scaled (between the pixels) to fill the
// rectangle and cropped evenly where the shapes differ. pan_x and pan_y move
// what is seen, in 65536ths of the picture, as far as there is picture.
// `tables`, if not NULL, are 3 * 256 bytes that luma, Cb and Cr go through
// first. Returns 0, or -1 when out of memory. Two threads share the work.
int nv12_to_xrgb(const nv12_frame_t *f, uint8_t *dst, int dst_stride, int w, int h,
    int rot, int mirror, int zoom, int pan_x, int pan_y, const uint8_t *tables);

// Write the frame as a baseline JPEG (4:2:0, quality 1..100): at a zoom,
// the middle of the picture at its own resolution, a smaller picture.
// `aspect`, if not 0, cuts it further, to that many 256ths as wide as high.
// `exif`, if not NULL, is an APP1 segment's content ("Exif\0\0", a TIFF
// header, ...), up to 65533 bytes. Returns the number of bytes written, or -1
// with errno set.
long nv12_write_jpeg(const nv12_frame_t *f, FILE *out, int quality, int rot, int mirror,
    int zoom, int aspect, const uint8_t *exif, size_t exif_len);

// The picture that nv12_write_jpeg() would write, as NV12 with rows `stride`
// apart, its size cut down to multiples of `unit` (even). With dst NULL, only
// its size. Returns 0, or -1 with errno set.
int nv12_turn(const nv12_frame_t *f, int rot, int mirror, int zoom, int aspect, int unit,
    uint8_t *dst, int stride, int *width, int *height);

// Read a baseline JPEG, at 1/scale of its size (1, 2, 4 or 8). The picture
// lies in *owner, for free(). Returns 0, or -1 with errno set.
int nv12_read_jpeg(const uint8_t *data, size_t len, int scale, nv12_frame_t *out, uint8_t **owner);

#endif
