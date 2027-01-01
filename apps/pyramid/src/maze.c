// The architect: plans a pyramid. It has parts one behind the other, with a
// guardian at each way from one to the next: the gold he asks for always lies
// before him. Rooms first, then corridors wound round them, a few loops, light
// so that no place is dark, and then what there is to find.
#include "maze.h"

static Rng R;
static int uf[CELLS];
static int find(int a) { while (uf[a] != a) a = uf[a] = uf[uf[a]]; return a; }

// may the wall between two places go? Only inside one part of the pyramid
static int may(const Level *l, int x, int z) {
    if (!inside(l, x, z) || l->c[at(l, x, z)].no) return 0;
    int h = !(x & 1);
    return l->c[h ? at(l, x - 1, z) : at(l, x, z - 1)].zone == l->c[h ? at(l, x + 1, z) : at(l, x, z + 1)].zone;
}

static void carve(Level *l, int x, int z) {
    Cell *c = &l->c[at(l, x, z)];
    if (c->kind == SOLID) { c->kind = HALL; c->h = HC; }
}

static void dfs(Level *l, int sx, int sz) {
    static int st[CELLS][3];
    int n = 0, dir = rndi(&R, 4);
    carve(l, sx, sz);
    st[n][0] = sx; st[n][1] = sz; st[n++][2] = dir;
    while (n) {
        int x = st[n - 1][0], z = st[n - 1][1], d0 = st[n - 1][2], opt[4], k = 0;
        for (int d = 0; d < 4; d++) {
            int nx = x + 2 * DX[d], nz = z + 2 * DZ[d];
            if (nx > 0 && nz > 0 && nx < l->n - 1 && nz < l->n - 1 && l->c[at(l, nx, nz)].kind == SOLID && may(l, x + DX[d], z + DZ[d])) opt[k++] = d;
        }
        if (!k) { n--; continue; }
        int d = opt[rndi(&R, k)];
        for (int i = 0; i < k; i++) if (opt[i] == d0 && rndf(&R) < 0.42f) d = d0;   // straight on, often: long views
        carve(l, x + DX[d], z + DZ[d]);
        carve(l, x + 2 * DX[d], z + 2 * DZ[d]);
        uf[find(at(l, x + 2 * DX[d], z + 2 * DZ[d]))] = find(at(l, sx, sz));
        st[n][0] = x + 2 * DX[d]; st[n][1] = z + 2 * DZ[d]; st[n++][2] = d;
    }
}

int sees(const Level *l, float x0, float z0, float x1, float z1) {
    int x = cellof(x0), z = cellof(z0), ex = cellof(x1), ez = cellof(z1);
    float dx = x1 - x0, dz = z1 - z0;
    int sx = dx > 0 ? 1 : -1, sz = dz > 0 ? 1 : -1;
    float tx = dx ? ((x + (dx > 0)) * S - x0) / dx : 1e9f, tz = dz ? ((z + (dz > 0)) * S - z0) / dz : 1e9f;
    float ax = dx ? S / fabsf(dx) : 1e9f, az = dz ? S / fabsf(dz) : 1e9f;
    for (int i = 0; i < 200; i++) {
        if (!open_(l, x, z)) return 0;
        if (x == ex && z == ez) return 1;
        if (tx < tz) { x += sx; tx += ax; } else { z += sz; tz += az; }
    }
    return 0;
}

static void flood(Level *l, int sx, int sz, float *d) {
    static int q[CELLS];
    int a = 0, b = 0;
    for (int i = 0; i < l->n * l->n; i++) d[i] = -1;
    d[at(l, sx, sz)] = 0; q[b++] = at(l, sx, sz);
    while (a < b) {
        int c = q[a++], x = c % l->n, z = c / l->n;
        for (int k = 0; k < 4; k++) if (walk_(l, x + DX[k], z + DZ[k])) {
            int o = at(l, x + DX[k], z + DZ[k]);
            if (d[o] < 0) { d[o] = d[c] + 1; q[b++] = o; }
        }
    }
}

static int nopen(const Level *l, int x, int z) {
    int k = 0;
    for (int d = 0; d < 4; d++) k += open_(l, x + DX[d], z + DZ[d]);
    return k;
}

static Prop *prop(Level *l, int kind, v3 p, float yaw, float scale, float r, float h) {
    static Prop spare;
    Prop *o = l->nprop < MAXPROP ? &l->prop[l->nprop++] : &spare;
    *o = (Prop){kind, p, yaw, scale, r, h, 0};
    o->cell = at(l, cellof(p.x), cellof(p.z));
    return o;
}

static void jar(Level *l, v3 p, int gold) {
    if (l->njar >= 48 || l->nprop >= MAXPROP) return;
    int urn = rndf(&R) < .4f;
    l->jar[l->njar++] = (Jar){l->nprop, gold, 0};
    prop(l, urn ? PK_URN : PK_POT, p, rndr(&R, 0, 6.28f), urn ? rndr(&R, 1.5f, 1.8f) : rndr(&R, 1.9f, 2.4f), .26f, .6f);
}

