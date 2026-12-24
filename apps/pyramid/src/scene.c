#include "scene.h"

World *g_world;
Cam g_cam;
v3 g_right, g_up, g_fwd;
float g_flick = 1, g_exposure = 1;
int set_sprites, set_fire, set_ui, g_gem_near = -1;
const float GEMCOL[5][3] = {{.55f, .86f, 1}, {1, .42f, .50f}, {.45f, 1, .62f}, {1, .80f, .35f}, {.78f, .58f, 1}};

static int mat_set[M_COUNT], t_lm = -1, vb_world = -1, set_env, set_shaft, set_water;
static float tanx, tany;
static m4 VP;

typedef struct { int vb, ib, n, nv, set; char name[32]; } Mesh;
static Mesh mesh[80];
static int nmesh;

int mesh_id(const char *name) {
    for (int i = 0; i < nmesh; i++) if (!strcmp(mesh[i].name, name)) return i;
    int nv, ni;
    const uint8_t *p = pak_find(name, &nv, &ni, NULL, NULL);
    if (!p) return -1;
    Mesh *m = &mesh[nmesh];
    snprintf(m->name, sizeof m->name, "%s", name);
    m->nv = nv; m->n = ni;
    m->vb = r_vbuf(p, (size_t)nv * sizeof(Vtx));
    m->ib = r_vbuf(p + (size_t)nv * sizeof(Vtx), (size_t)ni * 4);
    char b[64];
    snprintf(b, sizeof b, "%s_c", name);
    int c = r_tex(b);
    snprintf(b, sizeof b, "%s_n", name);
    int n = r_tex(b);
    if (c < 0) { c = r_tex("grain_c"); n = r_tex("grain_n"); }
    m->set = r_set(c, n, r_tex("env"), -1);
    return nmesh++;
}

static const char *PNAME[PK_N] = {"column", "cat", "obelisk", "sarco", "jackal", "vase1", "vase3", "urn", "pot", "chest", "bowl",
                                  "rubble", "lion", "torch", "brazier", "pedestal", NULL, "plate", NULL, "skull",
                                  "bigcol", "guard", "horus", "palm", "reed", "block", "drum"};
static int pmesh[PK_N], far_sarco, far_guard, far_horus;

int scene_load(void) {
    const void *b = pak_find("relief", NULL, NULL, NULL, NULL);
    if (!b) return -1;
    memcpy(g_relief, b, sizeof g_relief);
    for (int i = 0; i < PK_N; i++) pmesh[i] = PNAME[i] ? mesh_id(PNAME[i]) : -1;
    int sp = r_tex("sprites"), en = r_tex("env"), de = r_tex("detail");
    set_sprites = r_set(sp, -1, -1, -1);
    set_fire = r_set(r_tex("fire"), -1, -1, -1);
    set_env = r_set(en, en, en, -1);
    set_shaft = r_set(de, -1, -1, -1);
    far_sarco = mesh_id("sarco_far"); far_guard = mesh_id("guard_far"); far_horus = mesh_id("horus_far");
    set_water = r_set(r_tex("stone_c"), de, en, -1);
    for (int i = 0; i < M_COUNT; i++) mat_set[i] = -1;
    return 0;
}

// The walls' and floors' pictures are most of the pack and take seconds to
// load: one at a call, while the title and the card show. 0: all are there.
int scene_warm(void) {
    static int next;
    if (next >= M_COUNT * 2) return 0;
    char a[32];
    snprintf(a, 32, "%s_%c", mat_names[next / 2], next & 1 ? 'n' : 'c');
    r_tex(a);
    return ++next < M_COUNT * 2;
}

void scene_level(World *w) {
    r_finish();
    for (int i = 0; i < M_COUNT; i++) r_set_free(mat_set[i]);
    r_tex_free(t_lm);
    r_vbuf_free(vb_world);
    g_world = w;
    t_lm = r_tex_new(LMW, w->lmh * 2, 1, w->lm, 0);
    int det = r_tex("detail");
    for (int i = 0; i < M_COUNT; i++) {
        char a[32], b[32];
        snprintf(a, 32, "%s_c", mat_names[i]);
        snprintf(b, 32, "%s_n", mat_names[i]);
        mat_set[i] = r_set(r_tex(a), r_tex(b), det, t_lm);
    }
    vb_world = r_vbuf(w->vtx, (size_t)w->nv * sizeof(Vtx));
}

