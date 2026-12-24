// The light of a pyramid, worked out when it is built: flames, sun through the
// light wells, and what the walls throw back, twice. Rays walk the plan cell
// by cell, so a pyramid takes a second or two even on the phone.
//
// Four lights are kept apart, for the game to flicker, tint and put out:
//   0 torches   1 sun and sky, straight   2 the diamonds' glow   3 sun, bounced
#include "world.h"
#include <pthread.h>
#include <stdatomic.h>

const v3 SUN = {0.40f, 0.86f, -0.32f};      // not quite unit; normalised where used
#define ALB 0.40f

typedef struct { int face; float t; v3 p; int sky; } Hit;
typedef struct { float x, z, r, y0, y1; } Occ;
static Occ (*occ)[4];
static uint8_t *nocc;
static float (*rad)[4], (*ind)[4], (*ind2)[4];
static float (*idir)[6];
static int npts;
static World *W;
static Level *L;
static v3 sun;

static int hit_occ(int c, v3 p, v3 d, float t0, float t1) {
    for (int i = 0; i < nocc[c]; i++) {
        const Occ *o = &occ[c][i];
        float ox = p.x - o->x, oz = p.z - o->z, a = d.x * d.x + d.z * d.z, b = ox * d.x + oz * d.z, q = ox * ox + oz * oz - o->r * o->r;
        if (a < 1e-6f) continue;
        float D = b * b - a * q;
        if (D < 0) continue;
        D = sqrtf(D);
        float ta = maxf((-b - D) / a, t0), tb = minf((-b + D) / a, t1);
        if (ta >= tb || tb < 0.02f) continue;
        if (q < 0) continue;                    // from inside it: not its own shadow
        float ya = p.y + d.y * ta, yb = p.y + d.y * tb;
        if (minf(ya, yb) < o->y1 && maxf(ya, yb) > o->y0) return 1;
    }
    return 0;
}

// The first thing in the way. Returns 0 if nothing is before tmax.
static int trace(v3 p, v3 d, float tmax, Hit *h, int props) {
    int x = cellof(p.x), z = cellof(p.z), n = L->n;
    int sx = d.x > 0 ? 1 : -1, sz = d.z > 0 ? 1 : -1;
    float ax = fabsf(d.x) > 1e-6f ? S / fabsf(d.x) : 1e9f, az = fabsf(d.z) > 1e-6f ? S / fabsf(d.z) : 1e9f;
    float tx = fabsf(d.x) > 1e-6f ? ((x + (d.x > 0)) * S - p.x) / d.x : 1e9f;
    float tz = fabsf(d.z) > 1e-6f ? ((z + (d.z > 0)) * S - p.z) / d.z : 1e9f;
    float t = 0;
    if (x < 0 || z < 0 || x >= n || z >= n) return 0;
    for (int i = 0; i < 128; i++) {
        int c = z * n + x;
        const Cell *q = &L->c[c];
        if (q->kind == SOLID) { h->face = -1; h->t = t; h->sky = 0; return 1; }
        float t1 = minf(minf(tx, tz), tmax);
        if (props && nocc[c] && hit_occ(c, p, d, t, t1)) { h->face = -1; h->t = t; h->sky = 0; return 1; }
        // floor or ceiling before the next cell?
        if (d.y > 1e-6f) {
            float tc = (q->h - p.y) / d.y;
            if (tc <= t1) {
                h->t = tc; h->p = mad(p, d, tc); h->face = W->fi[c][1]; h->sky = 0;
                if (q->shaft && fabsf(h->p.x - (x + 0.5f) * S) < wellw(q) * 0.5f && fabsf(h->p.z - (z + 0.5f) * S) < wellw(q) * 0.5f) h->sky = 1;
                return 1;
            }
        } else if (d.y < -1e-6f) {
            float tf = ((q->dark == 3 ? -CHD : 0) - p.y) / d.y;
            if (tf <= t1 && tf >= t - 1e-4f) { h->t = tf; h->p = mad(p, d, tf); h->face = q->dark == 3 ? -1 : W->fi[c][0]; h->sky = 0; return 1; }
        }
        if (t1 >= tmax) return 0;
        int dir;
        if (tx < tz) { t = tx; tx += ax; x += sx; dir = sx > 0 ? DE : DW; } else { t = tz; tz += az; z += sz; dir = sz > 0 ? DS : DN; }
        float y = p.y + d.y * t;
        if (x < 0 || z < 0 || x >= n || z >= n) return 0;
        const Cell *o = &L->c[z * n + x];
        if (y < -.001f && o->dark != 3) { h->t = t; h->p = mad(p, d, t); h->sky = 0; h->face = -1; return 1; }      // the abyss's side
        if (o->kind == SOLID || y > o->h) {
            h->t = t; h->p = mad(p, d, t); h->sky = 0;
            h->face = W->fi[c][o->kind != SOLID || y > HP ? 6 + dir : 2 + dir];
            return 1;
        }
    }
    return 0;
}

