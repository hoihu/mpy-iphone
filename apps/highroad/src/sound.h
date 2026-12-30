// What is heard: the engine, the tyres, the wind, whoever passes by, crashes,
// the passenger's voice and the music, all made while it plays (sound.c).
#pragma once
#include "car.h"

// What the game asks for, a frame's worth
enum { FX_NONE, FX_BIP, FX_GO, FX_GATE, FX_LOVE, FX_LOST, FX_THUNDER, FX_RUSTLE, FX_SWAP };
enum { SAY_CALM, SAY_ANGRY, SAY_SCREAM, SAY_HAPPY, SAY_HIM = 4 };       // + SAY_HIM: he says it
enum { AT_START, DRIVING, OVER };
typedef struct {
    float gain;                // the volume, 0..1
    float mood, grade;         // the passenger's, 0..1; the hour, see scene.h
    int phase, fever;
    int fx[2], pitch[2];       // sounds that begin now, and semitones
    int style;                 // how `line` is said; it is said when it is not empty
    char line[40];
} Hear;

void sound_start(const char *dev);                                  // a thread that plays to dev, /dev/snd/pcm...
void sound_tell(const Hear *h, const Car *c, const World *w);       // once a frame; when it stops, the sound fades and lets go of the speaker
void sound_init(void);                                              // without the thread, for tests (hear.c):
void sound_make(float *out);                                        // the next SOUND_B samples
#define SOUND_FS 48000
#define SOUND_B 480
extern int sound_solo;         // bits: 1 music, 2 engine, 4 tyres and wind, 8 traffic, 16 hits, 32 her, 64 the game's; 0: all
