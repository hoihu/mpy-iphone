// The camera's pictures, for the phone's own screen. They go through a
// file in memory that the app reads:
//   four uint32: pictures made so far (0: none yet), width, height, 0
//   two places of FULL_W * FULL_H * 4 bytes: picture n is in place n % 2,
//   width * height pixels 0x00RRGGBB without gaps
// They stand upright on the upright phone, and the front camera's are mirrored,
// as in a viewfinder.
#ifndef PREVIEW_H_
#define PREVIEW_H_

#include <stdint.h>

#define FULL_W 750              // the largest they get: the whole screen
#define FULL_H 1334
#define PREVIEW_MS 60           // at least, from one picture to the next

int preview_open(const char *path);         // -1 with errno
void preview_make(const uint8_t *frame, int width, int height, int stride, int rot, int mirror);
void preview_made_up(int rot, int mirror);  // without a camera, to try the app

#endif