static int blocked(v3 p, v3 q) {
    v3 d = sub(q, p);
    float l = len(d);
    Hit h;
    return trace(p, mul(d, 1 / l), l - 0.02f, &h, 1);
}

static inline uint32_t seedof(v3 p) {
    int32_t a = (int32_t)lrintf(p.x * 64), b = (int32_t)lrintf(p.y * 64), c = (int32_t)lrintf(p.z * 64);
    return hash32((uint32_t)a * 73856093u ^ (uint32_t)b * 19349663u ^ (uint32_t)c * 83492791u) | 1;
}

// Light that arrives straight at p with normal n. With n zero: for the air, as SH (sh).
static void direct(v3 p, const v3 *n, float e[4], v3 dt[2], float sh[16], int fine) {
    Rng r = {seedof(p)};
    v3 q0 = n ? mad(p, *n, 0.012f) : p;
    for (int i = 0; i < L->ntorch; i++) {
        const Torch *t = &L->torch[i];
        v3 d = sub(t->p, p);
        float d2 = dot(d, d);
        if (d2 > 144) continue;
        v3 u = mul(d, 1 / sqrtf(d2));
        if (n && dot(u, *n) <= 0) continue;
        int k = fine ? 4 : 2, ok = 0;
        for (int j = 0; j < k; j++) {
            v3 q = add(t->p, V(rndr(&r, -.09f, .09f), rndr(&r, -.07f, .16f), rndr(&r, -.09f, .09f)));
            ok += !blocked(q0, q);
        }
        if (!ok) continue;
        float win = 1 - d2 * d2 / (144.0f * 144.0f);
        // (flatter close by than light is, or the wall behind a fire burns out to white)
        float I = t->power * 3.7f * win * win / (d2 + (t->brazier ? 6.0f : 4.6f)) * ok / k;
        if (n) { float c = I * dot(u, *n); e[0] += c; if (dt) dt[0] = mad(dt[0], u, c); }
        else { sh[0] += I * .5f * u.x; sh[1] += I * .5f * u.y; sh[2] += I * .5f * u.z; sh[3] += I * .25f; }
    }
    for (int i = 0; i < L->ngem; i++) {
        v3 d = sub(L->gem[i].p, p);
        float d2 = dot(d, d);
        if (d2 > 36) continue;
        v3 u = mul(d, 1 / sqrtf(d2));
        if (n && dot(u, *n) <= 0) continue;
        if (blocked(q0, L->gem[i].p)) continue;
        float win = 1 - d2 * d2 / (36.f * 36.f), I = 0.62f * win * win / maxf(d2, 0.12f);
        if (n) e[2] += I * dot(u, *n);
        else { sh[8] += I * .5f * u.x; sh[9] += I * .5f * u.y; sh[10] += I * .5f * u.z; sh[11] += I * .25f; }
    }
    // the sun: up its ray, is there an opening?
    float c = n ? dot(sun, *n) : 1;
    if (c > 0) {
        // spread over the texel's own patch of wall, so that the edge of a sunny place is smooth
        int k = fine ? 9 : 3, ok = 0;
        v3 e1 = n && fabsf(n->y) < .5f ? V(-n->z, 0, n->x) : V(1, 0, 0), e2 = n && fabsf(n->y) < .5f ? V(0, 1, 0) : V(0, 0, 1);
        for (int j = 0; j < k; j++) {
            v3 d = norm(add(sun, V(rndr(&r, -.008f, .008f), 0, rndr(&r, -.008f, .008f)))), o = q0;
            if (fine) o = add(o, add(mul(e1, (j % 3 - 1) * .021f), mul(e2, (j / 3 - 1) * .021f)));
            Hit h;
            if (trace(o, d, 60, &h, 1) && h.sky) ok++;
        }
        if (ok) {
            float I = 8.5f * ok / k;
            if (n) { e[1] += I * c; if (dt) dt[1] = mad(dt[1], sun, I * c); }
            else { sh[4] += I * .5f * sun.x; sh[5] += I * .5f * sun.y; sh[6] += I * .5f * sun.z; sh[7] += I * .25f; }
        }
    }
    // the sky in the opening
    int cx = cellof(p.x), cz = cellof(p.z);
    for (int z = cz - 3; z <= cz + 3; z++) for (int x = cx - 3; x <= cx + 3; x++) {
        if (!inside(L, x, z) || !L->c[at(L, x, z)].shaft) continue;
        float SHAFT = wellw(&L->c[at(L, x, z)]);
        float hc = L->c[at(L, x, z)].h;
        for (int j = 0; j < 2; j++) {
            v3 q = V((x + .5f) * S + rndr(&r, -.42f, .42f) * SHAFT, hc - 0.02f, (z + .5f) * S + rndr(&r, -.42f, .42f) * SHAFT);
            v3 d = sub(q, p);
            float d2 = dot(d, d);
            v3 u = mul(d, 1 / sqrtf(d2));
            if (u.y <= 0 || (n && dot(u, *n) <= 0) || blocked(q0, q)) continue;
            float I = 0.5f * 11.0f * SHAFT * SHAFT * u.y / (3.14f * maxf(d2, .5f));
            if (n) { float g = I * dot(u, *n); e[1] += g; if (dt) dt[1] = mad(dt[1], u, g); }
            else { sh[4] += I * .5f * u.x; sh[5] += I * .5f * u.y; sh[6] += I * .5f * u.z; sh[7] += I * .25f; }
        }
    }
}

