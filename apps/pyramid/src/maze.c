// The architect: plans a pyramid. Rooms first, then corridors wound round
// them, a few loops, light so that no place is dark, and then the traps.
#include "maze.h"

static Rng R;
static int uf[CELLS];
static int find(int a) { while (uf[a] != a) a = uf[a] = uf[uf[a]]; return a; }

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
            if (nx > 0 && nz > 0 && nx < l->n - 1 && nz < l->n - 1 && l->c[at(l, nx, nz)].kind == SOLID) opt[k++] = d;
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
    int door[4], jar = 1;                              // corners: north-west, north-east, south-west, south-east
    for (int i = 0; i < 4; i++) {
        int cx = i & 1 ? r->x + r->w - 1 : r->x, cz = i & 2 ? r->z + r->d - 1 : r->z;
        door[i] = open_(l, cx + (i & 1 ? 1 : -1), cz) || open_(l, cx, cz + (i & 2 ? 1 : -1));
    }
    // fires in the corners, but never in a doorway; in small rooms two will do
    for (int i = 0, n = 0; i < 4; i++) {
        static const int pick[4] = {0, 3, 1, 2};
        int c = pick[i];
        if (door[c] || (!big && (n == 2 || c == 2)) || (r->type == R_OASIS && n == 2)) continue;
        brazier(l, c & 1 ? x1 - 0.68f : x0 + 0.68f, c & 2 ? z1 - 0.68f : z0 + 0.68f, big ? 2.1f : 1.3f);
        if (c == 1) jar = 0;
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
        prop(l, PK_PEDESTAL, m, 0, 1.5f, 0.62f, 2.2f);
        prop(l, PK_CAT, V(m.x, 1.08f, m.z), face, 1.25f, 0, 0);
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
    if (r->type != R_TREASURE && r->type != R_POOL && !big && jar && !door[1]) {
        int k = rndi(&R, 3);                            // (the south-west corner is for a diamond)
        prop(l, k == 0 ? PK_URN : k == 1 ? PK_VASE3 : PK_POT, V(x1 - 0.6f, 0, z0 + 0.6f), rndr(&R, 0, 6), rndr(&R, 1.7f, 2.3f), 0.3f, 0.8f);
    }
}

static int trap_near(const Level *l, int x, int z, int d) {
    for (int i = 0; i < l->ntrap; i++) if (abs(l->trap[i].x - x) + abs(l->trap[i].z - z) < d) return 1;
    return 0;
}

// a corridor that runs straight here: 0 along x, 1 along z, -1 neither
static int straight(const Level *l, int x, int z) {
    if (!open_(l, x, z) || l->c[at(l, x, z)].kind != HALL) return -1;
    int e = open_(l, x + 1, z), w = open_(l, x - 1, z), n = open_(l, x, z - 1), s = open_(l, x, z + 1);
    if (e && w && !n && !s) return 0;
    if (n && s && !e && !w) return 1;
    return -1;
}

static int has_prop(const Level *l, int x, int z) {
    for (int i = 0; i < l->nprop; i++) if (l->prop[i].cell == at(l, x, z) && l->prop[i].kind != PK_TORCH) return 1;
    return 0;
}

