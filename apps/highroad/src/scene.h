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
    float mood, talk;                  // how the passenger likes the driving, 0..1; is saying something
    float grade;                       // the hour: 0 day, 1 gold, 2 pink evening, 3 night
    float target_ms;                   // time a frame may take: the picture gets coarser to keep it
} Look;

typedef struct Scene Scene;
Scene *scene_open(World *w, float scale);
const char *scene_gpu(Scene *s);
void scene_reset(Scene *s, const Car *c);            // the camera jumps to the car
void scene_start(Scene *s);                          // the camera comes round the car, for a start
void scene_style(Scene *s, int n);                   // for pictures: how she is angry the next time, and
void scene_zoom(Scene *s, float m);                  // how much nearer the camera is
void scene_step(Scene *s, const Car *c, const Look *k, float dt);   // camera, smoke, marks
void scene_draw(Scene *s, const Car *c, const Look *k);             // starts a frame
const uint8_t *scene_take(Scene *s, int *pitch);     // waits for the frame before last; NULL: none yet
void scene_stats(Scene *s, char *out, int n);
int scene_tris(const Scene *s);                       // in the frame drawn last
void scene_sun(Scene *s, float *x, float *y);        // where the sun stands on the screen