static inline v3 facep(const Face *f, float u, float v) { return mad(mad(f->o, f->u, u * f->w), f->v, v * f->h); }

// points on the very edge are drawn in a little, or they would look into the next wall
static inline v3 inner(const Face *f, float u, float v) {
    float a = 0.03f / f->w, b = 0.03f / f->h;
    return facep(f, clampf(u, a, 1 - a), clampf(v, b, 1 - b));
}

static const float *radat(const Hit *h) {
    static const float dark[4] = {0.01f, 0, 0, 0.01f};
    if (h->face < 0) return dark;
    const Face *f = &W->f[h->face];
    v3 d = sub(h->p, f->o);
    int u = (int)(clampf(dot(d, f->u) / f->w, 0, 1) * (f->cw - 1) + 0.5f), v = (int)(clampf(dot(d, f->v) / f->h, 0, 1) * (f->ch - 1) + 0.5f);
    return rad[f->c0 + v * f->cw + u];
}

#define RAYS 72
static v3 hemi[RAYS];

static void bounce(const Face *f, int i, float out[4], float *dirs) {
    v3 p = mad(inner(f, (float)(i % f->cw) / (f->cw - 1), (float)(i / f->cw) / (f->ch - 1)), f->n, 0.015f);
    // the same rays everywhere, turned by the place: neighbours on two faces agree
    uint32_t sd = seedof(p);
    float a = (sd >> 8) * (6.2831853f / 16777216.0f), ca = cosf(a), sa = sinf(a);
    float s[4] = {0}, dv[6] = {0};
    for (int k = 0; k < RAYS; k++) {
        v3 h = hemi[k];
        float x = h.x * ca - h.y * sa, y = h.x * sa + h.y * ca;
        v3 d = add(add(mul(f->u, x), mul(f->v, y)), mul(f->n, h.z));
        Hit hit;
        if (!trace(p, d, 40, &hit, 0) || hit.sky) continue;
        const float *q = radat(&hit);
        for (int j = 0; j < 4; j++) s[j] += q[j];
        float sn = q[1] + q[3];
        dv[0] += d.x * q[0]; dv[1] += d.y * q[0]; dv[2] += d.z * q[0];
        dv[3] += d.x * sn; dv[4] += d.y * sn; dv[5] += d.z * sn;
    }
    for (int j = 0; j < 4; j++) out[j] = s[j] / RAYS;
    if (dirs) for (int j = 0; j < 6; j++) dirs[j] = dv[j] / RAYS;
}