static uint8_t seen[CELLS];
int cell_seen(int c) { return seen[c]; }

static void sight(void) {
    const Level *l = g_world->l;
    int n = l->n, x = cellof(g_cam.p.x), z = cellof(g_cam.p.z);
    memset(seen, 0, n * n);
    if (!open_(l, x, z)) return;
    const uint8_t *v = g_world->vis + (size_t)at(l, x, z) * g_world->visstride;
    v3 f = norm(V(g_fwd.x, 0, g_fwd.z)), r = V(g_right.x, 0, g_right.z);
    float tx = tanx * 1.12f + fabsf(sinf(g_cam.pitch)) * 1.2f, R = S * 0.75f;
    float lim = R * sqrtf(1 + tx * tx);
    for (int i = 0; i < n * n; i++) if (v[i >> 3] >> (i & 7) & 1) {
        v3 d = sub(centre(i % n, i / n), V(g_cam.p.x, 0, g_cam.p.z));
        float a = dot(d, f), b = fabsf(dot(d, r));
        if (a > -R && b - a * tx < lim) seen[i] = 1;
    }
}

void scene_begin(const Cam *c) {
    g_cam = *c;
    float cy = cosf(c->yaw), sy = sinf(c->yaw), cp = cosf(c->pitch), sp = sinf(c->pitch);
    g_fwd = V(sy * cp, sp, -cy * cp);
    g_right = V(cy, 0, sy);
    g_up = cross(g_right, g_fwd);
    if (c->roll) {
        v3 r = add(mul(g_right, cosf(c->roll)), mul(g_up, sinf(c->roll)));
        g_up = cross(r, g_fwd);
        g_right = r;
    }
    tany = tanf(c->fovy / 2);
    tanx = tany * 1334.0f / 750.0f;
    const float zn = 0.05f, zf = 130;
    m4 vw = {{g_right.x, g_up.x, -g_fwd.x, 0, g_right.y, g_up.y, -g_fwd.y, 0, g_right.z, g_up.z, -g_fwd.z, 0,
              -dot(g_right, c->p), -dot(g_up, c->p), dot(g_fwd, c->p), 1}};
    m4 pr = {{1 / tanx, 0, 0, 0, 0, -1 / tany, 0, 0, 0, 0, zf / (zn - zf), -1, 0, 0, zn * zf / (zn - zf), 0}};
    VP = m4mul(pr, vw);
    float t = c->t;
    Frame f = {.vp = VP};
    float fa = 1 + .10f * sinf(t * 9.1f) * sinf(t * 5.3f) + .07f * sinf(t * 17.7f + 1), fb = 1 + .10f * sinf(t * 8.3f + 2) * sinf(t * 6.1f) + .07f * sinf(t * 15.1f + 4);
    float fh = 1 + .06f * sinf(t * 11.3f) + .05f * sinf(t * 19.1f + 1.7f);
    g_flick = (fa + fb) / 2;
    f.eye[0] = c->p.x; f.eye[1] = c->p.y; f.eye[2] = c->p.z; f.eye[3] = t;
    v3 h = add(add(mad(c->p, g_fwd, .42f), mul(g_right, .34f)), mul(g_up, -.02f));
    // (the flame must not end up inside a wall)
    if (!open_(g_world->l, cellof(h.x), cellof(h.z))) h = c->p;
    f.hand[0] = h.x; f.hand[1] = h.y; f.hand[2] = h.z; f.hand[3] = c->hand * fh;
    g_gem_near = -1;
    float best = 7 * 7;
    const Level *l = g_world->l;
    for (int i = 0; i < l->ngem; i++) if (!l->gem[i].got) {
        v3 d = sub(l->gem[i].p, c->p);
        float q = dot(d, d);
        if (q < best && sees(l, c->p.x, c->p.z, l->gem[i].p.x, l->gem[i].p.z)) { best = q; g_gem_near = i; }
    }
    const float *gc = GEMCOL[g_gem_near >= 0 ? l->gem[g_gem_near].kind : 0];
    if (g_gem_near >= 0) {
        v3 g = l->gem[g_gem_near].p;
        f.gem[0] = g.x; f.gem[1] = g.y; f.gem[2] = g.z;
        f.gem[3] = .35f * smooth(7, 4, sqrtf(best)) * (1 + .2f * sinf(t * 2.2f));
    }
    f.gemc[0] = gc[0]; f.gemc[1] = gc[1]; f.gemc[2] = gc[2];
    // the eye gets used to the light: dark corners open up, a fire near by does not blind
    static float seen_t, open_eye = 1.4f;
    float sh[16];
    probe_at(g_world, c->p, sh);
    v3 fw = add(c->p, mul(g_fwd, .9f));
    float E = sh[3] * .75f + sh[7] + sh[15] * .85f, sh2[16];
    if (open_(l, cellof(fw.x), cellof(fw.z))) { probe_at(g_world, fw, sh2); E = .5f * E + .5f * (sh2[3] * .75f + sh2[7] + sh2[15] * .85f); }
    float want = clampf(1.38f * powf(.42f / (E + .10f), .55f), .50f, 2.6f), dt = t - seen_t;
    if (dt < 0 || dt > .5f) open_eye = want; else open_eye += (want - open_eye) * (1 - expf(-dt * 1.6f));
    seen_t = t;
    f.gemc[3] = g_exposure = open_eye;
    f.fog[0] = .080f; f.fog[1] = .062f; f.fog[2] = .044f; f.fog[3] = .012f;
    f.flick[0] = fa; f.flick[1] = fb; f.flick[2] = g_right.x; f.flick[3] = g_right.z;
    r_begin(&f);
    sight();
    const World *w = g_world;
    int N = l->n * l->n;
    for (int m = 0; m < M_COUNT; m++) {
        int n = 0;
        for (int i = 0; i < N; i++) if (seen[i]) n += w->range[i][m].count;
        if (!n) continue;
        uint32_t first, *o = r_dyni(n, &first);
        if (!o) break;
        for (int i = 0; i < N; i++) if (seen[i] && w->range[i][m].count) {
            memcpy(o, w->idx + w->range[i][m].first, w->range[i][m].count * 4);
            o += w->range[i][m].count;
        }
        r_pipe(IS_FLOOR(m) ? P_FLOOR : P_WALL);
        r_bind(mat_set[m]);
        r_draw(vb_world, -1, first, n, 0);
    }
}