static void torch(Level *l, int x, int z, int d) {
    if (l->ntorch >= MAXTORCH) return;
    v3 c = centre(x, z), o = V(DX[d], 0, DZ[d]);
    v3 wall = mad(c, o, S * 0.5f);
    float side = 0;
    Torch *t = &l->torch[l->ntorch++];
    v3 tan = V(-o.z, 0, o.x);
    t->p = add(mad(mad(wall, o, -0.26f), tan, side), V(0, 2.50f, 0));
    t->power = 1.1f; t->brazier = 0; t->dir = d;
    prop(l, PK_TORCH, V(wall.x + tan.x * side, 2.10f, wall.z + tan.z * side), atan2f(-o.x, -o.z), 1, 0, 0);
}

static void brazier(Level *l, float x, float z, float power) {
    if (l->ntorch >= MAXTORCH) return;
    Torch *t = &l->torch[l->ntorch++];
    t->p = V(x, 1.42f, z); t->power = power; t->brazier = 1; t->dir = 0;
    prop(l, PK_BRAZIER, V(x, 0, z), rndr(&R, 0, 6.28f), 1, 0.36f, 1.1f);
}

static void furnish(Level *l, Room *r) {
    float x0 = r->x * S, z0 = r->z * S, x1 = (r->x + r->w) * S, z1 = (r->z + r->d) * S;
    v3 m = V((x0 + x1) / 2, 0, (z0 + z1) / 2);
    int big = r->w > 3 || r->d > 3, dd = 0, wide = r->w >= r->d;
    for (int d = 0; d < 4; d++)
        for (int i = 0; i < (d & 1 ? r->d : r->w); i++) {
            int x = d == DE ? r->x + r->w : d == DW ? r->x - 1 : r->x + i, z = d == DS ? r->z + r->d : d == DN ? r->z - 1 : r->z + i;
            if (open_(l, x, z)) dd = d;
        }
    float face = atan2f(DX[dd], DZ[dd]);               // things look at a door
    int door[4], free_ = 1;                             // corners: north-west, north-east, south-west, south-east
    for (int i = 0; i < 4; i++) {
        int cx = i & 1 ? r->x + r->w - 1 : r->x, cz = i & 2 ? r->z + r->d - 1 : r->z;
        door[i] = open_(l, cx + (i & 1 ? 1 : -1), cz) || open_(l, cx, cz + (i & 2 ? 1 : -1));
    }
    // fires in the corners, but never in a doorway; in small rooms two will do
    for (int i = 0, n = 0; i < 4; i++) {
        static const int pick[4] = {0, 3, 1, 2};
        int c = pick[i];
        if (r->type == R_EXIT || r->type == R_JARS) break;       // daylight is enough; or room for jars
        if (door[c] || (!big && (n == 2 || c == 2)) || (r->type == R_OASIS && n == 2)) continue;
        brazier(l, c & 1 ? x1 - 0.68f : x0 + 0.68f, c & 2 ? z1 - 0.68f : z0 + 0.68f, big ? 2.1f : 1.3f);
        if (c == 1) free_ = 0;
        n++;
    }
    Cell *mid = &l->c[at(l, r->x + r->w / 2, r->z + r->d / 2)];
    mid->shaft = 1;
#define AT(a, b) V(x0 + ((a) + .5f) * S, 0, z0 + ((b) + .5f) * S)        // the middle of the room's cell a, b
    switch (r->type) {
    case R_KING:
        prop(l, PK_STEP, m, 0, 1, 0, 0);
        prop(l, PK_SARCO, V(m.x, 0.24f, m.z), face, 1, 1.0f, 1.1f);
        for (int i = 0; i < 4; i++) {
            float q = r->w > 5 ? 1.9f * S : S;
            prop(l, r->w > 5 ? PK_BIGCOL : PK_COLUMN, V(m.x + (i & 1 ? q : -q), 0, m.z + (i & 2 ? q : -q)), rndi(&R, 4) * 1.5708f, r->w > 5 ? 1 : r->h / 3.0f, r->w > 5 ? .66f : .46f, r->h);
        }
        if (r->w > 5) for (int i = -1; i <= 1; i += 2) {   // two guardians behind the king
            v3 bk = V(-DX[dd], 0, -DZ[dd]), sd = V(bk.z, 0, -bk.x);
            prop(l, i < 0 ? PK_GUARD : PK_HORUS, mad(mad(m, bk, 2.75f * S), sd, i * 1.05f * S), face, 1, .55f, 3.6f);
        }
        break;
    case R_CAT:
        prop(l, PK_PEDESTAL, m, 0, 1.5f, 0.50f, 1.08f);        // and on it, the cat itself
        l->cat = V(m.x, 1.08f, m.z);
        break;
    case R_JARS:                                       // along the walls, between the doors
        for (int d = 0; d < 4; d++) for (int i = 0; i < 3; i++) {
            int x = d == DE ? r->x + 2 : d == DW ? r->x : r->x + i, z = d == DS ? r->z + 2 : d == DN ? r->z : r->z + i;
            if (open_(l, x + DX[d], z + DZ[d]) || (i != 1 && rndf(&R) < .45f)) continue;
            v3 o = V(DX[d], 0, DZ[d]), t = V(-o.z, 0, o.x);
            jar(l, mad(mad(centre(x, z), o, S * .5f - .36f), t, rndr(&R, -.25f, .25f)), 2);
        }
        prop(l, PK_COLUMN, m, 0, r->h / 3.0f, .46f, r->h);
        mid->shaft = 0;
        l->c[at(l, r->x, r->z)].shaft = 1;
        l->c[at(l, r->x + 2, r->z + 2)].shaft = 1;
        break;
    case R_EXIT:
        mid->shaft = 2;
        for (int i = -1; i <= 1; i += 2) {
            prop(l, PK_PALM, V(m.x + i * 1.15f * S, 0, m.z - .55f * S), rndr(&R, 0, 6.28f), rndr(&R, .95f, 1.1f), .22f, 4);
            for (int k = 0; k < 2; k++) prop(l, PK_REED, V(m.x + i * (1.25f + .1f * k) * S, 0, m.z + (.2f + .5f * k) * S), rndr(&R, 0, 6.28f), rndr(&R, .8f, 1.2f), 0, 0);
        }
        l->door = V(m.x, 0, z0 + .06f);
        break;
    case R_JACKAL:
        prop(l, PK_JACKAL, m, face, 1.25f, 0.95f, 1.8f);
        break;
    case R_OBELISK:
        prop(l, PK_OBELISK, m, 0, 1.25f, 0.68f, 4);
        break;
    case R_TREASURE:
        prop(l, PK_CHEST, m, face, 1.5f, 0.6f, 0.9f);
        for (int i = 0; i < 6; i++) {
            float a = i * 1.047f + 0.5f, q = rndr(&R, 0.95f, 1.25f);
            static const int k[6] = {PK_VASE1, PK_VASE3, PK_URN, PK_BOWL, PK_VASE3, PK_POT};
            prop(l, k[i], V(m.x + cosf(a) * q, 0, m.z + sinf(a) * q), rndr(&R, 0, 6), rndr(&R, 1.5f, 2.0f), 0.24f, 0.7f);
        }
        break;
    case R_COLUMNS:
        for (int i = 0; i < 4; i++) {
            float a = i * 1.5708f + 0.785f;
            prop(l, PK_COLUMN, V(m.x + cosf(a) * 1.75f, 0, m.z + sinf(a) * 1.75f), i * 1.57f, r->h / 3.0f, 0.46f, r->h);
        }
        break;
    case R_POOL:                                       // world.c digs it
        mid->dark = 2;
        break;
    case R_GUARDS:                                     // two rows of giants, and the way between them
        for (int i = 0; i < (wide ? r->w : r->d) / 2; i++) for (int s = 0; s < 2; s++) {
            int a = 1 + 2 * i, b = s ? (wide ? r->d : r->w) - 1 : 0;
            v3 p = wide ? AT(a, b) : AT(b, a);
            int solid = wide ? !open_(l, r->x + a, s ? r->z + r->d : r->z - 1) : !open_(l, s ? r->x + r->w : r->x - 1, r->z + a);
            if (wide) p.z += s ? .25f : -.25f; else p.x += s ? .25f : -.25f;
            if (solid) prop(l, (i + s) & 1 ? PK_HORUS : PK_GUARD, p, wide ? (s ? 3.14159f : 0) : (s ? -1.5708f : 1.5708f), 1, .55f, 3.6f);
        }
        for (int i = -1; i <= 1; i += 2) l->c[at(l, r->x + r->w / 2 + (wide ? 2 * i : 0), r->z + r->d / 2 + (wide ? 0 : 2 * i))].shaft = 1;
        mid->shaft = 0;
        for (int s = -1; s <= 1; s += 2) for (int i = -1; i <= 1; i += 2) brazier(l, m.x + (wide ? i * S : s * 1.35f * S), m.z + (wide ? s * 1.35f * S : i * S), 1.5f);
        break;
    case R_FOREST:                                     // columns like trees
        for (int b = 1; b < r->d; b += 2) for (int a = 1; a < r->w; a += 2)
            if (a != r->w / 2 || b != r->d / 2) prop(l, PK_BIGCOL, AT(a, b), rndi(&R, 4) * 1.5708f, 1, .66f, r->h);
        if (r->w > 5 && r->d > 5) prop(l, PK_OBELISK, m, 0, 1.4f, .75f, 5);
        break;
    case R_ABYSS:
        for (int b = 0; b < r->d; b++) for (int a = 0; a < r->w; a++) {
            int u = wide ? a : b, v = wide ? b : a, ul = wide ? r->w : r->d, vl = wide ? r->d : r->w;
            if (u > 0 && u < ul - 1) l->c[at(l, r->x + a, r->z + b)].dark = v == vl / 2 ? 4 : 3;
        }
        break;
    case R_OASIS: {
        mid->dark = 2; mid->shaft = 2;
        l->c[at(l, r->x + 1, r->z + r->d - 2)].shaft = 2;
        l->c[at(l, r->x + r->w - 2, r->z + 1)].shaft = 1;
        static const float pal[6][2] = {{-1.05f, -.95f}, {1.15f, .85f}, {-.95f, 1.2f}, {1.25f, -1.1f}, {-1.75f, .1f}, {.2f, -1.7f}};
        for (int i = 0; i < 6; i++) prop(l, PK_PALM, V(m.x + pal[i][0] * S, 0, m.z + pal[i][1] * S), rndr(&R, 0, 6.28f), rndr(&R, .82f, 1.12f), .22f, 4);
        for (int i = 0; i < 9; i++) {
            float a = i * .698f + rndr(&R, -.2f, .2f), q = rndr(&R, 1.48f, 1.75f);
            prop(l, PK_REED, V(m.x + cosf(a) * q, 0, m.z + sinf(a) * q), rndr(&R, 0, 6.28f), rndr(&R, .8f, 1.25f), 0, 0);
        }
        break;
    }
    }
    if (r->type != R_TREASURE && r->type != R_POOL && !big && free_ && !door[1] && r->type != R_JARS && r->type != R_EXIT && r->type != R_CAT) {
        jar(l, V(x1 - 0.6f, 0, z0 + 0.6f), 2);
    }
}