static atomic_int job;
static int phase, jobs;
static volatile float *prog;
static float progbase, progspan;

static uint8_t enc(float v, float mx, Rng *r) {
    float s = sqrtf(clampf(v / mx, 0, 1)) * 255 + rndf(r);
    return (uint8_t)(s > 255 ? 255 : s);
}

static void do_fine(int i) {
    const Face *f = &W->f[i];
    Rng r = {hash32(i + 1) | 1};
    for (int y = 0; y < f->lh; y++) for (int x = 0; x < f->lw; x++) {
        float u = (float)x / (f->lw - 1), v = (float)y / (f->lh - 1);
        v3 p = inner(f, u, v), dt[2] = {V(0, 0, 0), V(0, 0, 0)};
        float e[4] = {0};
        direct(p, &f->n, e, dt, NULL, 1);
        float cu = u * (f->cw - 1), cv = v * (f->ch - 1);
        int a = mini((int)cu, f->cw - 2), b = mini((int)cv, f->ch - 2);
        cu -= a; cv -= b;
        float w[4] = {(1 - cu) * (1 - cv), cu * (1 - cv), (1 - cu) * cv, cu * cv};
        int k[4] = {f->c0 + b * f->cw + a, f->c0 + b * f->cw + a + 1, f->c0 + (b + 1) * f->cw + a, f->c0 + (b + 1) * f->cw + a + 1};
        for (int j = 0; j < 4; j++) {
            for (int q = 0; q < 4; q++) e[q] += w[j] * (ind[k[j]][q] + ind2[k[j]][q]);
            dt[0] = mad(dt[0], V(idir[k[j]][0], idir[k[j]][1], idir[k[j]][2]), w[j]);
            dt[1] = mad(dt[1], V(idir[k[j]][3], idir[k[j]][4], idir[k[j]][5]), w[j]);
        }
        e[3] += 0; e[1] = maxf(e[1], 0);
        uint8_t *o = W->lm + ((size_t)(f->ly + y) * LMW + f->lx + x) * 4, *g = o + (size_t)W->lmh * LMW * 4;
        o[0] = enc(e[0], 6, &r); o[1] = enc(e[1], 9, &r); o[2] = enc(e[2], 3, &r); o[3] = enc(e[3], 2.5f, &r);
        for (int q = 0; q < 2; q++) {
            float l = len(dt[q]);
            float a1 = l > 1e-6f ? dot(dt[q], f->u) / l : 0, a2 = l > 1e-6f ? dot(dt[q], f->v) / l : 0;
            g[q * 2] = (uint8_t)(clampf(a1 * .5f + .5f, 0, 1) * 255 + .5f);
            g[q * 2 + 1] = (uint8_t)(clampf(a2 * .5f + .5f, 0, 1) * 255 + .5f);
        }
    }
}

