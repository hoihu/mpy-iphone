// The world as the physics knows it: the land's height, the road, trees,
// and the light that falls on a place.
#pragma once
#include <stdint.h>

typedef struct { float x, y, z, head, curv, bank, rail_l, rail_r; } Track;
#define BANKS 9
extern const float BANK_AT[BANKS];
typedef struct { float x, y, z, scale, species; } Plant;
typedef struct { float x, y, z, scale, species, station; } Tuft;

enum { ASPHALT, SHOULDER, GRASS };

typedef struct {
    char name[24];
    uint32_t kind, w, h, offset, packed, size;
} Entry;

typedef struct {
    // the file
    uint8_t *file;
    int n_entries;
    Entry *entries;
    // measures
    float half, ds, sun_el, sun_az, range, frange;
    float sun[3], sky[3], fog[3], fogs[3], dir[3];
    int gallery, gallery_n, gallery_side;
    int gates[8];
    // the land
    int hn;
    float cell;
    float *h;
    int wn;
    float wcell, wo;
    float *wide;
    int n;                     // samples of the track, ds metres apart
    float (*bank)[2][BANKS];   // heights beside it: left, right; at BANK_AT metres from the middle
    Track *t;
    int n_plants;
    Plant *plants;             // in order of 96 m squares
    int plant_first[33 * 32 + 1];
    int n_tufts;
    Tuft *tufts;
    uint8_t *light;            // a quarter of the light map's pixels: sqrt(sun), sky
    int light_n;
} World;

typedef struct {
    float z, nx, ny;           // height, slope (dz/dx, dz/dy)
    int surface, i;            // what is there; nearest sample of the track
    float s, o;                // metres along the track, metres left of its middle
} Ground;

int world_open(World *w, const char *path);
void *world_entry(World *w, const char *name, Entry *e);     // unpacked, to be freed
float land_z(const World *w, float x, float y);
void ground_at(const World *w, float x, float y, int hint, Ground *g);   // hint: a sample near by, or -1
void light_at(const World *w, float x, float y, float *sun, float *sky); // 0..1, 0..1

static inline float clampf(float x, float a, float b) { return x < a ? a : x > b ? b : x; }
static inline float mixf(float a, float b, float t) { return a + (b - a) * t; }
static inline float smooth(float a, float b, float x) {
    float t = clampf((x - a) / (b - a), 0, 1);
    return t * t * (3 - 2 * t);
}
