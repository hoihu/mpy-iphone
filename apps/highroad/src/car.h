// The player's car: a body on four springs that goes where the thumb says,
// drifts, flies and turns over; and what it can run into.
#pragma once
#include "world.h"

#define N_TRAFFIC 18

// What drives on this road. Lengths in metres: half the length, half the
// width; `tail` is how far behind the middle a trailer hangs on.
enum { COUPE, HATCH, WAGON, SUV, VAN, PICKUP, TRUCK, COACH, TRACTOR, TRAILER, CABRIO, KINDS };       // the last: the player's
typedef struct { const char *name; float hl, hw, high, mass, pace, wheel, axle_f, axle_r, track, tail; } Kind;
extern const Kind KIND[KINDS];
#define TRAILER_AXLE 7.6f      // from the pin the trailer hangs on to its wheels,
#define TRAILER_MID 4.9f       // and to the middle of its body

enum { HIT_NONE, HIT_RAIL, HIT_TREE, HIT_CAR, HIT_WALL, HIT_BUSH };

typedef struct {
    float x, y;                // place of the wheel on the car (forward, left)
    float w;                   // its spin, rad/s
    float turn;                // angle it has rolled through
    float load, slip;          // newton; 1 = at the limit of grip
    float sx, sy;              // slip along and across, in units of the limit
    float ground, sink;        // height of the ground; how far the spring is pressed
    int surface;
    float px, py;              // where it stands in the world
} Wheel;

typedef struct {
    float s, o, v, aim;        // metres along the track, left of the middle, speed (negative: oncoming), lane
    float x, y, z, head, pitch, roll;
    float vx, vy, r;           // after a crash: it slides on its own
    float brake, loose;        // brake light; seconds since it was hit (0: it drives)
    int kind, paint, passed, mark;     // mark: it is there at all
    int i;
    float trailer;             // heading of the trailer, if it pulls one
    float up, vz, hop;         // thrown into the air: how high, how fast, seconds it takes
    int flips;
} Other;

typedef struct {
    float x, y, z, head;       // the middle between the axles, on the ground
    float vx, vy, r;           // forward, left, turning left
    float vz, pitch, roll, dpitch, droll;
    float steer, throttle, brake;
    Wheel w[4];                // front left, front right, rear left, rear right
    int gear;                  // 0 is reverse, 1.. forward
    float rpm, shift;
    float ax, ay;              // what the driver feels, m/s^2
    float damage, wet, snow;   // 0..1; damage goes away by itself
    float aid;                 // how much the car helps to steer, 0..1
    float heat;                // how thick the traffic is, and how much of it comes the other way, 0..1
    int she;                   // she drives: faster, and looser
    float hand;                // the thumb, smoothed
    int drift;                 // 1 to the left, -1 to the right, 0 none
    float charge, rest;        // seconds of it; seconds the thumb has let go of it
    float turbo, daze;         // seconds left; 1: just hit, does not listen .. 0
    float fly, fly_all, keep;  // turning over in the air: seconds left, in all, and the speed it keeps
    float flip, flop;          // how far it has turned over, sideways and forwards
    int flips, nods;           // whole turns of each
    float before;              // speed when this step began
    float air;                 // seconds off the ground
    Ground g;
    Other other[N_TRAFFIC];
    // since the last look: how hard things were (m/s), and what
    float hit, scrape, land;
    int hit_what, gate, near, over, shifted, kick, crashed;     // kick: a turbo from a drift; crashed: a big one
    float hit_x, hit_y, hit_z;
    unsigned seed;
    double time;
} Car;

typedef struct { float steer, gas, brake; } Input;       // steer: -1 right .. 1 left; gas and brake together: the handbrake

void car_place(Car *c, const World *w, int station);
void traffic_place(Car *c, const World *w);
void trailer_at(const Other *o, float *x, float *y);     // the middle of its trailer
void car_step(Car *c, const World *w, const Input *in, float dt);
void car_bot(const Car *c, const World *w, float skill, Input *in);