static void do_probe(int c) {
    if (L->c[c].kind == SOLID) return;
    static const float hs[3] = {0.35f, 1.5f, 3.3f};
    for (int k = 0; k < 3; k++) {
        v3 p = add(centre(c % L->n, c / L->n), V(0.11f, hs[k], 0.07f));
        float *sh = W->probe[c][k];
        memset(sh, 0, 64);
        direct(p, NULL, NULL, NULL, sh, 0);
        for (int i = 0; i < 96; i++) {                      // a spiral over the sphere
            float y = 1 - (i + .5f) * 2 / 96, r = sqrtf(1 - y * y), a = i * 2.39996f;
            v3 d = V(cosf(a) * r, y, sinf(a) * r);
            Hit h;
            if (!trace(p, d, 40, &h, 0) || h.sky) continue;
            const float *q = radat(&h);
            for (int j = 0; j < 4; j++) {
                float g = q[j] * 4 / 96;
                sh[j * 4] += g * .5f * d.x; sh[j * 4 + 1] += g * .5f * d.y; sh[j * 4 + 2] += g * .5f * d.z; sh[j * 4 + 3] += g * .25f;
            }
        }
    }
}

static void *work(void *arg) {
    (void)arg;
    for (;;) {
        int i = atomic_fetch_add(&job, 1);
        if (i >= jobs) return NULL;
        if (prog && !(i & 31)) *prog = progbase + progspan * i / jobs;
        const Face *f = &W->f[i];
        if (phase == 0) {
            for (int k = 0; k < f->cw * f->ch; k++) {
                float *e = ind[f->c0 + k];
                memset(e, 0, 16);
                v3 p = inner(f, (float)(k % f->cw) / (f->cw - 1), (float)(k / f->cw) / (f->ch - 1));
                direct(p, &f->n, e, NULL, NULL, 0);
            }
        } else if (phase == 1) for (int k = 0; k < f->cw * f->ch; k++) bounce(f, k, ind[f->c0 + k], idir[f->c0 + k]);
        else if (phase == 2) for (int k = 0; k < f->cw * f->ch; k++) bounce(f, k, ind2[f->c0 + k], NULL);
        else if (phase == 3) do_fine(i);
        else do_probe(i);
    }
}

static void run(int ph, int n, int threads, float a, float b) {
    pthread_t t[32];
    phase = ph; jobs = n; progbase = a; progspan = b - a;
    atomic_store(&job, 0);
    for (int i = 1; i < threads; i++) pthread_create(&t[i], NULL, work, NULL);
    work(NULL);
    for (int i = 1; i < threads; i++) pthread_join(t[i], NULL);
}

