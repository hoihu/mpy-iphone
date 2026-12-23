// From plan to stone: which faces there are, their place in the light map, the
// triangles, and what can be seen from where.
#include "world.h"
#include <pthread.h>
#include <stdatomic.h>

const char *mat_names[M_COUNT] = {"ashlar", "lime", "old", "sea", "red", "weather", "rock", "granite",
    "plaster", "text0", "text1", "gods0", "gods1", "gods2", "mural0", "mural1", "mural2", "mural3", "gran0", "gran1", "relief0", "relief1",
    "floor", "fcheck", "fred", "fold", "fmud", "ceil", "stars", "stone"};
float g_relief[8][256];

// the painted bands' colours, by style: gold, blue, red, green; none in the rock
static const uint8_t TINT[5][3] = {{255, 168, 40}, {48, 100, 255}, {255, 66, 36}, {56, 225, 130}, {255, 255, 255}};
static const uint8_t PLAIN[3] = {255, 255, 255};

static int shelf_x, shelf_y, shelf_h;
static void place(Face *f, int w, int h) {
    f->lw = (uint16_t)w; f->lh = (uint16_t)h;
    if (shelf_x + w > LMW) { shelf_x = 0; shelf_y += shelf_h; shelf_h = 0; }
    f->lx = (uint16_t)shelf_x; f->ly = (uint16_t)shelf_y;
    shelf_x += w;
    shelf_h = maxi(shelf_h, h);
}

static Face *face(World *w, int cell, int slot, v3 o, v3 u, v3 v, float fw, float fh, int mat, int dir) {
    Face *f = &w->f[w->nf];
    *f = (Face){.o = o, .u = u, .v = v, .n = cross(u, v), .w = fw, .h = fh, .cell = cell, .mat = mat, .dir = dir};
    w->fi[cell][slot] = w->nf++;
    return f;
}

