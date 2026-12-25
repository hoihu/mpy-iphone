#include "scene.h"

Cam g_cam;
v3 g_right, g_up, g_fwd;
float g_exposure = 4;
int set_ui;
const Look PLAIN = {1, 0, 1, 0, {1, 1, 1}};

static const char *MAT[MT_N] = {"wall", "floor", "ceil", "trim", "dark", "hull", "hazard", NULL};
static int zvb[NZONE], zib[NZONE], zset[NZONE][MT_N][4], pset[NZONE][4], gset[NZONE][4];
static const uint32_t *zrange[NZONE];
static int set_spr, set_boom[2], seen[NZONE], cur;
static float tanx, tany, PULSE;
static m4 VP;
typedef struct { int vb, ib, n; char name[24]; } Mesh;
static Mesh mesh[48];
static int nmesh;
static struct { v3 p; float c[3], reach, w; } li[24];
static int nli, lit;                                         // lit: how many of the lights matter now
int g_skip;
static Frame F;

int zone_seen(int z) { return z >= 0 && seen[z]; }

int mesh_id(const char *name) {
    for (int i = 0; i < nmesh; i++) if (!strcmp(mesh[i].name, name)) return i;
    int nv, ni;
    const uint8_t *p = pak_find(name, &nv, &ni, NULL, NULL);
    if (!p || nmesh == 48) { fprintf(stderr, "magnetar: no mesh %s\n", name); return -1; }
    Mesh *m = &mesh[nmesh];
    snprintf(m->name, sizeof m->name, "%s", name);
    m->n = ni;
    m->vb = r_vbuf(p, (size_t)nv * sizeof(Vtx));
    m->ib = r_vbuf(p + (size_t)nv * sizeof(Vtx), (size_t)ni * 4);
    return nmesh++;
}

int scene_load(void) {
    int hc = r_tex("hull_c"), hn = r_tex("hull_n"), spr = r_tex("sprites"), sky = r_tex("sky");
    if (hc < 0 || spr < 0 || sky < 0) return -1;
    for (int i = 0; i < NZONE; i++) {
        char b[32]; int nv, ni, env[4];
        snprintf(b, sizeof b, "zone%d", i);
        const uint8_t *p = pak_find(b, &nv, &ni, NULL, NULL);
        snprintf(b, sizeof b, "range%d", i);
        zrange[i] = pak_find(b, NULL, NULL, NULL, NULL);
        if (!p || !zrange[i]) return -1;
        zvb[i] = r_vbuf(p, (size_t)nv * sizeof(Vtx)); zib[i] = r_vbuf(p + (size_t)nv * sizeof(Vtx), (size_t)ni * 4);
        snprintf(b, sizeof b, "lm%d", i);
        int lm = r_tex(b);
        for (int s = 0; s < 4; s++) { snprintf(b, sizeof b, "env%d_%d", i, s); env[s] = r_tex(b); pset[i][s] = r_set(hc, hn, -1, env[s]); gset[i][s] = r_set(sky, spr, -1, env[s]); }
        for (int m = 0; m < MT_N; m++) for (int s = 0; s < 4; s++) {
            char c[32], n[32];
            snprintf(c, 32, "%s_c", MAT[m] ? MAT[m] : "hull"); snprintf(n, 32, "%s_n", MAT[m] ? MAT[m] : "hull");
            zset[i][m][s] = zrange[i][m * 2 + 1] ? r_set(r_tex(c), r_tex(n), lm, env[s]) : -1;
        }
    }
    set_spr = r_set(spr, -1, -1, -1);
    set_boom[0] = r_set(r_tex("boom1"), -1, -1, -1); set_boom[1] = r_set(r_tex("boom2"), -1, -1, -1);
    return 0;
}

static int state(const Zone *z) { return (z->k[0] > .45f) | (z->k[1] > .45f || (!z->bank[1] && z->k[0] > .45f) ? 2 : 0); }
static float envk(const Zone *z) {                           // between the four pictures: a little less, a little more
    float a = z->k[0], b = z->bank[1] ? z->k[1] : a; int s = state(z);
    float full = ((s & 1) + (s >> 1)) * .5f, now = (a + b) * .5f;
    return s ? clampf(.25f + .75f * now / full, .2f, 1.3f) : clampf(.25f + z->k[3], 0, 1.0f);
}