// ---------------------------------------------------------------- things

static void light_at(v3 p, Push *q) {
    float s[16];
    probe_at(g_world, p, s);
    static const float C[4][3] = {{1, .66f, .37f}, {.99f, .98f, .97f}, {0, 0, 0}, {1, .86f, .68f}};
    for (int c = 0; c < 3; c++) {
        float *o = c == 0 ? q->lr : c == 1 ? q->lg : q->lb;
        for (int i = 0; i < 4; i++) {
            o[i] = s[i] * C[0][c] * g_flick + s[4 + i] * C[1][c] + s[12 + i] * C[3][c];
            if (g_gem_near >= 0) o[i] += s[8 + i] * GEMCOL[g_world->l->gem[g_gem_near].kind][c];
        }
    }
}

void draw_mesh(int id, const m4 *m, v3 at_, const float tint[4], float gloss, float metal, float glow, int pp) {
    if (id < 0 || (r_tris + mesh[id].n / 3 > TRI_HARD && strcmp(mesh[id].name, "handtorch"))) return;
    Push q;
    const float *a = m->m;
    for (int r = 0; r < 3; r++) for (int c = 0; c < 4; c++) q.m[r * 4 + c] = a[c * 4 + r];
    light_at(at_, &q);
    q.k[0] = gloss; q.k[1] = metal; q.k[2] = glow; q.k[3] = 1;
    memcpy(q.tint, tint, 16);
    r_pipe(pp);
    r_bind(mesh[id].set);
    r_push(&q);
    r_draw(mesh[id].vb, mesh[id].ib, 0, mesh[id].n, 0);
}