static void traps(Level *l) {
    // what may come at which depth: {kind, first pyramid, weight}
    static const int menu[][3] = {{T_ARROW_HI, 1, 10}, {T_PIT, 1, 8}, {T_DROP, 1, 6}, {T_ARROW_LO, 2, 7}, {T_SPIKES, 2, 9},
                                  {T_SWARM, 2, 6}, {T_BLADE, 3, 9}, {T_ARROW_FAR, 3, 7}, {T_FLAME, 4, 8}, {T_BOULDER, 3, 3}};
    static Spot spot[CELLS];
    int k = 0, halls = 0;
    for (int z = 1; z < l->n - 1; z++) for (int x = 1; x < l->n - 1; x++) {
        halls += l->c[at(l, x, z)].kind == HALL;
        if (straight(l, x, z) >= 0 && l->dist[at(l, x, z)] > 4 && !has_prop(l, x, z)) spot[k++] = (Spot){x, z};
    }
    for (int i = k - 1; i > 0; i--) { int j = rndi(&R, i + 1); Spot t = spot[i]; spot[i] = spot[j]; spot[j] = t; }
    int want = (int)(halls * (l->number == 1 ? 0.055f : minf(0.075f + 0.012f * l->number, 0.16f))), boulders = 0, turn = 0;
    int nm = sizeof menu / sizeof menu[0];
    for (int i = 0; i < k && l->ntrap < want && l->ntrap < MAXTRAP; i++) {
        int x = spot[i].x, z = spot[i].z, ax = straight(l, x, z);
        if (trap_near(l, x, z, l->number < 3 ? 4 : 3)) continue;
        int tot = 0, kind = -1;
        for (int j = 0; j < nm; j++) if (menu[j][1] <= l->number) tot += menu[j][2] * (menu[j][1] == l->number ? 2 : 1);
        int pick = rndi(&R, tot);
        for (int j = 0; j < nm && kind < 0; j++) if (menu[j][1] <= l->number) {
            pick -= menu[j][2] * (menu[j][1] == l->number ? 2 : 1);
            if (pick < 0) kind = menu[j][0];
        }
        // each kind this pyramid brings anew is there for certain
        if (turn < nm) { while (turn < nm && menu[turn][1] != l->number) turn++; if (turn < nm) kind = menu[turn++][0]; }
        Trap t = {.kind = kind, .x = x, .z = z, .axis = ax, .t = -1, .period = 1};
        v3 c = centre(x, z), run = ax ? V(0, 0, 1) : V(1, 0, 0), side = ax ? V(1, 0, 0) : V(0, 0, 1);
        if (kind == T_ARROW_FAR || kind == T_BOULDER) {
            // needs a long straight way: look along it for the far wall
            int dx = ax ? 0 : 1, dz = ax ? 1 : 0, sg = rndf(&R) < 0.5f ? 1 : -1, n = 0;
            for (int pass = 0; pass < 2; pass++, sg = -sg) {
                n = 0;
                while (open_(l, x + dx * sg * (n + 1), z + dz * sg * (n + 1)) && l->c[at(l, x + dx * sg * (n + 1), z + dz * sg * (n + 1))].kind == HALL) n++;
                int esc = kind == T_ARROW_FAR;               // from a boulder there must be a way out to the side
                for (int q = 1; kind == T_BOULDER && open_(l, x - dx * sg * q, z - dz * sg * q); q++)
                    if (q > 1 && (open_(l, x - dx * sg * q + dz, z - dz * sg * q + dx) || open_(l, x - dx * sg * q - dz, z - dz * sg * q - dx))) esc = 1;
                if (!esc) n = 0;
                if (n >= (kind == T_BOULDER ? 4 : 3)) break;
            }
            if (n < (kind == T_BOULDER ? 4 : 3) || (kind == T_BOULDER && boulders >= l->number / 3)) t.kind = kind = T_ARROW_HI;
            else {
                t.len = n;
                t.a = mad(c, run, sg * (n + 0.5f) * S - sg * 0.12f);        // the wall at the end
                t.b = mul(run, (float)-sg);                                 // the way it comes
                if (kind == T_BOULDER) boulders++;
            }
        }
        if (kind == T_ARROW_HI || kind == T_ARROW_LO || kind == T_FLAME) {
            int sg = rndf(&R) < 0.5f ? 1 : -1;
            t.a = mad(c, side, sg * (S * 0.5f - 0.05f));
            t.a.y = kind == T_ARROW_LO ? 0.42f : 1.42f;
            t.b = mul(side, (float)-sg);
            if (kind != T_FLAME) for (int q = -1; q <= 1; q++)
                prop(l, PK_LION, add(mad(t.a, run, q * 0.72f), V(0, -0.02f, 0)), atan2f(t.b.x, t.b.z), 1, 0, 0);
            else prop(l, PK_LION, t.a, atan2f(t.b.x, t.b.z), 1.5f, 0, 0);
            t.period = 3.4f; t.phase = rndr(&R, 0, 3);
        }
        if (kind == T_PIT) l->c[at(l, x, z)].dark = 1;
        if (kind == T_SPIKES) { t.period = rndr(&R, 2.3f, 3.0f); t.phase = rndr(&R, 0, 3); }
        if (kind == T_BLADE) { t.period = rndr(&R, 2.3f, 2.9f); t.phase = rndr(&R, 0, 6); }
        if (kind == T_SWARM) { t.period = rndr(&R, 4.6f, 6.0f); t.phase = rndr(&R, 0, 6); }
        if (kind == T_ARROW_HI || kind == T_ARROW_LO || kind == T_ARROW_FAR || kind == T_BOULDER)
            prop(l, PK_PLATE, V(c.x, 0, c.z), ax ? 1.5708f : 0, 1, 0, 0);
        l->trap[l->ntrap++] = t;
    }
    // spiders walk where nothing else is
    int ns = 1 + l->number;
    for (int i = 0; i < k && l->nspider < ns && l->nspider < 40; i++)
        if (!trap_near(l, spot[i].x, spot[i].z, 3) && l->dist[at(l, spot[i].x, spot[i].z)] > 6) {
            int ok = 1;
            for (int j = 0; j < l->nspider; j++) ok &= abs(l->spider[j].x - spot[i].x) + abs(l->spider[j].z - spot[i].z) > 4;
            if (ok) l->spider[l->nspider++] = spot[i];
        }
}