void scene_light(v3 p, float r, float g, float b, float reach) {
    if (nli == 24) return;
    li[nli].p = p; li[nli].c[0] = r; li[nli].c[1] = g; li[nli].c[2] = b; li[nli].reach = reach;
    float d = len(sub(p, g_cam.p));
    li[nli++].w = (r + g + b) * (reach + 2) / (d + 2);
}

int project(v3 p, float *x, float *y) {
    const float *m = VP.m;
    float w = m[3] * p.x + m[7] * p.y + m[11] * p.z + m[15];
    if (w < .05f) return 0;
    *x = (m[0] * p.x + m[4] * p.y + m[8] * p.z + m[12]) / w * .5f + .5f; *y = (m[1] * p.x + m[5] * p.y + m[9] * p.z + m[13]) / w * .5f + .5f;
    return 1;
}

static void box_of(const Zone *z, v3 eye, float mid[4], float hf[4], float at[4]) {
    // a way with a bend: the straight piece one is in
    float r[4] = {z->x0, z->z0, z->x1, z->z1};
    for (int i = 0; i < z->nrect && !z->room; i++) { const float *q = z->rect[i]; if (eye.x > q[0] - .1f && eye.x < q[2] + .1f && eye.z > q[1] - .1f && eye.z < q[3] + .1f) { memcpy(r, q, 16); break; } }
    mid[0] = (r[0] + r[2]) / 2; mid[1] = z->h / 2; mid[2] = (r[1] + r[3]) / 2; mid[3] = 0;
    hf[0] = (r[2] - r[0]) / 2; hf[1] = z->h / 2; hf[2] = (r[3] - r[1]) / 2; hf[3] = 0;
    at[0] = clampf(z->at.x, r[0] + .3f, r[2] - .3f); at[1] = z->at.y; at[2] = clampf(z->at.z, r[1] + .3f, r[3] - .3f); at[3] = 0;
}

