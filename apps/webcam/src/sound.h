// The phone's microphones as AAC, in step with the pictures. A thread of its
// own reads them: the kernel keeps only 170 ms, less than it takes to start
// the camera.
#ifndef SOUND_H
#define SOUND_H

#include <stdint.h>

#define SOUND_RATE 48000
#define SOUND_FRAME 1024                    // samples a packet
#define SOUND_MAX 1024                      // bytes a packet at most

typedef struct {
    int64_t at;                             // its first sample, in samples of CLOCK_MONOTONIC
    int len;                                // -1: it ended, and `at` is why (errno)
    uint8_t data[SOUND_MAX];
} sound_t;

// Starts it; what comes out is one sound_t after the other, whole, from the
// descriptor this returns. -1 with errno, EBUSY if another program has them.
// made_up: a click at every full second of the clock instead, for tests.
int sound_start(int made_up);
void sound_stop(void);
void sound_front(int front);                // the microphone beside the front camera, or the rear one

#endif