// a corridor that runs straight here: 0 along x, 1 along z, -1 neither
static int straight(const Level *l, int x, int z) {
    if (!open_(l, x, z) || l->c[at(l, x, z)].kind != HALL) return -1;
    int e = open_(l, x + 1, z), w = open_(l, x - 1, z), n = open_(l, x, z - 1), s = open_(l, x, z + 1);
    if (e && w && !n && !s) return 0;
    if (n && s && !e && !w) return 1;
    return -1;
}

// gold that lies about in one part: scarabs and what is behind the secret door come on top
int level_gold(const Level *l, int zone) {
    int g = 0;
    for (int i = 0; i < l->ncoin; i++) g += l->c[l->coin[i].cell].zone == zone;
    for (int i = 0; i < l->njar; i++) if (l->c[l->prop[l->jar[i].prop].cell].zone == zone) g += l->jar[i].gold;
    return g;
}

static int put_room(Level *l, int type, int w, int z0, int z1, int zone, int gap) {      // somewhere between two rows
    for (int t = 0; t < 400; t++) {
        int x = 1 + 2 * rndi(&R, (l->n - w) / 2), z = z0 + 2 * rndi(&R, (z1 - z0 - w + 1) / 2 + 1), ok = z + w - 1 <= z1;
        for (int b = z - gap; b < z + w + gap && ok; b++) for (int a = x - gap; a < x + w + gap; a++) if (inside(l, a, b) && (l->c[at(l, a, b)].kind != SOLID || l->c[at(l, a, b)].no)) ok = 0;
        if (!ok || l->nroom >= 24) continue;
        Room *r = &l->room[l->nroom++];
        *r = (Room){x, z, w, w, type, type == R_KING ? 6.0f : type == R_OASIS ? 7.0f : type == R_EXIT ? 5.6f : 4.9f};
        for (int b = z; b < z + w; b++) for (int a = x; a < x + w; a++) {
            Cell *c = &l->c[at(l, a, b)];
            c->kind = ROOM; c->room = (uint8_t)l->nroom; c->h = r->h; c->zone = (uint8_t)zone;
            uf[find(at(l, a, b))] = find(at(l, x, z));
        }
        return l->nroom - 1;
    }
    return -1;
}