void world_faces(World *w, Level *l) {
    memset(w, 0, sizeof *w);
    w->l = l;
    int N = l->n * l->n, opens = 0;
    for (int i = 0; i < N; i++) opens += l->c[i].kind != SOLID;
    w->f = calloc(opens * 10, sizeof(Face));
    w->fi = malloc(N * sizeof *w->fi);
    memset(w->fi, -1, N * sizeof *w->fi);
    w->probe = calloc(N, sizeof *w->probe);
    for (int z = 0; z < l->n; z++) for (int x = 0; x < l->n; x++) {
        int c = at(l, x, z);
        const Cell *q = &l->c[c];
        if (q->kind == SOLID) continue;
        uint32_t hs = hash32(l->seed * 131u + c * 7u);
        float x0 = x * S, z0 = z * S;
        int rt = q->room ? l->room[q->room - 1].type : -1;
        static const int FL[5] = {M_FLOOR, M_FLOOR, M_FRED, M_FOLD, M_FOLD};
        int fl = rt == R_OASIS ? M_FMUD : rt == R_KING || (q->style == ST_PAINTED && rt >= 0) ? M_FCHECK : FL[q->style];
        face(w, c, 0, V(x0, 0, z0 + S), V(1, 0, 0), V(0, 0, -1), S, S, fl, -1);
        face(w, c, 1, V(x0, q->h, z0), V(1, 0, 0), V(0, 0, 1), S, S, q->stars ? M_STARS : q->style == ST_ROCK ? M_ROCK : M_CEIL, -2);
        for (int d = 0; d < 4; d++) {
            int o = open_(l, x + DX[d], z + DZ[d]);
            float oh = o ? l->c[at(l, x + DX[d], z + DZ[d])].h : 0;
            v3 n = V(-DX[d], 0, -DZ[d]), u = V(-DZ[d], 0, DX[d]);          // seen from inside, u runs to the right
            v3 m = mad(centre(x, z), n, -S * 0.5f), lo = mad(m, u, -S * 0.5f);
            int up = M_ASHLAR;
            {
                uint32_t k = hash32(hs + d * 977u) % 100, k2 = hash32(hs + d * 577u + 3);
                int dead = !o && open_(l, x - DX[d], z - DZ[d]) && !open_(l, x + DZ[d], z + DX[d]) && !open_(l, x - DZ[d], z - DX[d]);
                int art = k < (q->kind == ROOM ? 74u : dead ? 85u : 34u), mat = M_ASHLAR;
                // long stretches of the same plain wall, so that it reads as built
                int way = (int)(hash32(l->seed + (uint32_t)(d & 1 ? x : z) * 131u + (uint32_t)((d & 1 ? z : x) / 5) * 17u) % 100);
                switch (q->style) {
                case ST_ASHLAR: { static const int a_[5] = {M_GODS0, M_TEXT1, M_GODS1, M_TEXT0, M_GODS2}; mat = art ? a_[k2 % 5] : way < 70 ? M_ASHLAR : M_LIME; up = way < 70 ? M_ASHLAR : M_LIME; break; }
                case ST_PAINTED: mat = art || k < 72 ? M_MURAL0 + (int)(k2 % 4) : M_PLASTER; up = M_LIME; break;
                case ST_GRANITE: mat = art ? M_GRAN0 + (int)(k2 % 2) : way < 62 ? M_RED : M_GRANITE; up = way < 62 ? M_RED : M_GRANITE; break;
                case ST_OLD: mat = art && k < 55 ? M_REL0 + (int)(k2 % 2) : way < 60 ? M_OLD : way < 85 ? M_WEATHER : M_SEA; up = way < 60 ? M_OLD : way < 85 ? M_WEATHER : M_SEA; break;
                default: mat = up = M_ROCK;
                }
                for (int i = 0; i < l->ntrap; i++) {                       // stone mouths sit in plain walls
                    const Trap *t = &l->trap[i];
                    if ((t->kind <= T_ARROW_LO || t->kind == T_FLAME) && t->x == x && t->z == z) mat = up = up == M_ROCK ? M_WEATHER : up;
                }
                if (!o) face(w, c, 2 + d, lo, u, V(0, 1, 0), S, HP, mat, d);
            }
            float from = o ? oh : HP;
            if (q->h > from + 0.01f) {
                Face *f = face(w, c, 6 + d, V(lo.x, from, lo.z), u, V(0, 1, 0), S, q->h - from, up, d);
                f->up = 1;
            }
        }
    }
    // a place in the light map for each; finer where the sun falls in
    shelf_x = shelf_y = 0; shelf_h = 8;
    shelf_x = 16;                                                          // the first few texels are constants
    int pts = 0;
    for (int pass = 0; pass < 2; pass++) for (int i = 0; i < w->nf; i++) {
        Face *f = &w->f[i];
        int x = f->cell % l->n, z = f->cell / l->n, sunny = 0;
        for (int b = -1; b <= 1; b++) for (int a = -1; a <= 1; a++) if (inside(l, x + a, z + b) && l->c[at(l, x + a, z + b)].shaft && f->dir != -2) sunny = 1;
        if (sunny == pass) continue;
        float res = sunny ? 20 : 9.6f;
        place(f, maxi(4, (int)(f->w * res) + 1), maxi(4, (int)(f->h * res) + 1));
        f->cw = 7; f->ch = (uint8_t)maxi(3, (int)(f->h / 0.4f) + 1);
    }
    for (int i = 0; i < w->nf; i++) { w->f[i].c0 = pts; pts += w->f[i].cw * w->f[i].ch; }
    w->lmh = (shelf_y + shelf_h + 63) & ~63;
    w->lm = calloc((size_t)LMW * w->lmh * 2, 4);
    // constants: [0..3] dark, [4..7] bright sky, [8..11] sunlit stone, [12..15] shade under the sky
    static const uint8_t k[4][4] = {{8, 0, 0, 0}, {0, 255, 0, 255}, {0, 190, 0, 200}, {0, 90, 0, 150}};
    for (int y = 0; y < 8; y++) for (int x = 0; x < 16; x++) {
        memcpy(w->lm + (y * LMW + x) * 4, k[x / 4], 4);
        memset(w->lm + ((size_t)(y + w->lmh) * LMW + x) * 4, 128, 4);
    }
}

// ---------------------------------------------------------------- triangles

static World *G;
static struct { uint32_t *i; int n, cap; } *bin;           // [cell * M_COUNT + mat]