static int make(Level *l, int number, uint32_t seed) {
    memset(l, 0, sizeof *l);
    l->number = number;
    l->seed = seed;
    R.s = hash32(seed * 31u + (uint32_t)number * 7919u) | 1;
    l->n = mini(13 + number * 4, 45);                  // 17, 21, 25, ...
    int n = l->n, N = n * n;
    for (int i = 0; i < N; i++) uf[i] = i;

    // rooms: the king's in the middle, then the great halls, then small ones where there is space
    static const int halls_[4] = {R_OASIS, R_GUARDS, R_ABYSS, R_FOREST}, small[6] = {R_CAT, R_OBELISK, R_POOL, R_TREASURE, R_JACKAL, R_COLUMNS};
    int nb = number == 1 ? 1 : mini(1 + (number + 1) / 2, 6), nr = 1 + nb + mini(1 + number, 11), shift = rndi(&R, 6);
    for (int i = 0, tries = 0; i < nr && tries < 1600; tries++) {
        int hall = i > 0 && i <= nb, type = i == 0 ? R_KING : hall ? halls_[(number - 1 + i - 1) % 4] : small[(i - nb - 1 + shift) % 6];
        int w = i == 0 ? (n >= 25 ? 7 : 5) : hall ? (type == R_OASIS ? 5 : 7) : 3, d = hall ? (type == R_FOREST && number > 4 ? 7 : 5) : w, x, z;
        if (hall && type != R_OASIS && rndi(&R, 2)) { int t = w; w = d; d = t; }
        if (hall && tries > 700) { i++; tries = 0; continue; }                 // no space for this one
        if (i == 0) x = z = ((n - w) / 2) | 1; else { x = 1 + 2 * rndi(&R, (n - w) / 2); z = 1 + 2 * rndi(&R, (n - d) / 2); }
        int ok = x + w < n && z + d < n, gap = (tries % 700) < 250 ? 3 : 1;
        for (int j = 0; j < l->nroom && ok; j++) {
            Room *q = &l->room[j];
            if (x < q->x + q->w + gap && q->x < x + w + gap && z < q->z + q->d + gap && q->z < z + d + gap) ok = 0;
        }
        if (!ok) continue;
        Room *r = &l->room[l->nroom++];
        *r = (Room){x, z, w, d, type, type == R_KING ? (w > 5 ? 7.0f : 6.0f) : type == R_OASIS ? 7.0f : hall ? 7.0f : i % 3 == 0 ? 5.6f : 4.9f};
        for (int b = z; b < z + d; b++) for (int a = x; a < x + w; a++) {
            Cell *c = &l->c[at(l, a, b)];
            c->kind = ROOM; c->room = (uint8_t)l->nroom; c->h = r->h;
            uf[find(at(l, a, b))] = find(at(l, x, z));
        }
        if (type == R_ABYSS) furnish(l, r), l->nprop = l->ntorch = 0;          // (its floor decides where doors may be)
        i++;
        if (hall) tries = 0;
    }
    for (int z = 1; z < n; z += 2) for (int x = 1; x < n; x += 2)
        if (l->c[at(l, x, z)].kind == SOLID) dfs(l, x, z);
    // doors: join what is apart, then two or three for every room
    static Spot e[CELLS];
    int ne = 0;
    for (int z = 1; z < n - 1; z++) for (int x = 1; x < n - 1; x++) if (((x ^ z) & 1) && l->c[at(l, x, z)].kind == SOLID) e[ne++] = (Spot){x, z};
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
        if (pass == 1 && room && !join) go = doors[room] < (l->room[room - 1].w > 3 ? 4 : 2) + (l->number > 5) && !side;
        if (!go) continue;
        carve(l, x, z);
        uf[find(a)] = find(b);
        if (ra) doors[ra]++;
        if (rb) doors[rb]++;
    }
    // some dead ends open into loops, so that you can also come round from behind
    for (int z = 1; z < n; z += 2) for (int x = 1; x < n; x += 2) {
        if (l->c[at(l, x, z)].kind != HALL || nopen(l, x, z) != 1 || rndf(&R) > 0.5f) continue;
        int d0 = rndi(&R, 4);
        for (int i = 0; i < 4; i++) {
            int d = (d0 + i) & 3, mx = x + DX[d], mz = z + DZ[d], tx = x + 2 * DX[d], tz = z + 2 * DZ[d];
            if (inside(l, tx, tz) && !open_(l, mx, mz) && l->c[at(l, tx, tz)].kind == HALL) { carve(l, mx, mz); break; }
        }
    }
    // the four quarters are built each in its way, and here and there it is only a tunnel in the rock
    int perm[4] = {0, 1, 2, 3};
    for (int i = 3; i > 0; i--) { int j = rndi(&R, i + 1), t = perm[i]; perm[i] = perm[j]; perm[j] = t; }
    float tx[6], tz[6];
    for (int i = 0; i < 6; i++) { tx[i] = rndr(&R, 1, n - 1); tz[i] = rndr(&R, 1, n - 1); }
    for (int z = 0; z < n; z++) for (int x = 0; x < n; x++) {
        Cell *c = &l->c[at(l, x, z)];
        int q = c->room ? (l->room[c->room - 1].x + l->room[c->room - 1].w / 2 > n / 2) + 2 * (l->room[c->room - 1].z + l->room[c->room - 1].d / 2 > n / 2) : (x > n / 2) + 2 * (z > n / 2);
        c->style = (uint8_t)perm[q];
        if (c->kind == HALL && number > 1) for (int i = 0; i < 1 + number / 2 && i < 6; i++) if (hypotf(x - tx[i], z - tz[i]) < 3.3f) c->style = ST_ROCK;
        if (c->room) { int t = l->room[c->room - 1].type; c->stars = t == R_KING || c->style == ST_PAINTED || t == R_GUARDS; if (t == R_KING) c->style = ST_PAINTED; } else c->stars = c->style == ST_PAINTED;
    }
    // the start: the hall in the south that lies furthest from the middle
    float bestd = -1;
    for (int x = 1; x < n; x += 2) {
        int z = n - 2;
        if (l->c[at(l, x, z)].kind != HALL) continue;
        float s = fabsf(x - n * 0.5f) + rndr(&R, 0, 4) + (nopen(l, x, z) == 1 ? 6 : 0);
        if (s > bestd) { bestd = s; l->sx = x; l->sz = z; }
    }
    flood(l, l->sx, l->sz, l->dist);
    float far = -1;
    for (int d = 0; d < 4; d++) {                           // look down the longest way
        int k = 0;
        while (open_(l, l->sx + DX[d] * (k + 1), l->sz + DZ[d] * (k + 1))) k++;
        if (k > far) { far = k; l->sdir = d; }
    }
    for (int i = 0; i < l->nroom; i++) furnish(l, &l->room[i]);

    // diamonds: each as far as can be from the start and from the others; dead ends first
    int want = mini(2 + number, 12);
    for (int g = 0; g < want; g++) {
        float best = -1; int bx = 1, bz = 1;
        for (int z = 1; z < n; z += 2) for (int x = 1; x < n; x += 2) {
            const Cell *c = &l->c[at(l, x, z)];
            if (c->kind == SOLID || c->dark || l->dist[at(l, x, z)] < 5) continue;
            if (c->kind == ROOM) {                          // in a room: its corner by the wall
                Room *r = &l->room[c->room - 1];
                if (x != r->x || z != r->z + r->d - 1) continue;
            }
            float m = l->dist[at(l, x, z)] * 0.55f;
            for (int j = 0; j < g; j++) {
                float dx = l->gem[j].p.x / S - 0.5f - x, dz = l->gem[j].p.z / S - 0.5f - z;
                m = minf(m, sqrtf(dx * dx + dz * dz));
            }
            m *= nopen(l, x, z) == 1 ? 1.45f : c->kind == ROOM ? 1.2f : 0.8f;
            m *= rndr(&R, 0.9f, 1.1f);
            if (m > best) { best = m; bx = x; bz = z; }
        }
        Gem *q = &l->gem[l->ngem++];
        q->p = centre(bx, bz); q->cell = at(l, bx, bz); q->got = 0; q->kind = g % 5;
        if (l->c[q->cell].kind == ROOM) {
            const Room *rr = &l->room[l->c[q->cell].room - 1];
            float o = rr->w > 3 || rr->d > 3 ? -0.45f : 0.30f;       // the great halls have a fire in this corner
            q->p.x -= o; q->p.z += o;
        }
        prop(l, PK_PEDESTAL, q->p, 0, 1, 0.26f, 0.7f);
        q->p.y = 1.16f;
    }
    // light wells in the corridors, well apart
    static float dw[CELLS];
    for (int t = 0, put = 0; t < 900 && put < 1 + N / 90; t++) {
        int x = 1 + rndi(&R, n - 2), z = 1 + rndi(&R, n - 2), ok = 1;
        if (l->c[at(l, x, z)].kind != HALL) continue;
        for (int b = -4; b <= 4 && ok; b++) for (int a = -4; a <= 4; a++)
            if (inside(l, x + a, z + b) && l->c[at(l, x + a, z + b)].shaft && a * a + b * b < 20) ok = 0;
        if (ok) { l->c[at(l, x, z)].shaft = 1; put++; }
    }
    (void)dw;
    // torches: wherever no flame and no sun is near enough in sight
    static int ord[CELLS];
    for (int i = 0; i < N; i++) ord[i] = i;
    for (int i = N - 1; i > 0; i--) { int j = rndi(&R, i + 1), t = ord[i]; ord[i] = ord[j]; ord[j] = t; }
    for (int pass = 0; pass < 2; pass++) for (int i = 0; i < N; i++) {
        int x = ord[i] % n, z = ord[i] / n;
        if (l->c[ord[i]].kind != HALL) continue;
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
        if (near_ < 2.9f * S) continue;
        int d0 = rndi(&R, 4);
        for (int k = 0; k < 4; k++) if (!open_(l, x + DX[(d0 + k) & 3], z + DZ[(d0 + k) & 3])) { torch(l, x, z, (d0 + k) & 3); break; }
    }
    traps(l);
    // the eye of Horus, once or twice, off the straight way
    for (int t = 0; t < 600 && l->neye < 1 + (number > 3 || number == 1); t++) {
        int x = 1 + 2 * rndi(&R, n / 2), z = 1 + 2 * rndi(&R, n / 2), i = at(l, x, z);
        if (l->c[i].kind != HALL || l->dist[i] < 8 || has_prop(l, x, z) || trap_near(l, x, z, 1)) continue;
        l->eye[l->neye++] = (Eye){V(centre(x, z).x, 1.05f, centre(x, z).z), i, 0};
    }
    // odds and ends along the walls; lintels over the passages
    for (int z = 1; z < n - 1; z++) for (int x = 1; x < n - 1; x++) {
        int i = at(l, x, z);
        if (l->c[i].kind != HALL) continue;
        int ax = straight(l, x, z);
        v3 c = centre(x, z);
        if (ax >= 0 && ((x + z) & 3) == 1 && !l->c[i].shaft) prop(l, PK_BEAM, V(c.x, HC, c.z), ax ? 0 : 1.5708f, 1, 0, 0);
        if (trap_near(l, x, z, 1) || (x == l->sx && z == l->sz)) continue;
        int busy = has_prop(l, x, z) && ax < 0;
        if (ax >= 0 && !busy && rndf(&R) < 0.16f) {         // by the wall, out of the way
            int sg = rndf(&R) < 0.5f ? 1 : -1, k = rndi(&R, 9);
            v3 sd = ax ? V(sg, 0, 0) : V(0, 0, sg), rn = ax ? V(0, 0, 1) : V(1, 0, 0);
            static const int kinds[9] = {PK_URN, PK_VASE3, PK_POT, PK_RUBBLE, PK_RUBBLE, PK_VASE1, PK_SKULL, PK_BLOCK, PK_BLOCK};
            int kk = kinds[k];
            float sc = kk == PK_RUBBLE ? rndr(&R, 0.7f, 1.0f) : kk == PK_SKULL ? 1 : kk == PK_BLOCK ? rndr(&R, .8f, 1.15f) : rndr(&R, 1.3f, 1.9f);
            v3 p = mad(mad(c, sd, S * 0.5f - (kk == PK_RUBBLE ? 0.32f : 0.30f)), rn, rndr(&R, -0.8f, 0.8f));
            prop(l, kk, p, rndr(&R, 0, 6.28f), sc, kk == PK_RUBBLE || kk == PK_SKULL ? 0 : kk == PK_BLOCK ? .30f : 0.20f, 0.6f);
        }
        if (nopen(l, x, z) == 1 && l->nweb < 90) {          // spiders like dead ends
            for (int d = 0; d < 4; d++) if (open_(l, x + DX[d], z + DZ[d])) {
                v3 o = V(-DX[d], 0, -DZ[d]), t = V(-o.z, 0, o.x);
                for (int sg = -1; sg <= 1; sg += 2) if (rndf(&R) < 0.8f)
                    l->web[l->nweb++] = (Web){add(mad(mad(c, o, S * 0.5f), t, sg * S * 0.5f), V(0, HC, 0)),
                                              atan2f(-(o.x + t.x * sg), -(o.z + t.z * sg)), rndr(&R, 0.8f, 1.25f), 0};
            }
        } else if (ax >= 0 && rndf(&R) < 0.10f && l->nweb < 90) {
            int sg = rndf(&R) < 0.5f ? 1 : -1;
            v3 o = ax ? V(sg, 0, 0) : V(0, 0, sg), t = ax ? V(0, 0, 1) : V(1, 0, 0);
            (void)t;
            l->web[l->nweb++] = (Web){add(mad(c, o, S * 0.5f), V(0, HC, 0)), atan2f(-o.x, -o.z), rndr(&R, 0.6f, 0.9f), 1};
        }
    }
    for (int i = 0; i < l->ntrap; i++) if (l->trap[i].kind == T_DROP && l->nweb < 96) {
        v3 c = centre(l->trap[i].x, l->trap[i].z);
        l->web[l->nweb++] = (Web){V(c.x, HC - 0.02f, c.z), 0, 1.5f, 2};
    }
    // gold on the way: where it is gone you have been
    for (int z = 1; z < n - 1; z++) for (int x = 1; x < n - 1; x++) {
        int i = at(l, x, z);
        if (l->c[i].kind == SOLID || l->c[i].dark || l->dist[i] < 2 || l->ncoin >= 260 || trap_near(l, x, z, 1)) continue;
        if (l->c[i].kind == ROOM ? rndf(&R) > .22f : ((x + z) & 1) || rndf(&R) > .62f) continue;
        v3 p = centre(x, z);
        int free_ = 1;
        for (int k = 0; k < l->nprop; k++) if (l->prop[k].r > 0 && hypotf(l->prop[k].p.x - p.x, l->prop[k].p.z - p.z) < l->prop[k].r + .35f) free_ = 0;
        for (int k = 0; k < l->neye; k++) if (l->eye[k].cell == i) free_ = 0;
        if (free_) l->coin[l->ncoin++] = (Coin){V(p.x, .62f, p.z), i, 0};
    }
    for (int i = 0; i < N; i++) if (l->c[i].kind != SOLID && l->c[i].dark != 3 && l->dist[i] < 0) return 0;
    for (int g = 0; g < l->ngem; g++) if (l->dist[l->gem[g].cell] < 0) return 0;
    return 1;
}