void scene_begin(const Cam *c, float pulse) {
    g_cam = *c; PULSE = pulse;
    float cy = cosf(c->yaw), sy = sinf(c->yaw), cp = cosf(c->pitch), sp = sinf(c->pitch);
    g_fwd = V(sy * cp, sp, -cy * cp); g_right = V(cy, 0, sy); g_up = cross(g_right, g_fwd);
    if (c->roll) { v3 r = add(mul(g_right, cosf(c->roll)), mul(g_up, sinf(c->roll))); g_up = cross(r, g_fwd); g_right = r; }
    tany = tanf(c->fovy / 2); tanx = tany * 1334.0f / 750.0f;
    const float zn = 0.04f, zf = 90;
    m4 vw = {{g_right.x, g_up.x, -g_fwd.x, 0, g_right.y, g_up.y, -g_fwd.y, 0, g_right.z, g_up.z, -g_fwd.z, 0, -dot(g_right, c->p), -dot(g_up, c->p), dot(g_fwd, c->p), 1}};
    m4 pr = {{1 / tanx, 0, 0, 0, 0, -1 / tany, 0, 0, 0, 0, zf / (zn - zf), -1, 0, 0, zn * zf / (zn - zf), 0}};
    VP = m4mul(pr, vw);
    int z = zone_at(c->p.x, c->p.z);
    if (z >= 0) cur = z;
    memset(seen, 0, sizeof seen);
    seen[cur] = 1;
    for (int pass = 0; pass < 2; pass++) for (int i = 0; i < NDOOR; i++) if (D[i].open > .01f) { if (seen[D[i].za]) seen[D[i].zb] = 1; else if (seen[D[i].zb]) seen[D[i].za] = 1; }
    memset(&F, 0, sizeof F);
    F.vp = VP;
    F.eye[0] = c->p.x; F.eye[1] = c->p.y; F.eye[2] = c->p.z; F.eye[3] = c->t;
    // the eye gets used to the light
    static float seen_t = -99, open_eye = 4;
    float E = lum_at(c->p, 0) * .5f + lum_at(add(c->p, mul(g_fwd, minf(3, ray(c->p, g_fwd, 3, NULL) * .8f))), 0) * .5f;
    float want = clampf(2.35f * powf(.13f / (E + .012f), .70f), .75f, 4.4f), dt = c->t - seen_t;
    if (dt < 0 || dt > .5f) open_eye = want; else open_eye += (want - open_eye) * (1 - expf(-dt * (want < open_eye ? 4.f : 1.1f)));
    seen_t = c->t;
    F.look[0] = g_exposure = open_eye; F.look[1] = .0085f; F.look[2] = pulse;
    // haze has the colour of the light round about
    float l[3][4];
    light_at(V(c->p.x, minf(2.6f, Z[cur].h - .5f), c->p.z), l);
    for (int i = 0; i < 3; i++) F.fog[i] = maxf(l[i][3], 0) * .42f + .001f;
    F.fog[3] = Z[cur].k[2] * .9f;
    box_of(&Z[cur], c->p, F.box, F.half, F.at);
    // the two brightest of the last frame's lights that move
    int nl = 0;
    for (int k = 0; k < 2; k++) {
        int b = -1;
        for (int i = 0; i < nli; i++) if (li[i].w > 0 && (b < 0 || li[i].w > li[b].w)) b = i;
        if (b < 0 || li[b].w * g_exposure < (k ? 2.2f : .7f)) { F.lp[k][1] = -99; F.lp[k][3] = 1; continue; }        // (each costs 2 ms)
        F.lp[k][0] = li[b].p.x; F.lp[k][1] = li[b].p.y; F.lp[k][2] = li[b].p.z; F.lp[k][3] = 1 / (li[b].reach * li[b].reach);
        for (int i = 0; i < 3; i++) F.lc[k][i] = li[b].c[i];
        li[b].w = 0; nl++;
    }
    nli = 0; lit = nl;
    if (g_skip & 4) lit = 0;
    if (g_skip & 8) lit = 2;
    r_begin(&F);
    for (int i = 0; i < NZONE; i++) if (seen[i]) {
        const Zone *q = &Z[i];
        struct { float a[4], b[4], s[4], r[4], mid[4], hf[4], at[4]; } P;
        static const float LMK[4] = {1.1f, 1.1f, 2.6f, .5f};
        float *o[4] = {P.a, P.b, P.s, P.r};
        for (int g = 0; g < 4; g++) for (int k = 0; k < 3; k++) o[g][k] = q->tint[g][k] * q->k[g] * LMK[g];
        P.a[3] = .82f; P.b[3] = 0; P.s[3] = q->k[2] * .8f; P.r[3] = envk(q);
        box_of(q, c->p, P.mid, P.hf, P.at);
        int st = state(q);
        if (g_skip & 2) continue;
        r_pipe(P_WORLD + lit);
        r_pushn(&P, sizeof P);
        for (int m = 0; m < MT_GLOW; m++) if (zset[i][m][st] >= 0) { r_bind(zset[i][m][st]); r_draw(zvb[i], zib[i], zrange[i][m * 2], zrange[i][m * 2 + 1], 0); }
        if (zrange[i][MT_GLOW * 2 + 1]) {
            float k[4] = {1, 1, 1, 1.5f + .2f * sinf(c->t * 3)};
            r_pipe(P_GLOW); r_bind(zset[i][MT_GLOW][st]); r_pushn(k, 16);
            r_draw(zvb[i], zib[i], zrange[i][MT_GLOW * 2], zrange[i][MT_GLOW * 2 + 1], 0);
        }
    }
}

