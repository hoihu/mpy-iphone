// A pyramid: its plan, and what stands, burns and lurks in it.
#pragma once
#include "util.h"

#define S 2.4f            // a cell is this wide (metres): corridors and the walls between them
#define HC 4.2f           // height of a corridor
#define HP 3.0f           // height of a carved panel; plain wall above it
#define CHD 5.6f          // how deep the abyss is, down to its water
#define BRIDGE 0.85f      // half the width of a bridge
#define MAXN 47
#define CELLS (MAXN * MAXN)

enum { SOLID, HALL, ROOM };
enum { DN, DE, DS, DW };  // -z, +x, +z, -x
static const int DX[4] = {0, 1, 0, -1}, DZ[4] = {-1, 0, 1, 0};

enum { R_KING, R_CAT, R_OBELISK, R_POOL, R_TREASURE, R_COLUMNS, R_JACKAL, R_GUARDS, R_FOREST, R_ABYSS, R_OASIS, R_TYPES };
enum { ST_ASHLAR, ST_PAINTED, ST_GRANITE, ST_OLD, ST_ROCK };        // how a part is built

typedef struct {
    uint8_t kind, room, style, shaft;      // room: index + 1; shaft: a light well in the ceiling, 2 a large one
    uint8_t dark;                          // the floor: 1 a pit, 2 a pool, 3 an abyss, 4 a bridge over it
    uint8_t stars;                         // painted ceiling
    float h;                               // height of the ceiling
} Cell;

typedef struct { int x, z, w, d, type; float h; } Room;
typedef struct { v3 p; float power; int brazier; int dir; } Torch;          // p: the flame

// props: PK_* say which mesh, see world.c
enum { PK_COLUMN, PK_CAT, PK_OBELISK, PK_SARCO, PK_JACKAL, PK_VASE1, PK_VASE3, PK_URN, PK_POT, PK_CHEST, PK_BOWL,
       PK_RUBBLE, PK_LION, PK_TORCH, PK_BRAZIER, PK_PEDESTAL, PK_BEAM, PK_PLATE, PK_STEP, PK_SKULL,
       PK_BIGCOL, PK_GUARD, PK_HORUS, PK_PALM, PK_REED, PK_BLOCK, PK_DRUM, PK_N };
typedef struct { int kind; v3 p; float yaw, scale; float r, h; int cell; } Prop;   // r, h: what it blocks (0: nothing)

typedef struct { v3 p; int cell, got, kind; } Gem;     // kind 0..: colour
typedef struct { v3 p; int cell, got; } Eye;           // the eye of Horus: shows where you are

enum { T_ARROW_HI, T_ARROW_LO, T_ARROW_FAR, T_PIT, T_SPIKES, T_BLADE, T_FLAME, T_BOULDER, T_DROP, T_SWARM, T_KINDS };
typedef struct {
    int kind, x, z, axis;                  // axis: 0 the corridor runs along x, 1 along z
    int len;                               // cells it reaches over (boulder, far arrow)
    float phase, period;
    float t;                               // running clock, or time since it was set off (-1: armed)
    int shots, state, seen;
    v3 a, b;                               // muzzle or path
} Trap;

typedef struct { v3 p; int cell, got; } Coin;
typedef struct { int x, z; } Spot;
typedef struct { v3 p; float yaw, size; int kind; } Web;       // kind 0 corner web, 1 hanging sheet

#define MAXTORCH 220
#define MAXPROP 900
#define MAXTRAP 120
typedef struct {
    int n, number;                         // cells a side; which pyramid (1..)
    uint32_t seed;
    Cell c[CELLS];
    Room room[24]; int nroom;
    Torch torch[MAXTORCH]; int ntorch;
    Prop prop[MAXPROP]; int nprop;
    Gem gem[16]; int ngem;
    Eye eye[4]; int neye;
    Trap trap[MAXTRAP]; int ntrap;
    Spot spider[64]; int nspider;
    Web web[96]; int nweb;
    Coin coin[260]; int ncoin;
    int sx, sz, sdir;                      // where you start, and which way you look
    float dist[CELLS];                     // steps from the start
} Level;

static inline int at(const Level *l, int x, int z) { return z * l->n + x; }
static inline int inside(const Level *l, int x, int z) { return x >= 0 && z >= 0 && x < l->n && z < l->n; }
static inline int open_(const Level *l, int x, int z) { return inside(l, x, z) && l->c[z * l->n + x].kind != SOLID; }
// where one can stand: not over the abyss
static inline int walk_(const Level *l, int x, int z) { return open_(l, x, z) && l->c[z * l->n + x].dark != 3; }
static inline float wellw(const Cell *c) { return c->shaft == 2 ? 1.9f : 0.95f; }       // a light well's width
static inline v3 centre(int x, int z) { return V((x + 0.5f) * S, 0, (z + 0.5f) * S); }
static inline int cellof(float x) { return (int)floorf(x / S); }

void level_make(Level *l, int number, uint32_t seed);
void level_print(const Level *l);
// straight sight between two points of the plan (walls only); how far as a share of the way
int sees(const Level *l, float x0, float z0, float x1, float z1);