static uint32_t vert(v3 p, v3 n, v3 t, float u, float v, float lu, float lv, const uint8_t *rgb, float a) {
    if (G->nv == G->capv) { G->capv = G->capv ? G->capv * 2 : 65536; G->vtx = realloc(G->vtx, G->capv * sizeof(Vtx)); }
    Vtx *o = &G->vtx[G->nv];
    o->p[0] = p.x; o->p[1] = p.y; o->p[2] = p.z;
    o->n[0] = (int8_t)(n.x * 127); o->n[1] = (int8_t)(n.y * 127); o->n[2] = (int8_t)(n.z * 127); o->n[3] = 0;
    o->t[0] = (int8_t)(t.x * 127); o->t[1] = (int8_t)(t.y * 127); o->t[2] = (int8_t)(t.z * 127); o->t[3] = 127;
    o->uv[0] = u; o->uv[1] = v; o->lm[0] = lu; o->lm[1] = lv;
    o->c[0] = rgb[0]; o->c[1] = rgb[1]; o->c[2] = rgb[2]; o->c[3] = (uint8_t)(clampf(a, 0, 1) * 255 + .5f);
    return (uint32_t)G->nv++;
}

static void tri(int cell, int mat, uint32_t a, uint32_t b, uint32_t c) {
    int k = cell * M_COUNT + mat;
    if (bin[k].n + 3 > bin[k].cap) { bin[k].cap = bin[k].cap ? bin[k].cap * 2 : 192; bin[k].i = realloc(bin[k].i, bin[k].cap * 4); }
    uint32_t *o = bin[k].i + bin[k].n;
    o[0] = a; o[1] = b; o[2] = c; bin[k].n += 3;
}
static void quad(int cell, int mat, uint32_t a, uint32_t b, uint32_t c, uint32_t d) { tri(cell, mat, a, b, c); tri(cell, mat, a, c, d); }

static void lmat(const Face *f, float u, float v, float *lu, float *lv) {    // u, v: 0..1 on the face
    *lu = (f->lx + 0.5f + clampf(u, 0, 1) * (f->lw - 1)) / LMW;
    *lv = (f->ly + 0.5f + clampf(v, 0, 1) * (f->lh - 1)) / (2 * G->lmh);
}
static void lmpoint(const Face *f, v3 p, float *lu, float *lv) {
    v3 d = sub(p, f->o);
    lmat(f, dot(d, f->u) / f->w, dot(d, f->v) / f->h, lu, lv);
}

// a free quad of plain stone, lit like the face beside it (f), or by a constant (k)
static void slab(int cell, int mat, v3 o, v3 u, v3 v, float w, float h, const Face *f, int k, float a0, float a1) {
    v3 n = cross(u, v);
    uint32_t q[4];
    for (int i = 0; i < 4; i++) {
        float s = (i == 1 || i == 2) ? w : 0, t = i >= 2 ? h : 0, lu, lv;
        v3 p = mad(mad(o, u, s), v, t);
        if (f) lmpoint(f, p, &lu, &lv); else { lu = (k * 4 + 2.0f) / LMW; lv = 4.0f / (2 * G->lmh); }
        float tu = (dot(p, u)) / S, tv = -dot(p, v) / S;
        q[i] = vert(p, n, u, tu, tv, lu, lv, PLAIN, i >= 2 ? a1 : a0);
    }
    quad(cell, mat, q[0], q[1], q[2], q[3]);
}

static void box(int cell, v3 lo, v3 hi, const Face *f, float a, int skip) {   // skip: bits of -x +x -y +y -z +z
    v3 d = sub(hi, lo), X = V(1, 0, 0), Y = V(0, 1, 0), Z = V(0, 0, 1), NX = V(-1, 0, 0), NZ = V(0, 0, -1);
    if (!(skip & 1)) slab(cell, M_STONE, lo, Z, Y, d.z, d.y, f, 0, a, a);
    if (!(skip & 2)) slab(cell, M_STONE, V(hi.x, lo.y, hi.z), NZ, Y, d.z, d.y, f, 0, a, a);
    if (!(skip & 4)) slab(cell, M_STONE, lo, X, Z, d.x, d.z, f, 0, a * .8f, a * .8f);
    if (!(skip & 8)) slab(cell, M_STONE, V(lo.x, hi.y, hi.z), X, NZ, d.x, d.z, f, 0, a, a);
    if (!(skip & 16)) slab(cell, M_STONE, V(hi.x, lo.y, lo.z), NX, Y, d.x, d.y, f, 0, a, a);
    if (!(skip & 32)) slab(cell, M_STONE, V(lo.x, lo.y, hi.z), X, Y, d.x, d.y, f, 0, a, a);
}

