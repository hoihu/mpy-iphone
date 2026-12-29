// hwjpeg: the A8's JPEG block, through the kernel's apple-jpeg driver: a
// picture of 8 megapixels in 10 ms written, in 22 ms read. Without the driver
// (a kernel before patches 0020 and 0021), or when it does not like what it
// gets, these return -1 with nothing written, and the caller does it in
// software (nv12.c, jpeg.c).
#ifndef HWJPEG_H
#define HWJPEG_H

#include "nv12.h"

// As nv12_write_jpeg(), but the picture's sides are cut to multiples of 16.
long hw_write_jpeg(const nv12_frame_t *f, FILE *out, int quality, int rot, int mirror,
    int zoom, int aspect, const uint8_t *exif, size_t exif_len);

// As nv12_read_jpeg(), at 1/1 or 1/2 (*out then has full_chroma set).
int hw_read_jpeg(const uint8_t *data, size_t len, int scale, nv12_frame_t *out, uint8_t **owner);

#endif