void scene_static(void) {
    const Level *l = g_world->l;
    for (int i = 0; i < l->nprop; i++) {
        const Prop *p = &l->prop[i];
        if (!seen[p->cell] || pmesh[p->kind] < 0) continue;
        v3 d = sub(p->p, g_cam.p);
        float dist = len(d);
        if (dot(d, g_fwd) < -2.2f || (dist > 26 && p->h < 1.5f)) continue;
        m4 m = m4mul(m4trans(p->p), m4mul(m4roty(p->yaw), p->kind == PK_COLUMN ? m4scale3(1, p->scale, 1) : m4scale(p->scale)));
        float white[4] = {1, 1, 1, 1};
        v3 la = add(p->p, V(0, p->kind == PK_COLUMN || p->kind == PK_BIGCOL || p->kind == PK_PALM ? 1.8f : p->h * .5f + .1f, 0));
        if (p->kind == PK_GUARD || p->kind == PK_HORUS) la = mad(la, V(sinf(p->yaw), 0, cosf(p->yaw)), .8f);
        if (p->kind == PK_COLUMN || p->kind == PK_BIGCOL) la = mad(la, norm(V(-d.x, 0, -d.z)), 1.0f);       // the side one sees
        if (p->kind == PK_TORCH || p->kind == PK_LION) la = mad(la, V(sinf(p->yaw), 0, cosf(p->yaw)), .35f);
        int id = pmesh[p->kind];
        if (p->kind == PK_SARCO && dist > 4.5f) id = far_sarco;
        if ((p->kind == PK_GUARD || p->kind == PK_HORUS) && (dist > 5.5f || r_tris > TRI_FULL - 22000)) id = p->kind == PK_GUARD ? far_guard : far_horus;
        if (r_tris + mesh[id].n / 3 > TRI_FULL && p->r <= 0) continue;
        draw_mesh(id, &m, la, white, 1, 1, 0, P_PROP);
    }
    // water
    for (int i = 0; i < l->n * l->n; i++) if (seen[i] && l->c[i].dark >= 2) {
        int deep = l->c[i].dark >= 3;
        int v0; uint32_t i0;
        Vtx *v = r_dynv(4, &v0);
        uint32_t *ix = r_dyni(6, &i0);
        if (!v || !ix) break;
        v3 c = centre(i % l->n, i / l->n);
        for (int k = 0; k < 4; k++) {
            v[k] = (Vtx){.p = {c.x + (k == 1 || k == 2 ? 1.f : -1.f) * (deep ? 1.2f : 1), deep ? -CHD + .5f : 0.045f, c.z + (k >= 2 ? 1.f : -1.f) * (deep ? 1.2f : 1)}, .n = {0, 127}, .t = {127}, .c = {255, 255, 255, 255}};
        }
        uint32_t e[6] = {0, 1, 2, 0, 2, 3};
        memcpy(ix, e, 24);
        Push q = {{1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0}};
        light_at(add(c, V(0, .5f, 0)), &q);
        if (deep) for (int j = 0; j < 4; j++) { q.lr[j] *= .42f; q.lg[j] *= .44f; q.lb[j] *= .46f; }
        q.tint[0] = deep ? .10f : 1; q.tint[1] = deep ? .13f : 1; q.tint[2] = deep ? .15f : 1; q.k[3] = 1;
        r_pipe(P_WATER); r_bind(set_water); r_push(&q);
        r_draw(-1, -1, i0, 6, v0);
    }
}

// ---------------------------------------------------------------- light and dust

typedef struct { v3 c[4]; float uv[4], rgb[3], bright, alpha, solid; int set; } Spr;
static Spr spr[3000];
static int nspr;

