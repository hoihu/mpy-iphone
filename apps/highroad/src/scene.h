// The picture: everything that is drawn, from the state of the car.
#pragma once
#include "car.h"

#ifndef OUT_W                          // the menu's card is made with others
#define OUT_W 750
#define OUT_H 1334
#endif

typedef struct {
    float wet, overcast, snow, rain;   // 0..1: road, sky, ground, drops in the air
    float lamps;                       // headlights
    float fade[4];                     // a colour over the picture, and how much of it
    float flash;
    int view;                          // 0 behind the car, 1 on the bonnet, 2 circling (the menu's)
    int paint;
    float target_ms;                   // time a frame may take: the picture gets coarser to keep it
} Look;

typedef struct Scene Scene;
Scene *scene_open(World *w, float scale);
const char *scene_gpu(Scene *s);
void scene_reset(Scene *s, const Car *c);            // the camera jumps to the car
void scene_step(Scene *s, const Car *c, const Look *k, float dt);   // camera, smoke, marks
void scene_draw(Scene *s, const Car *c, const Look *k);             // starts a frame
const uint8_t *scene_take(Scene *s, int *pitch);     // waits for the frame before last; NULL: none yet
void scene_stats(Scene *s, char *out, int n);
void scene_sun(Scene *s, float *x, float *y);        // where the sun stands on the screen