void scene_glass(float pulse) {
    for (int i = 0; i < NZONE; i++) if (seen[i]) {
        const Zone *z = &Z[i];
        for (int k = 0; k < z->nwin; k++) {
            const Window *w = &z->win[k];
            if (dot(sub(g_cam.p, w->mid), w->n) < 0) continue;
            int v0; uint32_t i0; Vtx *v = r_dynv(4, &v0); uint32_t *ix = r_dyni(6, &i0);
            if (!v || !ix) return;
            for (int e = 0; e < 4; e++) v[e] = (Vtx){.p = {w->c[e].x, w->c[e].y, w->c[e].z}, .n = {(int8_t)(w->n.x * 127), (int8_t)(w->n.y * 127), (int8_t)(w->n.z * 127)}, .lm = {e == 1 || e == 2, e < 2}, .c = {255, 255, 255, 255}};
            uint32_t e[6] = {0, 1, 2, 0, 2, 3};
            memcpy(ix, e, 24);
            float P[8] = {w->crack, w->shut, w->breach > 0 ? 0 : 1, (.85f + .5f * pulse) / maxf(g_exposure * .42f, .4f), w->n.x, w->n.y, w->n.z, 0};
            r_pipe(P_GLASS); r_bind(gset[i][state(z)]); r_pushn(P, 32);
            r_draw(-1, -1, i0, 6, v0);
        }
        // lamps
        for (int b = 0; b < 2; b++) {
            int n = 0; for (int k = 0; k < z->nlamp; k++) n += z->lamp[k].bank == b;
            if (!n) continue;
            int v0; uint32_t i0; Vtx *v = r_dynv(n * 4, &v0); uint32_t *ix = r_dyni(n * 6, &i0);
            if (!v || !ix) return;
            int q = 0;
            for (int k = 0; k < z->nlamp; k++) if (z->lamp[k].bank == b) {
                const Lamp *l = &z->lamp[k];
                uint8_t c = (uint8_t)(clampf(.10f + .85f * sqrtf(clampf(l->on, 0, 1)), 0, 1) * 255);
                for (int e = 0; e < 4; e++) v[q * 4 + e] = (Vtx){.p = {l->p.x + (e == 1 || e == 2 ? l->hx : -l->hx), l->p.y - .012f, l->p.z + (e >= 2 ? l->hz : -l->hz)}, .c = {c, c, c, 255}};
                uint32_t a = q * 4, e[6] = {a, a + 1, a + 2, a, a + 2, a + 3};
                memcpy(ix + q * 6, e, 24); q++;
            }
            float m = maxf(z->tint[b][0], maxf(z->tint[b][1], z->tint[b][2])), P[4] = {z->tint[b][0] / m, z->tint[b][1] / m, z->tint[b][2] / m, 5.5f};
            r_pipe(P_GLOW); r_bind(zset[i][MT_DARK][0]); r_pushn(P, 16);
            r_draw(-1, -1, i0, n * 6, v0);
        }
        // light in the dusty air round lamps, and the red ones
        for (int k = 0; k < z->nlamp; k++) if (z->lamp[k].on > .05f) {
            const Lamp *l = &z->lamp[k]; int b = l->bank;
            float d = len(sub(l->p, g_cam.p)), s = maxf(l->hx, l->hz);
            sprite(add(l->p, V(0, -.12f, 0)), s * 3.2f, s * 2.0f, S_GLOW, z->tint[b], .55f * l->on, .34f * clampf(d / 3, 0, 1), 0, 0);
        }
        static const float red[3] = {1, .07f, .02f};
        float turn = .5f + .5f * sinf(g_cam.t * 5.2f);
        for (int k = 0; k < z->nred; k++) {
            float on = clampf(z->k[3] * 1.2f - .1f, 0, 1) * (.55f + .45f * turn);
            v3 p = mad(z->red[k].p, z->red[k].n, .06f);
            sprite(p, .34f, .24f, S_DOT, red, .25f + 2.6f * on, .30f + .6f * on, 0, 0);
            if (on > .1f) sprite(p, 1.8f, 1.8f, S_GLOW, red, .9f * on, .5f, 0, 0);
        }
        // the star's light stands in the air behind every window
        if (z->nwin && pulse > .13f) for (int k = 0; k < z->nwin; k++) {
            const Window *w = &z->win[k];
            v3 u = sub(w->c[1], w->c[0]), side = sub(w->c[3], w->c[0]); int roof = w->n.y < -.5f;
            v3 along = roof ? side : u, across = roof ? u : side;
            static const float col[3] = {.55f, .72f, 1};
            for (int s = 0; s < 9; s++) {
                v3 a = add(mad(w->c[0], along, (s + .5f) / 9), mul(across, .5f));
                float h = len(across), l = (a.y) / maxf(STARD.y, .1f);
                l = minf(l, 11);
                v3 b = mad(a, STARD, -l);
                sprite_line(a, b, h * .72f, S_TRAIL, col, .40f, .15f * smooth(0, .9f, pulse) * (1 - w->shut), 0);
            }
        }
    }
}