static float vnoise(float x, float z) {
    int a = (int)floorf(x), b = (int)floorf(z);
    float u = x - a, v = z - b;
    u = u * u * (3 - 2 * u); v = v * v * (3 - 2 * v);
#define HN(i, j) ((hash32((uint32_t)(i) * 73856093u ^ (uint32_t)(j) * 19349663u) >> 8) / 16777216.0f)
    return lerpf(lerpf(HN(a, b), HN(a + 1, b), u), lerpf(HN(a, b + 1), HN(a + 1, b + 1), u), v);
}

#define HNOISE(x, y, z) vnoise((x) * .9f + (z) * 1.1f, (y) * .7f + (z) * .3f)

// the same wall goes on beside this one?
static int goes_on(const Face *f, int side) {
    const Level *l = G->l;
    int x = f->cell % l->n + side * (int)lrintf(f->u.x), z = f->cell / l->n + side * (int)lrintf(f->u.z);
    if (!open_(l, x, z)) return 0;
    int k = G->fi[at(l, x, z)][(f->up ? 6 : 2) + f->dir];
    return k >= 0 && G->f[k].mat == f->mat;
}

static float relief(int mat, float u, float y) {               // u, y in tiles; goes round
    const float *r = g_relief[mat];
    float a = (u - floorf(u)) * 16, b = (y - floorf(y)) * 16;
    int i = (int)a & 15, j = (int)b & 15;
    a -= (int)a; b -= (int)b;
    return lerpf(lerpf(r[j * 16 + i], r[j * 16 + ((i + 1) & 15)], a), lerpf(r[((j + 1) & 15) * 16 + i], r[((j + 1) & 15) * 16 + ((i + 1) & 15)], a), b);
}

static void wall(const Face *f) {
    const Level *l = G->l;
    const uint8_t *tint = TINT[l->c[f->cell].style];
    int panel = f->mat >= M_PLASTER, slot = f->up ? 6 : 2;
    static const int rough[8] = {0, 0, 1, 1, 1, 0, 2, 0};
    int r = panel ? 0 : rough[f->mat], nx = r == 2 ? 8 : r ? 6 : 2, ny = r ? maxi(2, (int)(f->h / (r == 2 ? .30f : .42f) + .5f)) : maxi(1, (int)(f->h / 1.5f + .5f));
    int left = goes_on(f, -1), right = goes_on(f, 1), above = 0, below = 0;
    if (!f->up) { int k = G->fi[f->cell][6 + f->dir]; above = k >= 0 && G->f[k].mat == f->mat; }
    else { int k = G->fi[f->cell][2 + f->dir]; below = k >= 0 && G->f[k].mat == f->mat; }
    (void)slot;
    if (r) {                                                   // behind the hollows
        uint32_t b[4];
        for (int i = 0; i < 4; i++) {
            float s = (i == 1 || i == 2) ? 1 : 0, t = i >= 2 ? 1 : 0, lu, lv;
            lmat(f, s, t, &lu, &lv);
            b[i] = vert(mad(mad(mad(f->o, f->u, s * f->w), f->v, t * f->h), f->n, r == 2 ? -.24f : -.06f), f->n, f->u, s, -t * f->h / S, lu, lv, tint, .4f);
        }
        quad(f->cell, f->mat, b[0], b[1], b[2], b[3]);
    }
    static uint32_t v[40][16];
    for (int j = 0; j <= ny; j++) for (int i = 0; i <= nx; i++) {
        float s = (float)i / nx, t = (float)j / ny, y = f->o.y + t * f->h, d = 0, lu, lv;
        v3 n = f->n;
        if (r) {
            float e = 1;                                       // it lies flat where another wall begins
            if (!left) e = minf(e, s * nx / 1.0f);
            if (!right) e = minf(e, (1 - s) * nx / 1.0f);
            if (!below && f->up) e = minf(e, (float)j);
            if (!above) e = minf(e, (float)(ny - j));
            e = clampf(e, 0, 1);
            d = relief(f->mat, s, y / S) * e;
            float g = .06f;
            n = norm(sub(f->n, add(mul(f->u, (relief(f->mat, s + g / S, y / S) - relief(f->mat, s - g / S, y / S)) / (2 * g) * e), mul(f->v, (relief(f->mat, s, (y + g) / S) - relief(f->mat, s, (y - g) / S)) / (2 * g) * e))));
        }
        lmat(f, s, t, &lu, &lv);
        // soot under the ceiling, dust at the foot: never quite the same
        float dirt = 1 - .22f * smooth(f->up ? .3f : 2, 1.4f, l->c[f->cell].h - y) * HNOISE(f->o.x + s * f->w * f->u.x, y, f->o.z + s * f->w * f->u.z);
        v[j][i] = vert(mad(mad(mad(f->o, f->u, s * f->w), f->v, t * f->h), f->n, d), n, f->u, s, panel ? 1 - t * f->h / HP : -y / S, lu, lv, tint, dirt);
    }
    for (int j = 0; j < ny; j++) for (int i = 0; i < nx; i++) quad(f->cell, f->mat, v[j][i], v[j][i + 1], v[j + 1][i + 1], v[j + 1][i]);
}