void level_make(Level *l, int number, uint32_t seed) {
    for (uint32_t t = 0; t < 40; t++) if (make(l, number, seed + t * 100003u)) return;
}

void level_print(const Level *l) {
    for (int z = 0; z < l->n; z++) {
        for (int x = 0; x < l->n; x++) {
            const Cell *c = &l->c[at(l, x, z)];
            char ch = c->kind == SOLID ? '#' : c->dark == 3 ? '~' : c->dark == 4 ? '=' : c->kind == ROOM ? ',' : ' ';
            if (c->shaft) ch = '*';
            for (int i = 0; i < l->ntrap; i++) if (l->trap[i].x == x && l->trap[i].z == z) ch = "HLFPSBJODW"[l->trap[i].kind];
            for (int i = 0; i < l->nspider; i++) if (l->spider[i].x == x && l->spider[i].z == z) ch = 'x';
            for (int i = 0; i < l->ngem; i++) if (l->gem[i].cell == at(l, x, z)) ch = 'G';
            for (int i = 0; i < l->neye; i++) if (l->eye[i].cell == at(l, x, z)) ch = 'e';
            if (x == l->sx && z == l->sz) ch = '@';
            putchar(ch); putchar(ch);
        }
        putchar('\n');
    }
    for (int i = 0; i < l->nroom; i++) printf("%d(%dx%d) ", l->room[i].type, l->room[i].w, l->room[i].d);
    printf("coins %d\n", l->ncoin);
    printf("n %d rooms %d torches %d props %d gems %d traps %d spiders %d webs %d\n", l->n, l->nroom, l->ntorch, l->nprop, l->ngem, l->ntrap, l->nspider, l->nweb);
}