void draw_mesh(int id, const m4 *m, v3 at_, const Look *l) {
    if (id < 0 || r_tris + mesh[id].n / 3 > TRI_HARD || g_skip & 16) return;
    Push q;
    const float *a = m->m;
    for (int r = 0; r < 3; r++) for (int c = 0; c < 4; c++) q.m[r * 4 + c] = a[c * 4 + r];
    float rgb[3][4];
    light_at(at_, rgb);
    memcpy(q.lr, rgb[0], 16); memcpy(q.lg, rgb[1], 16); memcpy(q.lb, rgb[2], 16);
    q.k[0] = l->gloss; q.k[1] = l->metal; q.k[2] = l->glow; q.k[3] = l->heat;
    memcpy(q.tint, l->tint, 12); q.tint[3] = 0;
    r_pipe(P_PROP + lit); r_bind(pset[cur][state(&Z[cur])]); r_push(&q);
    r_draw(mesh[id].vb, mesh[id].ib, 0, mesh[id].n, 0);
}
void draw_core(const m4 *m, float bright) {
    int id = mesh_id("sphere");
    if (id < 0) return;
    Push q;
    memset(&q, 0, sizeof q);
    for (int r = 0; r < 3; r++) for (int c = 0; c < 4; c++) q.m[r * 4 + c] = m->m[c * 4 + r];
    q.k[2] = bright; q.tint[0] = .10f; q.tint[1] = .50f; q.tint[2] = 1;
    r_pipe(P_CORE); r_bind(set_spr); r_push(&q);
    r_draw(mesh[id].vb, mesh[id].ib, 0, mesh[id].n, 0);
}

// ---------------------------------------------------------------- light, fire, smoke

typedef struct { v3 c[4]; float uv[4], rgb[3], bright, alpha, solid, z; int set; } Spr;
#define NSPR 2600
static Spr spr[NSPR];
static uint16_t ord[NSPR];
static int nspr;

static void quad(const v3 c[4], const float uv[4], int set, const float rgb[3], float bright, float alpha, float solid) {
    if (nspr >= NSPR || alpha <= .003f) return;
    v3 m = mul(add(add(c[0], c[1]), add(c[2], c[3])), .25f);
    Spr *s = &spr[nspr++];
    memcpy(s->c, c, sizeof s->c); memcpy(s->uv, uv, 16); memcpy(s->rgb, rgb, 12);
    s->bright = bright; s->alpha = alpha; s->solid = solid; s->set = set; s->z = dot(sub(m, g_cam.p), g_fwd);
}
static void field(int f, float uv[4]) { uv[0] = (f % 4) / 4.f + .002f; uv[1] = (f / 4) / 4.f + .002f; uv[2] = uv[0] + .246f; uv[3] = uv[1] + .246f; }