// how far from the nearest wall, for the sand that gathers there
static float walldist(const Level *l, float x, float z) {
    int cx = cellof(x), cz = cellof(z);
    float d = 9;
    for (int b = -1; b <= 1; b++) for (int a = -1; a <= 1; a++) if (!open_(l, cx + a, cz + b)) {
        float ex = maxf(maxf((cx + a) * S - x, x - (cx + a + 1) * S), 0), ez = maxf(maxf((cz + b) * S - z, z - (cz + b + 1) * S), 0);
        d = minf(d, hypotf(ex, ez));
    }
    return d;
}

// walls down to the water wherever solid ground begins, and the bridge
static void abyss(const Face *f) {
    const Level *l = G->l;
    int cx = f->cell % l->n, cz = f->cell / l->n;
    float X0 = cx * S, Z0 = cz * S, X1 = X0 + S, Z1 = Z0 + S;
#define GONE(x, z) (open_(l, x, z) && l->c[at(l, x, z)].dark >= 3)
    for (int k = 0; k < 2; k++) {                            // two storeys, darker below
        float y = k ? -CHD : -CHD * .45f, h = k ? CHD * .55f : CHD * .45f, a0 = k ? .10f : .34f, a1 = k ? .34f : .95f;
        if (!GONE(cx, cz - 1)) slab(f->cell, M_OLD, V(X0, y, Z0), V(1, 0, 0), V(0, 1, 0), S, h, f, 0, a0, a1);
        if (!GONE(cx, cz + 1)) slab(f->cell, M_OLD, V(X1, y, Z1), V(-1, 0, 0), V(0, 1, 0), S, h, f, 0, a0, a1);
        if (!GONE(cx - 1, cz)) slab(f->cell, M_OLD, V(X0, y, Z1), V(0, 0, -1), V(0, 1, 0), S, h, f, 0, a0, a1);
        if (!GONE(cx + 1, cz)) slab(f->cell, M_OLD, V(X1, y, Z0), V(0, 0, 1), V(0, 1, 0), S, h, f, 0, a0, a1);
    }
    if (l->c[f->cell].dark == 4) {
        const Room *r = &l->room[l->c[f->cell].room - 1];
        float mx = X0 + S / 2, mz = Z0 + S / 2, b = BRIDGE;
        if (r->w >= r->d) {
            box(f->cell, V(X0, -.42f, mz - b), V(X1, 0, mz + b), f, 1, 1 | 2);
            for (int s = -1; s <= 1; s += 2) box(f->cell, V(mx - .22f, 0, mz + s * (b - .10f) - .11f), V(mx + .22f, .20f, mz + s * (b - .10f) + .11f), f, 1, 4);
        } else {
            box(f->cell, V(mx - b, -.42f, Z0), V(mx + b, 0, Z1), f, 1, 16 | 32);
            for (int s = -1; s <= 1; s += 2) box(f->cell, V(mx + s * (b - .10f) - .11f, 0, mz - .22f), V(mx + s * (b - .10f) + .11f, .20f, mz + .22f), f, 1, 4);
        }
    }
}