void sprite_quad(const v3 c[4], const float uv[4], int set, const float rgb[3], float bright, float alpha, float solid) {
    if (nspr >= 3000 || alpha <= 0.002f) return;
    Spr *s = &spr[nspr++];
    memcpy(s->c, c, sizeof s->c); memcpy(s->uv, uv, 16); memcpy(s->rgb, rgb, 12);
    s->bright = bright; s->alpha = alpha; s->solid = solid; s->set = set;
}

static void field(int f, float uv[4]) {
    uv[0] = (f % 4) / 4.f + .002f; uv[1] = (f / 4) / 4.f + .002f; uv[2] = uv[0] + .246f; uv[3] = uv[1] + .246f;
}

// facing the eye, w x h metres
void sprite(v3 p, float w, float h, int f, const float rgb[3], float bright, float alpha, float solid, float rot) {
    if (dot(sub(p, g_cam.p), g_fwd) < 0.03f) return;
    float cr = cosf(rot), sr = sinf(rot), uv[4];
    v3 x = add(mul(g_right, cr), mul(g_up, sr)), y = add(mul(g_right, -sr), mul(g_up, cr));
    v3 c[4] = {mad(mad(p, x, -w / 2), y, -h / 2), mad(mad(p, x, w / 2), y, -h / 2), mad(mad(p, x, w / 2), y, h / 2), mad(mad(p, x, -w / 2), y, h / 2)};
    field(f, uv);
    sprite_quad(c, uv, set_sprites, rgb, bright, alpha, solid);
}

void sprites_flush(void) {
    r_pipe(P_SPRITE);
    for (int i = 0; i < nspr;) {
        int j = i;
        while (j < nspr && spr[j].set == spr[i].set) j++;
        int n = j - i, v0; uint32_t i0;
        Vtx *v = r_dynv(n * 4, &v0);
        uint32_t *ix = r_dyni(n * 6, &i0);
        if (!v || !ix) break;
        for (int k = 0; k < n; k++) {
            const Spr *s = &spr[i + k];
            for (int q = 0; q < 4; q++) {
                Vtx *o = v++;
                *o = (Vtx){.p = {s->c[q].x, s->c[q].y, s->c[q].z}, .uv = {q == 1 || q == 2 ? s->uv[2] : s->uv[0], q >= 2 ? s->uv[1] : s->uv[3]}, .lm = {s->bright, s->solid}};
                for (int a = 0; a < 3; a++) o->c[a] = (uint8_t)(sqrtf(clampf(s->rgb[a], 0, 1)) * 255);
                o->c[3] = (uint8_t)(clampf(s->alpha, 0, 1) * 255);
            }
            uint32_t b = k * 4, e[6] = {b, b + 1, b + 2, b, b + 2, b + 3};
            memcpy(ix + k * 6, e, 24);
        }
        r_bind(spr[i].set);
        r_draw(-1, -1, i0, n * 6, v0);
        i = j;
    }
    nspr = 0;
}

static void flame(v3 p, float s, float bright, int seed) {
    int f = (int)(g_cam.t * 26 + seed * 17.3f) & 63;
    v3 d = V(p.x - g_cam.p.x, 0, p.z - g_cam.p.z), r = norm(cross(d, V(0, 1, 0)));
    float w = .62f * s, h = 1.24f * s, base = .13f * s;
    if (seed & 1) r = mul(r, -1);
    v3 a = V(p.x, p.y - base, p.z);
    v3 c[4] = {mad(a, r, -w / 2), mad(a, r, w / 2), add(mad(a, r, w / 2), V(0, h, 0)), add(mad(a, r, -w / 2), V(0, h, 0))};
    float uv[4] = {(f % 8) / 8.f + .003f, (f / 8) / 8.f + .002f, (f % 8 + 1) / 8.f - .003f, (f / 8 + 1) / 8.f - .002f};
    static const float w1[3] = {1, .74f, .62f};
    sprite_quad(c, uv, set_fire, w1, bright, 1, .45f);
}

