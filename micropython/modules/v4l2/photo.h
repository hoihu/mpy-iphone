// photo: one good picture out of a burst of camera frames. Plain C with no
// MicroPython in it, so tools/test-nv12.sh can run it on the build machine.
//
// The sharpest frame of the burst is the reference. Every other frame is
// lined up with it, tile by tile, and averaged in where it shows the same
// thing: eight frames leave about a third of the noise of one. Where
// something moved, the reference stands alone. The average has more shades
// than one frame's 256, so its shadows can be lifted without banding: that,
// a little more contrast in the small, and sharpening finish the picture.
#ifndef PHOTO_H
#define PHOTO_H

#include <stdint.h>

#include "nv12.h"

#define PHOTO_MAX_FRAMES 16

typedef struct {
    float gain;       // brighten: 1 as exposed, up to 4; 0 picks one for the scene
    float shadows;    // lift the dark parts: 0 not at all .. 1.5 a lot
    float contrast;   // -1 .. 1, 0 as it is
    float detail;     // local contrast: 1 as it is
    float sharpen;    // 0 .. 2
    float saturation; // 1 as it is, 0 black and white
    float warmth;     // -1 cooler .. 1 warmer
    float fade;       // 0 .. 1: black turns to grey, as on an old print
} photo_look_t;

typedef struct {
    int reference;    // which frame was the sharpest
    float merged;     // how many frames went into a pixel, on average
    float noise;      // of one frame, in shades of 255
    float gain;       // what `gain` 0 came to
    float shift;      // how far the frames were apart, in pixels, on average
} photo_stats_t;

// The look with nothing done to the picture.
extern const photo_look_t photo_plain;

// Make a picture of n frames of one size and exposure; `out` gets
// width * height * 3 / 2 bytes of NV12, rows `width` apart. Returns 0, or -1
// when out of memory. Uses `threads` threads (1 or 2).
int photo_develop(const nv12_frame_t *frames, int n, const photo_look_t *look,
    uint8_t *out, int threads, photo_stats_t *stats);

// The gain a look's 0 picks for a picture with n pixels of these shades.
float photo_auto_gain(const uint32_t hist[256], uint32_t n);

// The part of a look that needs no more than a table, for the viewfinder: 256
// shades for the luma and 256 each for Cb and Cr.
void photo_tables(const photo_look_t *look, uint8_t luma[256], uint8_t cb[256], uint8_t cr[256]);

#endif