static void floor_(const Face *f) {
    const Level *l = G->l;
    const Cell *q = &l->c[f->cell];
    enum { K = 8 };
    static uint32_t v[K + 1][K + 1];
    static const float TILE[5] = {3.6f, 2.4f, 2.4f, 2.9f, 2.4f};
    float ts = 1 / TILE[f->mat - M_FLOOR];
    int trap = 0;
    for (int i = 0; i < l->ntrap; i++) if (at(l, l->trap[i].x, l->trap[i].z) == f->cell && l->trap[i].kind != T_DROP) trap = 1;
    float gx[K + 1], gz[K + 1];
    if (q->dark >= 3) { abyss(f); return; }
    int cx = f->cell % l->n, cz = f->cell / l->n, axis = 0;
    for (int i = 0; i <= K; i++) gx[i] = gz[i] = (float)i / K * S;
    if (q->dark == 1) {                                      // a pit: the grid keeps to its edges
        axis = open_(l, cx, cz + 1) ? 1 : 0;
        float *g = axis ? gz : gx;
        for (int i = 0; i <= K; i++) g[i] = i <= K / 2 ? PIT0 * i / (K / 2.f) : S - PIT0 * (K - i) / (K / 2.f - 1);
    }
    float P0 = 0.2f, P1 = S - 0.2f;
    if (q->dark == 2) for (int i = 0; i <= K; i++) gx[i] = gz[i] = i == 0 ? 0 : i == K ? S : P0 + (P1 - P0) * (i - 1) / (K - 2);
    for (int j = 0; j <= K; j++) for (int i = 0; i <= K; i++) {
        v3 p = V(cx * S + gx[i], 0, cz * S + gz[j]);
        // (the wall behind a border point belongs to either side of it: look from inside)
        float d = walldist(l, clampf(p.x, cx * S + .001f, (cx + 1) * S - .001f), clampf(p.z, cz * S + .001f, (cz + 1) * S - .001f));
        float n1 = vnoise(p.x * 1.1f + 40, p.z * 1.1f), n2 = vnoise(p.x * 3.1f, p.z * 3.1f + 9), n3 = vnoise(p.x * .35f + 5, p.z * .35f);
        float drift = expf(-d / (0.10f + 0.22f * n1)) * (0.02f + 0.10f * n1 * n1) + 0.006f * n2;
        float sand = clampf(expf(-d / (0.16f + 0.5f * n1)) * 1.1f + smooth(.45f, .95f, n3) * .75f + (n2 - .5f) * .35f, 0, 1);
        if (f->mat == M_FCHECK) { sand *= .45f; drift *= .4f; }          // the king's floors are kept
        if (l->c[f->cell].style == ST_ROCK) sand = clampf(sand + .35f, 0, 1);
        if (trap) {                                          // swept clean in the middle, as at its edges elsewhere
            float m = smooth(.75f, 1.2f, maxf(fabsf(p.x - (cx + .5f) * S), fabsf(p.z - (cz + .5f) * S)));
            drift *= lerpf(.25f, 1, m); sand *= lerpf(.4f, 1, m);
        }
        if (q->dark == 2) drift = 0;
        if (q->dark == 1) { int m = axis ? j : i; if (m == K / 2 || m == K / 2 + 1) drift = 0; }     // the pit's rim lies level
        p.y = drift;
        float lu, lv;
        lmpoint(f, p, &lu, &lv);
        float e = 0.05f;                                     // the slope, for its shading
        float dx = walldist(l, clampf(p.x + e, cx * S + .001f, (cx + 1) * S - .001f), clampf(p.z, cz * S + .001f, (cz + 1) * S - .001f)) - d;
        float dz = walldist(l, clampf(p.x, cx * S + .001f, (cx + 1) * S - .001f), clampf(p.z + e, cz * S + .001f, (cz + 1) * S - .001f)) - d;
        v3 nn = norm(V(dx / e * drift * 5, 1, dz / e * drift * 5));
        v[j][i] = vert(p, nn, V(1, 0, 0), p.x * ts, p.z * ts, lu, lv, PLAIN, sand);
    }
    for (int j = 0; j < K; j++) for (int i = 0; i < K; i++) {
        if (q->dark == 1) { int m = axis ? j : i; if (m == K / 2) continue; }
        if (q->dark == 2 && i > 0 && j > 0 && i < K - 1 && j < K - 1) continue;
        quad(f->cell, f->mat, v[j + 1][i], v[j + 1][i + 1], v[j][i + 1], v[j][i]);
    }
    float X0 = cx * S, Z0 = cz * S;
    if (q->dark == 1) {                                      // four walls down into the dark
        v3 lo = V(X0 + (axis ? 0 : PIT0), -PITD, Z0 + (axis ? PIT0 : 0)), hi = V(X0 + S - (axis ? 0 : PIT0), 0.004f, Z0 + S - (axis ? PIT0 : 0));
        float w = hi.x - lo.x, d = hi.z - lo.z, h = hi.y - lo.y, a = .9f, b = .12f;
        slab(f->cell, M_STONE, V(hi.x, lo.y, hi.z), V(-1, 0, 0), V(0, 1, 0), w, h, f, 0, b, a);
        slab(f->cell, M_STONE, V(lo.x, lo.y, lo.z), V(1, 0, 0), V(0, 1, 0), w, h, f, 0, b, a);
        slab(f->cell, M_STONE, V(lo.x, lo.y, hi.z), V(0, 0, -1), V(0, 1, 0), d, h, f, 0, b, a);
        slab(f->cell, M_STONE, V(hi.x, lo.y, lo.z), V(0, 0, 1), V(0, 1, 0), d, h, f, 0, b, a);
        slab(f->cell, M_STONE, V(lo.x, lo.y, hi.z), V(1, 0, 0), V(0, 0, -1), w, d, f, 0, b, b);
    }
    if (q->dark == 2) {                                      // the pool: a rim, and walls under water
        float r = 0.24f, t = 0.13f;
        v3 a = V(X0 + P0, 0, Z0 + P0), b = V(X0 + P1, 0, Z0 + P1);
        box(f->cell, V(a.x - r, 0, a.z - r), V(b.x + r, t, a.z), f, 1, 4);
        box(f->cell, V(a.x - r, 0, b.z), V(b.x + r, t, b.z + r), f, 1, 4);
        box(f->cell, V(a.x - r, 0, a.z), V(a.x, t, b.z), f, 1, 4 | 16 | 32);
        box(f->cell, V(b.x, 0, a.z), V(b.x + r, t, b.z), f, 1, 4 | 16 | 32);
        box(f->cell, V(b.x, -.6f, b.z), V(a.x, 0.001f, a.z), f, .7f, 8 | 4);     // inside out
    }
}