void scene_lights(void) {
    const Level *l = g_world->l;
    static const float white[3] = {1, 1, 1}, warm[3] = {1, .50f, .18f};
    // webs, lit by where they hang
    for (int i = 0; i < l->nweb; i++) {
        const Web *w = &l->web[i];
        v3 in = V(sinf(w->yaw), 0, cosf(w->yaw)), t = V(in.z, 0, -in.x), q = mad(w->p, in, .2f);
        int c = at(l, cellof(q.x), cellof(q.z));
        if (!inside(l, cellof(q.x), cellof(q.z)) || !seen[c]) continue;
        float s = w->size, uv[4], sh[16];
        probe_at(g_world, V(q.x, 3.0f, q.z), sh);
        float e = sh[3] * .7f + sh[7] + sh[15] * .8f + .06f, rgb[3] = {1, .82f, .62f};
        if (w->kind == 0) {                                  // across the corner, in three sheets
            for (int k = 0; k < 2; k++) {
                float z = k ? .10f : .30f;
                v3 a = add(mad(w->p, in, .02f + z * .3f), V(0, -.01f - z * .3f, 0));
                v3 c4[4] = {add(mad(mad(a, t, -s * .72f), in, s * .72f * (k ? 1 : .8f)), V(0, 0, 0)), add(a, V(0, 0, 0)), add(a, V(0, -s, 0)), add(mad(mad(a, t, -s * .72f), in, s * .72f), V(0, -s, 0))};
                v3 d4[4] = {add(mad(mad(a, t, s * .72f), in, s * .72f), V(0, 0, 0)), a, add(a, V(0, -s, 0)), add(mad(mad(a, t, s * .72f), in, s * .72f), V(0, -s, 0))};
                field(2, uv);
                float fl[4] = {uv[2], uv[3], uv[0], uv[1]};
                sprite_quad(k ? c4 : d4, fl, set_sprites, rgb, e * 1.1f, .85f, .8f);
            }
        } else if (w->kind == 1) {
            v3 c4[4] = {add(mad(w->p, t, -s * .6f), V(0, -s, 0)), add(mad(w->p, t, s * .6f), V(0, -s, 0)), mad(mad(w->p, t, s * .6f), in, s * .5f), mad(mad(w->p, t, -s * .6f), in, s * .5f)};
            field(3, uv);
            sprite_quad(c4, uv, set_sprites, rgb, e, .8f, .8f);
        } else {
            v3 c4[4] = {add(w->p, V(-1.1f, 0, -1.1f)), add(w->p, V(1.1f, 0, -1.1f)), add(w->p, V(1.1f, 0, 1.1f)), add(w->p, V(-1.1f, 0, 1.1f))};
            field(4, uv);
            sprite_quad(c4, uv, set_sprites, rgb, e * 1.2f, .9f, .8f);
        }
    }
    sprites_flush();
    // sunbeams: a slanted box each, seen from inside out
    static const int F[6][4] = {{0, 1, 2, 3}, {5, 4, 7, 6}, {4, 0, 3, 7}, {1, 5, 6, 2}, {3, 2, 6, 7}, {4, 5, 1, 0}};
    for (int z = 0; z < l->n; z++) for (int x = 0; x < l->n; x++) {
        const Cell *c = &l->c[at(l, x, z)];
        if (!c->shaft) continue;
        int vis = 0;
        for (int b = -1; b <= 1; b++) for (int a = -1; a <= 1; a++) if (inside(l, x + a, z + b)) vis |= seen[at(l, x + a, z + b)];
        if (!vis) continue;
        int v0; uint32_t i0;
        Vtx *v = r_dynv(8, &v0);
        uint32_t *ix = r_dyni(36, &i0);
        if (!v || !ix) break;
        float SHAFT = wellw(c), hh = SHAFT / 2 + .01f, sx = SUN.x / SUN.y, sz = SUN.z / SUN.y, cx = (x + .5f) * S - sx * c->h, cz = (z + .5f) * S - sz * c->h;
        for (int k = 0; k < 8; k++) {
            float y = (k & 3) >= 2 ? c->h : 0.f;
            v[k] = (Vtx){.p = {cx + sx * y + ((k & 3) == 1 || (k & 3) == 2 ? hh : -hh), y, cz + sz * y + (k >= 4 ? -hh : hh)}, .uv = {cx, cz}, .lm = {c->h, c->shaft == 2 ? .42f : .62f}, .c = {(uint8_t)(SHAFT * 100), 255, 255, 255}};
        }
        for (int k = 0; k < 6; k++) { uint32_t e[6] = {F[k][0], F[k][1], F[k][2], F[k][0], F[k][2], F[k][3]}; memcpy(ix + k * 6, e, 24); }
        r_pipe(P_SHAFT); r_bind(set_shaft);
        r_draw(-1, -1, i0, 36, v0);
    }
    // flames, and the light round them in the dusty air
    for (int i = 0; i < l->ntorch; i++) {
        const Torch *t = &l->torch[i];
        int c = at(l, cellof(t->p.x), cellof(t->p.z));
        if (!seen[c]) continue;
        float s = t->brazier ? .82f : .46f;
        flame(add(t->p, V(0, t->brazier ? -.30f : -.10f, 0)), s, .95f, i);
        if (t->brazier) flame(add(t->p, V(.07f, -.32f, .05f)), s * .7f, .75f, i * 3 + 1);
        v3 d = sub(t->p, g_cam.p);
        float k = clampf(len(d) / 2.5f, .25f, 1);
        sprite(mad(add(t->p, V(0, .1f, 0)), norm(d), -.15f), t->brazier ? 3.0f : 2.0f, t->brazier ? 3.0f : 2.0f, 1, warm, 1.0f, .17f * k * g_flick, 0, 0);
    }
    // motes: a cloud that goes along with you, bright where the sun falls
    for (int i = 0; i < 220; i++) {
        uint32_t h = hash32(i * 7919 + 13);
        float a = (h & 1023) / 1023.f, b = (h >> 10 & 1023) / 1023.f, q = (h >> 20 & 1023) / 1023.f, R = 7;
        v3 p = V(a * R + sinf(g_cam.t * .13f + i) * .3f + g_cam.t * .05f, b * 4 - g_cam.t * .03f * (1 + q), q * R + cosf(g_cam.t * .11f + i * 2) * .3f);
        p.x = g_cam.p.x + (p.x - g_cam.p.x - floorf((p.x - g_cam.p.x) / R + .5f) * R);
        p.z = g_cam.p.z + (p.z - g_cam.p.z - floorf((p.z - g_cam.p.z) / R + .5f) * R);
        p.y = p.y - floorf(p.y / 4) * 4;
        int cx = cellof(p.x), cz = cellof(p.z);
        if (!open_(l, cx, cz) || !seen[at(l, cx, cz)]) continue;
        float sun = 0;
        for (int d = -1; d < 4; d++) {
            int x = cx + (d < 0 ? 0 : DX[d]), z = cz + (d < 0 ? 0 : DZ[d]);
            if (!open_(l, x, z) || !l->c[at(l, x, z)].shaft) continue;
            float hc = l->c[at(l, x, z)].h, ox = (x + .5f) * S - SUN.x / SUN.y * (hc - p.y), oz = (z + .5f) * S - SUN.z / SUN.y * (hc - p.y);
            if (fabsf(p.x - ox) < wellw(&l->c[at(l, x, z)]) * .5f && fabsf(p.z - oz) < wellw(&l->c[at(l, x, z)]) * .5f) sun = 1;
        }
        v3 d = sub(p, g_cam.p);
        float dist = len(d), al = (sun ? .85f : .16f) * smooth(.3f, .9f, dist) * smooth(3.6f, 2.4f, dist);
        sprite(p, sun ? .013f : .009f, sun ? .013f : .009f, 0, sun ? white : warm, sun ? 2.5f : 1.2f, al, 0, 0);
    }
    sprites_flush();
}