// A guardian in the south wall of a room; he slides aside to where nothing else is.
static void put_gate(Level *l, const Room *r, int price) {
    int z = r->z + r->d, w = r->x >= 3, e = r->x + r->w <= l->n - 3, side = w && (!e || rndi(&R, 2)) ? -1 : 1, x = side < 0 ? r->x : r->x + r->w - 1;
    Gate *g = &l->gate[l->ngate++];
    *g = (Gate){x, z, side, price, 0, add(centre(x, z + 1), V(side * .80f, 0, -.45f)), 0};
    l->c[at(l, x, z)].no = l->c[at(l, x + side, z)].no = 1;
    for (int i = -1; i <= 1; i++) l->c[at(l, x + side, z + i)].no = 1;
    l->c[at(l, x + 2 * side, z)].no = 1;
    l->c[at(l, x, z + 1)].no = 2;                        // (2: a place to keep free, not a wall to keep)
}

static int blocked_(const Level *l, v3 p, float r) {
    for (int k = 0; k < l->nprop; k++) if (l->prop[k].r > 0 && hypotf(l->prop[k].p.x - p.x, l->prop[k].p.z - p.z) < l->prop[k].r + r) return 1;
    return 0;
}

static int make(Level *l, int number, uint32_t seed) {
    memset(l, 0, sizeof *l);
    l->number = number;
    l->seed = seed;
    R.s = hash32(seed * 31u + (uint32_t)number * 7919u) | 1;
    int n = l->n = 23, N = n * n, mid = 14;                // the wall between the first part, in the south, and the second
    for (int i = 0; i < N; i++) uf[i] = i;

    // the rooms, from the way out to the way in
    int ex = put_room(l, R_EXIT, 3, 1, 3, 3, 0);
    put_gate(l, &l->room[ex], 40);
    int ca = put_room(l, R_CAT, 3, mid - 3, mid - 1, 2, 1);
    put_gate(l, &l->room[ca], 20);
    Gate *g1 = &l->gate[1], *g2 = &l->gate[0];
    if (put_room(l, R_KING, 5, 1, mid - 1, 2, 1) < 0 || put_room(l, R_OASIS, 5, 1, mid - 1, 2, 1) < 0) return 0;
    if (put_room(l, R_JARS, 3, mid + 1, n - 2, 1, 1) < 0) return 0;
    static const int small[3] = {R_OBELISK, R_POOL, R_COLUMNS};
    put_room(l, small[rndi(&R, 3)], 3, mid + 1, n - 2, 1, 1);
    for (int z = 1; z < n; z += 2) for (int x = 1; x < n; x += 2) {
        Cell *c = &l->c[at(l, x, z)];
        if (!c->zone) c->zone = z > mid ? 1 : 2;
    }
    // the border between the two is no straight line
    for (int x = 1; x < n; x += 2) {
        int z = mid - 1;
        if (abs(x - g1->x) < 5 || l->c[at(l, x, z)].kind != SOLID || rndf(&R) > .5f) continue;
        l->c[at(l, x, z)].zone = 1;
    }
    // the secret chamber: one place of the second part, shut off from all others
    Secret *sc = &l->secret;
    for (int t = 0; t < 500 && !sc->x; t++) {
        int x = 1 + 2 * rndi(&R, n / 2), z = 1 + 2 * rndi(&R, mid / 2), d = rndi(&R, 4), px = x + 2 * DX[d], pz = z + 2 * DZ[d];
        if (!inside(l, px, pz) || l->c[at(l, x, z)].kind != SOLID || l->c[at(l, px, pz)].kind != SOLID || l->c[at(l, x, z)].zone != 2 || l->c[at(l, px, pz)].zone != 2) continue;
        if (l->c[at(l, x, z)].no || l->c[at(l, px, pz)].no || l->c[at(l, x + DX[d], z + DZ[d])].no) continue;
        if (abs(x - g1->x) + abs(z - g1->z) < 9 || abs(px - g2->x) + abs(pz - g2->z) < 3) continue;
        *sc = (Secret){.x = x + DX[d], .z = z + DZ[d], .dir = d};
        l->c[at(l, x, z)].zone = 9;
        l->c[at(l, x, z)].no = 2;
        l->c[at(l, px, pz)].no = 2;
        carve(l, x, z);
    }
    if (!sc->x) return 0;
    for (int z = 1; z < n; z += 2) for (int x = 1; x < n; x += 2)
        if (l->c[at(l, x, z)].kind == SOLID) dfs(l, x, z);
    // doors: join what is apart, then two or three for every room
    static Spot e[CELLS];
    int ne = 0;
    for (int z = 1; z < n - 1; z++) for (int x = 1; x < n - 1; x++) if (((x ^ z) & 1) && l->c[at(l, x, z)].kind == SOLID && may(l, x, z)) e[ne++] = (Spot){x, z};
    for (int i = ne - 1; i > 0; i--) { int j = rndi(&R, i + 1); Spot t = e[i]; e[i] = e[j]; e[j] = t; }
    int doors[26] = {0};
    for (int pass = 0; pass < 2; pass++) for (int i = 0; i < ne; i++) {
        int x = e[i].x, z = e[i].z, h = x & 1 ? 0 : 1;     // h: the wall stands between west and east
        int a = h ? at(l, x - 1, z) : at(l, x, z - 1), b = h ? at(l, x + 1, z) : at(l, x, z + 1);
        if (l->c[at(l, x, z)].kind != SOLID || l->c[a].dark || l->c[b].dark) continue;
        int ra = l->c[a].room, rb = l->c[b].room, room = ra ? ra : rb, join = find(a) != find(b);
        int side = 0;                                       // never two doors side by side
        for (int d = 0; d < 4; d++) for (int s = 1; s <= 2; s++) if (room && inside(l, x + DX[d] * s, z + DZ[d] * s)) {
            const Cell *c = &l->c[at(l, x + DX[d] * s, z + DZ[d] * s)];
            if ((h ? d == DN || d == DS : d == DE || d == DW) && c->kind == HALL && (s == 2)) side = 1;
        }
        int go = join;
        if (pass == 1 && room && !join) go = doors[room] < (l->room[room - 1].w > 3 ? 4 : 2) && !side;
        if (!go) continue;
        carve(l, x, z);
        uf[find(a)] = find(b);
        if (ra) doors[ra]++;
        if (rb) doors[rb]++;
    }
    // most dead ends open into loops: one comes round again, and need not turn back
    for (int z = 1; z < n; z += 2) for (int x = 1; x < n; x += 2) {
        if (l->c[at(l, x, z)].kind != HALL || nopen(l, x, z) != 1 || rndf(&R) > 0.7f || l->c[at(l, x, z)].zone == 9) continue;
        int d0 = rndi(&R, 4);
        for (int i = 0; i < 4; i++) {
            int d = (d0 + i) & 3, mx = x + DX[d], mz = z + DZ[d], tx = x + 2 * DX[d], tz = z + 2 * DZ[d];
            if (inside(l, tx, tz) && !open_(l, mx, mz) && l->c[at(l, tx, tz)].kind == HALL && may(l, mx, mz)) { carve(l, mx, mz); break; }
        }
    }
    // the ways the guardians and the slab stand in
    for (int i = 0; i < l->ngate; i++) {
        const Gate *g = &l->gate[i];
        for (int k = 0; k < 2; k++) { carve(l, g->x + k * g->side, g->z); l->c[at(l, g->x + k * g->side, g->z)].zone = l->c[at(l, g->x, g->z - 1)].zone; }
    }
    carve(l, sc->x, sc->z);
    l->c[at(l, sc->x, sc->z)].zone = 9;
    l->c[at(l, sc->x, sc->z)].no = 1;
    for (int z = 0; z < n; z++) for (int x = 0; x < n; x++) {       // what lies between two places of a part belongs to it
        Cell *c = &l->c[at(l, x, z)];
        if (c->kind != SOLID && !c->zone) c->zone = l->c[x & 1 ? at(l, x, z - 1) : at(l, x - 1, z)].zone;
    }
    // the four quarters are built each in its way; the bare rock is left for darker places
    int perm[4] = {ST_ASHLAR, ST_PAINTED, ST_GRANITE, ST_OLD};
    for (int i = 3; i > 0; i--) { int j = rndi(&R, i + 1), t = perm[i]; perm[i] = perm[j]; perm[j] = t; }
    for (int z = 0; z < n; z++) for (int x = 0; x < n; x++) {
        Cell *c = &l->c[at(l, x, z)];
        int q = c->room ? (l->room[c->room - 1].x + l->room[c->room - 1].w / 2 > n / 2) + 2 * (l->room[c->room - 1].z + l->room[c->room - 1].d / 2 > n / 2) : (x > n / 2) + 2 * (z > n / 2);
        c->style = (uint8_t)perm[q];
        if (c->room) { int t = l->room[c->room - 1].type; c->stars = t == R_KING || c->style == ST_PAINTED; if (t == R_KING) c->style = ST_PAINTED; } else c->stars = c->style == ST_PAINTED;
    }
    // the start: in the south, well away from the first guardian
    float bestd = -1;
    for (int x = 1; x < n; x += 2) {
        int z = n - 2;
        if (l->c[at(l, x, z)].kind != HALL) continue;
        float s = abs(x - g1->x) + rndr(&R, 0, 4) + (nopen(l, x, z) == 1 ? 4 : 0);
        if (s > bestd) { bestd = s; l->sx = x; l->sz = z; }
    }
    if (bestd < 0) return 0;
    flood(l, l->sx, l->sz, l->dist);
    for (int i = 0; i < N; i++) if (l->c[i].kind != SOLID && l->dist[i] < 0) return 0;
    float far = -1;
    for (int d = 0; d < 4; d++) {                           // look down the longest way
        int k = 0;
        while (open_(l, l->sx + DX[d] * (k + 1), l->sz + DZ[d] * (k + 1))) k++;
        if (k > far) { far = k; l->sdir = d; }
    }
    for (int i = 0; i < l->nroom; i++) furnish(l, &l->room[i]);
    // the guardians' bowls, and the chest
    for (int i = 0; i < l->ngate; i++) {
        prop(l, PK_PEDESTAL, l->gate[i].bowl, 0, 1.05f, .30f, .8f);
        prop(l, PK_BOWL, add(l->gate[i].bowl, V(0, .74f, 0)), 0, 1.15f, 0, 0);
    }
    int cx = sc->x - DX[sc->dir], cz = sc->z - DZ[sc->dir];
    l->c[at(l, cx, cz)].shaft = 1;
    sc->chest = l->nprop;
    prop(l, PK_CHEST, mad(centre(cx, cz), V(DX[sc->dir], 0, DZ[sc->dir]), -.45f), atan2f(DX[sc->dir], DZ[sc->dir]), 1.6f, .48f, .7f);

    // light wells in the corridors, well apart
    for (int t = 0, put = 0; t < 1500 && put < 2 + N / 55; t++) {
        int x = 1 + rndi(&R, n - 2), z = 1 + rndi(&R, n - 2), ok = 1;
        if (l->c[at(l, x, z)].kind != HALL || l->c[at(l, x, z)].no) continue;
        for (int b = -4; b <= 4 && ok; b++) for (int a = -4; a <= 4; a++)
            if (inside(l, x + a, z + b) && l->c[at(l, x + a, z + b)].shaft && a * a + b * b < 14) ok = 0;
        if (ok) { l->c[at(l, x, z)].shaft = 1; put++; }
    }
    // torches: wherever no flame and no sun is near enough in sight
    static int ord[CELLS];
    for (int i = 0; i < N; i++) ord[i] = i;
    for (int i = N - 1; i > 0; i--) { int j = rndi(&R, i + 1), t = ord[i]; ord[i] = ord[j]; ord[j] = t; }
    for (int pass = 0; pass < 2; pass++) for (int i = 0; i < N; i++) {
        int x = ord[i] % n, z = ord[i] / n;
        if (l->c[ord[i]].kind != HALL || l->c[ord[i]].no == 1) continue;
        if (pass == 0 && nopen(l, x, z) == 2 && straight(l, x, z) >= 0) continue;    // corners and crossings first
        v3 c = centre(x, z);
        float near_ = 1e9f;
        for (int t = 0; t < l->ntorch; t++) {
            float d = hypotf(l->torch[t].p.x - c.x, l->torch[t].p.z - c.z);
            if (d < near_ && sees(l, c.x, c.z, l->torch[t].p.x, l->torch[t].p.z)) near_ = d;
        }
        for (int b = -2; b <= 2; b++) for (int a = -2; a <= 2; a++)
            if (inside(l, x + a, z + b) && l->c[at(l, x + a, z + b)].shaft) {
                v3 q = centre(x + a, z + b);
                if (sees(l, c.x, c.z, q.x, q.z)) near_ = minf(near_, hypotf(q.x - c.x, q.z - c.z) + 1.5f);
            }
        if (near_ < 2.3f * S) continue;
        int d0 = rndi(&R, 4);
        for (int k = 0; k < 4; k++) if (!open_(l, x + DX[(d0 + k) & 3], z + DZ[(d0 + k) & 3])) { torch(l, x, z, (d0 + k) & 3); break; }
    }
    // jars along the corridors, never two close together
    static Spot spot[CELLS];
    int k = 0;
    for (int z = 1; z < n - 1; z++) for (int x = 1; x < n - 1; x++) if (straight(l, x, z) >= 0 && !l->c[at(l, x, z)].no && l->c[at(l, x, z)].zone < 3 && l->dist[at(l, x, z)] > 1) spot[k++] = (Spot){x, z};
    for (int i = k - 1; i > 0; i--) { int j = rndi(&R, i + 1); Spot t = spot[i]; spot[i] = spot[j]; spot[j] = t; }
    int have[3] = {0};
    for (int i = 0; i < k; i++) {
        int x = spot[i].x, z = spot[i].z, q = l->c[at(l, x, z)].zone, ok = have[q] < (q == 1 ? 3 : 5), ax = straight(l, x, z), sg = rndi(&R, 2) ? 1 : -1;
        for (int j = 0; j < l->njar && ok; j++) ok = hypotf(l->prop[l->jar[j].prop].p.x - centre(x, z).x, l->prop[l->jar[j].prop].p.z - centre(x, z).z) > 7;
        if (!ok) continue;
        jar(l, add(centre(x, z), mul(ax ? V(sg, 0, 0) : V(0, 0, sg), S * .5f - .36f)), 2);
        have[q]++;
    }
    // gold: trails of four that draw one on
    int trail[3] = {0}, tn[3] = {0, 4, 5};
    static uint8_t used[CELLS];
    memset(used, 0, sizeof used);
    for (int pass = 0; pass < 3; pass++) for (int i = 0; i < k; i++) {
        int x = spot[i].x, z = spot[i].z, ax = straight(l, x, z), q = l->c[at(l, x, z)].zone, x1 = x + !ax, z1 = z + ax;
        if (trail[q] >= tn[q] || l->ncoin + 4 > MAXCOIN || straight(l, x1, z1) != ax || l->c[at(l, x1, z1)].no || used[at(l, x, z)] || used[at(l, x1, z1)]) continue;
        int close = 0, far_ = pass == 0 ? 6 : pass == 1 ? 4 : 2;
        for (int b = -far_; b <= far_; b++) for (int a = -far_; a <= far_; a++) if (inside(l, x + a, z + b) && abs(a) + abs(b) <= far_) close |= used[at(l, x + a, z + b)];
        if (close) continue;
        used[at(l, x, z)] = used[at(l, x1, z1)] = 1;
        for (int j = 0; j < 4; j++) {
            v3 p = add(centre(x, z), mul(ax ? V(0, 0, 1) : V(1, 0, 0), (j - .5f) * 1.2f));
            l->coin[l->ncoin++] = (Coin){.p = V(p.x, .62f, p.z), .cell = at(l, cellof(p.x), cellof(p.z))};
        }
        trail[q]++;
    }
    // golden scarabs: two before the first guardian, three behind him
    int nb[3] = {0};
    for (int i = k - 1; i >= 0; i--) {
        int x = spot[i].x, z = spot[i].z, q = l->c[at(l, x, z)].zone, ok = nb[q] < 1 + q && l->dist[at(l, x, z)] > 5;
        for (int j = 0; j < l->nbug && ok; j++) ok = abs(l->bug[j].x - x) + abs(l->bug[j].z - z) > 7;
        if (ok && l->nbug < 16) { l->bug[l->nbug++] = (Spot){x, z}; nb[q]++; }
    }
    // odds and ends along the walls; lintels over the passages
    for (int z = 1; z < n - 1; z++) for (int x = 1; x < n - 1; x++) {
        int i = at(l, x, z), ax = straight(l, x, z);
        if (l->c[i].kind != HALL || l->c[i].no == 1) continue;
        v3 c = centre(x, z);
        if (ax >= 0 && ((x + z) & 3) == 1 && !l->c[i].shaft) prop(l, PK_BEAM, V(c.x, HC, c.z), ax ? 0 : 1.5708f, 1, 0, 0);
        if (ax < 0 || l->c[i].no || (x == l->sx && z == l->sz) || rndf(&R) > 0.09f) continue;
        int sg = rndf(&R) < 0.5f ? 1 : -1, kk = rndi(&R, 2) ? PK_RUBBLE : PK_BLOCK;      // by the wall, out of the way
        v3 sd = ax ? V(sg, 0, 0) : V(0, 0, sg), rn = ax ? V(0, 0, 1) : V(1, 0, 0), p = mad(mad(c, sd, S * 0.5f - 0.31f), rn, rndr(&R, -0.8f, 0.8f));
        if (!blocked_(l, p, .5f)) prop(l, kk, p, rndr(&R, 0, 6.28f), rndr(&R, 0.7f, 1.0f), kk == PK_RUBBLE ? 0 : .30f, 0.6f);
    }
    return level_gold(l, 1) >= l->gate[1].price + 8 && level_gold(l, 1) + level_gold(l, 2) + SECRET_GOLD >= l->gate[1].price + l->gate[0].price + 8 && trail[1] >= 3 && trail[2] >= 3;
}