static void ceiling(const Face *f) {
    const Cell *q = &G->l->c[f->cell];
    float x0 = f->o.x, z0 = f->o.z, y = f->o.y;
    v3 n = V(0, -1, 0);
#define CV(a, b) ({ float lu, lv; v3 p = V(x0 + (a), y, z0 + (b)); lmpoint(f, p, &lu, &lv); vert(p, n, V(1, 0, 0), p.x / S, -p.z / S, lu, lv, PLAIN, 1); })
    if (!q->shaft) {
        quad(f->cell, f->mat, CV(0, 0), CV(S, 0), CV(S, S), CV(0, S));
        return;
    }
    float SHAFT = wellw(q), a = (S - SHAFT) / 2, b = a + SHAFT;
    quad(f->cell, f->mat, CV(0, 0), CV(S, 0), CV(b, a), CV(a, a));
    quad(f->cell, f->mat, CV(S, 0), CV(S, S), CV(b, b), CV(b, a));
    quad(f->cell, f->mat, CV(S, S), CV(0, S), CV(a, b), CV(b, b));
    quad(f->cell, f->mat, CV(0, S), CV(0, 0), CV(a, a), CV(a, b));
    // the well: stone in full daylight, and at its top the sky
    v3 lo = V(x0 + a, y, z0 + a), hi = V(x0 + b, y + 1.5f, z0 + b);
    slab(f->cell, M_STONE, V(hi.x, lo.y, hi.z), V(-1, 0, 0), V(0, 1, 0), SHAFT, 1.5f, NULL, 2, .55f, 1);
    slab(f->cell, M_STONE, V(lo.x, lo.y, lo.z), V(1, 0, 0), V(0, 1, 0), SHAFT, 1.5f, NULL, 3, .8f, 1);
    slab(f->cell, M_STONE, V(lo.x, lo.y, hi.z), V(0, 0, -1), V(0, 1, 0), SHAFT, 1.5f, NULL, 2, .45f, 1);
    slab(f->cell, M_STONE, V(hi.x, lo.y, lo.z), V(0, 0, 1), V(0, 1, 0), SHAFT, 1.5f, NULL, 3, .8f, 1);
    slab(f->cell, M_STONE, V(lo.x, hi.y, lo.z), V(1, 0, 0), V(0, 0, 1), SHAFT, SHAFT, NULL, 1, 1, 1);
}