static void facing(v3 p, float w, float h, float rot, v3 c[4]) {
    float cr = cosf(rot), sr = sinf(rot);
    v3 x = add(mul(g_right, cr), mul(g_up, sr)), y = add(mul(g_right, -sr), mul(g_up, cr));
    c[0] = mad(mad(p, x, -w / 2), y, -h / 2); c[1] = mad(mad(p, x, w / 2), y, -h / 2); c[2] = mad(mad(p, x, w / 2), y, h / 2); c[3] = mad(mad(p, x, -w / 2), y, h / 2);
}
void sprite(v3 p, float w, float h, int f, const float rgb[3], float bright, float alpha, float solid_, float rot) {
    float z = dot(sub(p, g_cam.p), g_fwd), uv[4];
    if (z < .05f) return;
    if (f == S_SMOKE || f == S_SMOKE2) alpha *= smooth(.2f, 1.2f, z);        // not into the eye
    v3 c[4];
    facing(p, w, h, rot, c); field(f, uv);
    quad(c, uv, set_spr, rgb, bright, alpha, solid_);
}
void sprite_boom(v3 p, float size, int which, float fr, float bright, float alpha, int flip) {
    float z = dot(sub(p, g_cam.p), g_fwd);
    if (z < .1f || fr >= 63) return;
    alpha *= smooth(.2f, 1.4f, z);
    static const float w1[3] = {1, 1, 1};
    v3 c[4];
    facing(p, size, size, 0, c);
    int f = (int)fr; float t = fr - f;
    for (int k = 0; k < 2; k++) {                            // one frame fades into the next
        float uv[4] = {((f + k) % 8 + .01f) / 8.f, ((f + k) / 8 + .01f) / 8.f, ((f + k) % 8 + .99f) / 8.f, ((f + k) / 8 + .99f) / 8.f};
        if (flip) { float q = uv[0]; uv[0] = uv[2]; uv[2] = q; }
        quad(c, uv, set_boom[which & 1], w1, bright, alpha * (k ? t : 1) * (k ? 1 : 1 - t * .5f), 1);
    }
}
void sprite_flat(v3 p, v3 n, float s, int f, const float rgb[3], float bright, float alpha, float solid_, float rot) {
    v3 x = norm(cross(fabsf(n.y) > .8f ? V(0, 0, 1) : V(0, 1, 0), n)), y = cross(n, x);
    float cr = cosf(rot) * s / 2, sr = sinf(rot) * s / 2, uv[4];
    v3 a = add(mul(x, cr), mul(y, sr)), b = add(mul(x, -sr), mul(y, cr));
    p = mad(p, n, .008f + .0012f * len(sub(p, g_cam.p)));
    v3 c[4] = {sub(sub(p, a), b), sub(add(p, a), b), add(add(p, a), b), add(sub(p, a), b)};
    field(f, uv);
    quad(c, uv, set_spr, rgb, bright, alpha, solid_);
    if (nspr) spr[nspr - 1].z += 1.0f;                       // under everything that stands on it
}
void sprite_line(v3 a, v3 b, float w, int f, const float rgb[3], float bright, float alpha, float solid_) {
    // cut it off in front of the eye
    float za = dot(sub(a, g_cam.p), g_fwd), zb = dot(sub(b, g_cam.p), g_fwd), uv[4];
    if (za < .06f && zb < .06f) return;
    if (za < .06f) a = lerp3(a, b, (.06f - za) / (zb - za));
    if (zb < .06f) b = lerp3(b, a, (.06f - zb) / (za - zb));
    v3 d = sub(b, a), s = cross(d, sub(mul(add(a, b), .5f), g_cam.p));
    if (len(s) < 1e-6f) return;
    s = mul(norm(s), w / 2);
    v3 c[4] = {sub(a, s), add(a, s), add(b, s), sub(b, s)};
    field(f, uv);
    quad(c, uv, set_spr, rgb, bright, alpha, solid_);
}

static int byz(const void *a, const void *b) { float x = spr[*(const uint16_t *)a].z, y = spr[*(const uint16_t *)b].z; return x < y ? 1 : x > y ? -1 : 0; }
void sprites_flush(void) {
    if (g_skip & 1) { nspr = 0; return; }
    for (int i = 0; i < nspr; i++) ord[i] = (uint16_t)i;
    qsort(ord, nspr, 2, byz);
    r_pipe(P_SPRITE);
    for (int i = 0; i < nspr;) {
        int j = i;
        while (j < nspr && spr[ord[j]].set == spr[ord[i]].set) j++;
        int n = j - i, v0; uint32_t i0;
        Vtx *v = r_dynv(n * 4, &v0); uint32_t *ix = r_dyni(n * 6, &i0);
        if (!v || !ix) break;
        for (int k = 0; k < n; k++) {
            const Spr *s = &spr[ord[i + k]];
            for (int q = 0; q < 4; q++) {
                Vtx *o = v++;
                *o = (Vtx){.p = {s->c[q].x, s->c[q].y, s->c[q].z}, .uv = {q == 1 || q == 2 ? s->uv[2] : s->uv[0], q >= 2 ? s->uv[1] : s->uv[3]}, .lm = {s->bright, s->solid}};
                for (int a = 0; a < 3; a++) o->c[a] = (uint8_t)(sqrtf(clampf(s->rgb[a], 0, 1)) * 255);
                o->c[3] = (uint8_t)(clampf(s->alpha, 0, 1) * 255);
            }
            uint32_t b = k * 4, e[6] = {b, b + 1, b + 2, b, b + 2, b + 3};
            memcpy(ix + k * 6, e, 24);
        }
        r_bind(spr[ord[i]].set);
        r_draw(-1, -1, i0, n * 6, v0);
        i = j;
    }
    nspr = 0;
}
