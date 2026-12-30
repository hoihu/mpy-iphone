// The two in the car: how they sit, look and wave, what she thinks of the
// driving, and their hair in the wind. All in the car's own frame: x right,
// y forward, z up, from the ground under the middle of the car. Whoever sits
// on the left drives; when they swap, they climb over each other as they go.
#pragma once
#include "car.h"
#include "vec.h"

enum { HIM, HER, HIM_HEAD, HER_HEAD, HIM_UPPER, HIM_FORE, HER_UPPER, HER_FORE, HER_POINT, WHEEL_S, CREW_MESHES };
extern const char *const CREW_MESH[CREW_MESHES];
#define CREW_PARTS 13                                       // body, body, head, head, four arms of two, the wheel: the driver's first
typedef struct { int mesh; Turn m; V3 p; } CrewPart;       // m holds the size, too

#define LOCKS_HER 150
#define LOCKS_HIM 34
#define LOCKS (LOCKS_HER + LOCKS_HIM)
#define LINKS 5
typedef struct { V3 root, dir, p[LINKS + 1], v[LINKS + 1]; float link, wide, shade, phase, stiff; } Lock;

typedef struct { float v, d; } Spring;                      // where something is, and how fast it goes

typedef struct {
    CrewPart part[CREW_PARTS];
    Lock lock[LOCKS];
    Spring side[2], back[2], twist, yaw[2], nod[2], tip[2], duck;       // by seat: the driver, the passenger
    V3 hand[4], palm[4];                                    // the driver's left and right, the passenger's: where they are, where the back of the hand looks
    float t, yell, sulk, cheer, shift, talk;                // seconds left; cheer 0..1
    float hop;                                              // 1..0: on the way to the other seat
    int style, crashes, ready, she;                         // she: she drives
} Crew;

void crew_step(Crew *w, const Car *c, float mood, float talk, float dt);     // mood 0..1; talk: the passenger is saying something
// the hair as strips that face the eye: four corners a link; returns how many corners
typedef struct { float p[3]; signed char n[4]; unsigned char c[4]; } HairV;
int crew_hair(const Crew *w, V3 eye, HairV *out, int from, int to);