void world_mesh(World *w) {
    G = w;
    const Level *l = w->l;
    int N = l->n * l->n;
    bin = calloc(N * M_COUNT, sizeof *bin);
    for (int i = 0; i < w->nf; i++) {
        const Face *f = &w->f[i];
        if (f->dir == -1) floor_(f); else if (f->dir == -2) ceiling(f); else wall(f);
    }
    for (int i = 0; i < l->nprop; i++) {
        const Prop *p = &l->prop[i];
        if (p->kind == PK_BEAM) {                            // a lintel across the passage
            int al = fabsf(p->yaw) < 0.1f;                   // 0: it spans x
            float a = S / 2 + .02f, b = 0.19f;
            box(p->cell, V(p->p.x - (al ? a : b), HC - 0.24f, p->p.z - (al ? b : a)), V(p->p.x + (al ? a : b), HC, p->p.z + (al ? b : a)),
                &w->f[w->fi[p->cell][1]], 1, 8 | (al ? 3 : 48));
        } else if (p->kind == PK_STEP) {
            float a = 1.45f;                                 // spans several cells: a stone per cell
            for (int z = cellof(p->p.z - a); z <= cellof(p->p.z + a); z++) for (int x = cellof(p->p.x - a); x <= cellof(p->p.x + a); x++) {
                v3 lo = V(maxf(p->p.x - a, x * S), 0, maxf(p->p.z - a, z * S)), hi = V(minf(p->p.x + a, (x + 1) * S), .24f, minf(p->p.z + a, (z + 1) * S));
                int c = at(l, x, z);
                box(c, lo, hi, &w->f[w->fi[c][0]], 1, 4);
            }
        }
    }
    w->range = calloc(N, sizeof *w->range);
    for (int i = 0; i < N * M_COUNT; i++) w->capi += bin[i].n;
    w->idx = malloc(w->capi * 4 + 4);
    for (int m = 0; m < M_COUNT; m++) for (int c = 0; c < N; c++) {
        int k = c * M_COUNT + m;
        w->range[c][m].first = w->ni; w->range[c][m].count = bin[k].n;
        if (bin[k].n) memcpy(w->idx + w->ni, bin[k].i, bin[k].n * 4);
        w->ni += bin[k].n;
        free(bin[k].i);
    }
    free(bin);
}

// ---------------------------------------------------------------- what is seen

static atomic_int vjob;
static World *VW;
static void *vis_work(void *arg) {
    (void)arg;
    const Level *l = VW->l;
    int N = l->n * l->n;
    for (;;) {
        int c = atomic_fetch_add(&vjob, 1);
        if (c >= N) return NULL;
        if (l->c[c].kind == SOLID) continue;
        uint8_t *o = VW->vis + (size_t)c * VW->visstride;
        static const float off[5][2] = {{0, 0}, {-.95f, -.95f}, {.95f, -.95f}, {-.95f, .95f}, {.95f, .95f}};
        for (int k = 0; k < 5; k++) for (int i = 0; i < 400; i++) {
            float a = (i + k * .2f) * (6.2831853f / 400), dx = cosf(a), dz = sinf(a);
            float x0 = (c % l->n + .5f) * S + off[k][0], z0 = (c / l->n + .5f) * S + off[k][1];
            int x = c % l->n, z = c / l->n, sx = dx > 0 ? 1 : -1, sz = dz > 0 ? 1 : -1;
            float ax = fabsf(dx) > 1e-5f ? S / fabsf(dx) : 1e9f, az = fabsf(dz) > 1e-5f ? S / fabsf(dz) : 1e9f;
            float tx = ax < 1e8f ? ((x + (dx > 0)) * S - x0) / dx : 1e9f, tz = az < 1e8f ? ((z + (dz > 0)) * S - z0) / dz : 1e9f;
            while (open_(l, x, z)) {
                int q = at(l, x, z);
                o[q >> 3] |= 1 << (q & 7);
                if (tx < tz) { tx += ax; x += sx; } else { tz += az; z += sz; }
            }
        }
        for (int d = 0; d < 4; d++) if (open_(l, c % l->n + DX[d], c / l->n + DZ[d])) { int q = c + DX[d] + DZ[d] * l->n; o[q >> 3] |= 1 << (q & 7); }
    }
}

void world_visible(World *w, int threads) {
    int N = w->l->n * w->l->n;
    w->visstride = (N + 7) / 8;
    w->vis = calloc(N, w->visstride);
    VW = w;
    atomic_store(&vjob, 0);
    pthread_t t[32];
    for (int i = 1; i < threads; i++) pthread_create(&t[i], NULL, vis_work, NULL);
    vis_work(NULL);
    for (int i = 1; i < threads; i++) pthread_join(t[i], NULL);
}

void world_free(World *w) {
    free(w->f); free(w->fi); free(w->lm); free(w->probe); free(w->vtx); free(w->idx); free(w->range); free(w->vis);
    memset(w, 0, sizeof *w);
}