void world_bake(World *w, int threads, volatile float *progress) {
    W = w; L = w->l; prog = progress;
    sun = norm(SUN);
    int N = L->n * L->n;
    occ = calloc(N, sizeof *occ); nocc = calloc(N, 1);
    for (int i = 0; i < L->nprop; i++) {
        const Prop *p = &L->prop[i];
        if (p->r <= 0) continue;
        float r = p->kind == PK_BRAZIER ? 0.2f : p->kind == PK_SARCO ? 0.75f : p->kind == PK_GUARD || p->kind == PK_HORUS ? .42f : p->r, h = p->kind == PK_BRAZIER ? 1.0f : p->h;
        for (int z = cellof(p->p.z - r); z <= cellof(p->p.z + r); z++) for (int x = cellof(p->p.x - r); x <= cellof(p->p.x + r); x++) {
            int c = z * L->n + x;
            if (nocc[c] < 4) occ[c][nocc[c]++] = (Occ){p->p.x, p->p.z, r, p->p.y, p->p.y + h};
        }
    }
    for (int k = 0; k < RAYS; k++) {                        // cosine weighted
        float u = (k + .5f) / RAYS, a = k * 2.39996f, r = sqrtf(u);
        hemi[k] = V(cosf(a) * r, sinf(a) * r, sqrtf(1 - u));
    }
    npts = 0;
    for (int i = 0; i < w->nf; i++) npts += w->f[i].cw * w->f[i].ch;
    rad = calloc(npts, sizeof *rad); ind = calloc(npts, sizeof *ind); ind2 = calloc(npts, sizeof *ind2); idir = calloc(npts, sizeof *idir);
    // light in; then out again, tinted by nothing but dimmed by the stone
    run(0, w->nf, threads, 0, .1f);
    for (int i = 0; i < npts; i++) {                        // the sun changes over to the bounced kind
        rad[i][0] = ind[i][0] * (ALB + .10f); rad[i][1] = 0; rad[i][2] = ind[i][2] * ALB; rad[i][3] = ind[i][1] * ALB;
    }
    run(1, w->nf, threads, .1f, .25f);
    for (int i = 0; i < npts; i++) for (int j = 0; j < 4; j++) rad[i][j] = ind[i][j] * (j == 0 ? ALB + .10f : ALB);
    run(2, w->nf, threads, .25f, .4f);
    for (int i = 0; i < npts; i++) for (int j = 0; j < 4; j++) {
        // a third time round adds little; it is guessed
        ind2[i][j] *= j == 0 ? 1.7f : 1.5f;
    }
    run(3, w->nf, threads, .4f, .9f);
    // the air sees all of it
    for (int i = 0; i < w->nf; i++) {
        const Face *f = &w->f[i];
        for (int k = 0; k < f->cw * f->ch; k++) {
            int x = (k % f->cw) * (f->lw - 1) / (f->cw - 1), y = (k / f->cw) * (f->lh - 1) / (f->ch - 1);
            const uint8_t *o = w->lm + ((size_t)(f->ly + y) * LMW + f->lx + x) * 4;
            static const float mx[4] = {6, 9, 3, 2.5f};
            float e[4];
            for (int j = 0; j < 4; j++) { float s = o[j] / 255.0f; e[j] = s * s * mx[j]; }
            float *r = rad[f->c0 + k];
            r[0] = e[0] * (ALB + .1f); r[1] = 0; r[2] = e[2] * ALB; r[3] = (e[1] + e[3]) * ALB;
        }
    }
    run(4, N, threads, .9f, 1);
    if (progress) *progress = 1;
    free(rad); free(ind); free(ind2); free(idir); free(occ); free(nocc);
}

void probe_at(const World *w, v3 p, float out[16]) {
    const Level *l = w->l;
    float fx = p.x / S - 0.5f, fz = p.z / S - 0.5f, fy = p.y < 1.5f ? (p.y - 0.35f) / 1.15f : 1 + (p.y - 1.5f) / 1.8f;
    fy = clampf(fy, 0, 1.999f);
    int x0 = (int)floorf(fx), z0 = (int)floorf(fz), y0 = (int)fy;
    float tx = fx - x0, tz = fz - z0, ty = fy - y0, sum = 0;
    memset(out, 0, 64);
    for (int k = 0; k < 4; k++) {
        int x = x0 + (k & 1), z = z0 + (k >> 1);
        if (!open_(l, x, z)) continue;
        // round a corner one does not see: the diagonal counts only if a way leads there
        if ((k == 0 || k == 3 || k == 1 || k == 2) && !sees(l, clampf(p.x, .01f, l->n * S - .01f), clampf(p.z, .01f, l->n * S - .01f), centre(x, z).x, centre(x, z).z)) continue;
        float q = (k & 1 ? tx : 1 - tx) * (k >> 1 ? tz : 1 - tz) + 1e-4f;
        const float (*pr)[16] = (const float (*)[16])w->probe[at(l, x, z)];
        for (int j = 0; j < 16; j++) out[j] += q * lerpf(pr[y0][j], pr[y0 + 1][j], ty);
        sum += q;
    }
    if (sum > 0) for (int j = 0; j < 16; j++) out[j] /= sum;
}