void level_make(Level *l, int number, uint32_t seed) {
    for (uint32_t t = 0; t < 60; t++) if (make(l, number, seed + t * 100003u)) return;
}

void level_print(const Level *l) {
    for (int z = 0; z < l->n; z++) {
        for (int x = 0; x < l->n; x++) {
            const Cell *c = &l->c[at(l, x, z)];
            char ch = c->kind == SOLID ? '#' : c->dark == 3 ? '~' : c->dark == 4 ? '=' : c->kind == ROOM ? ',' : ' ';
            if (c->shaft) ch = '*';
            for (int i = 0; i < l->njar; i++) if (l->prop[l->jar[i].prop].cell == at(l, x, z)) ch = 'j';
            for (int i = 0; i < l->ncoin; i++) if (l->coin[i].cell == at(l, x, z)) ch = 'o';
            for (int i = 0; i < l->nbug; i++) if (l->bug[i].x == x && l->bug[i].z == z) ch = 'b';
            for (int i = 0; i < l->ngate; i++) if (l->gate[i].x == x && l->gate[i].z == z) ch = 'G';
            if (l->secret.x == x && l->secret.z == z) ch = 'S';
            if (cellof(l->cat.x) == x && cellof(l->cat.z) == z) ch = 'C';
            if (x == l->sx && z == l->sz) ch = '@';
            putchar(ch); putchar(ch);
        }
        putchar('\n');
    }
    for (int i = 0; i < l->nroom; i++) printf("%d(%dx%d) ", l->room[i].type, l->room[i].w, l->room[i].d);
    printf("\nn %d rooms %d torches %d props %d coins %d jars %d scarabs %d; gold by part %d %d\n", l->n, l->nroom, l->ntorch, l->nprop, l->ncoin, l->njar, l->nbug, level_gold(l, 1), level_gold(l, 2));
}
