#include "level.h"
#include "render.h"

Zone Z[NZONE];
Door D[NDOOR];
v3 CORE, STARD;
float CORER;
static float gx, gz, LMK[4];
static int nx, nz;
static uint8_t *hi, *own;                                    // hi: height in 25 cm, 255 a wall; own: whose floor

#define CI(x) ((int)floorf(((x) - gx) * 4))
#define CJ(z) ((int)floorf(((z) - gz) * 4))

int zone_at(float x, float z) {
    int i = CI(x), j = CJ(z);
    if (i < 0 || j < 0 || i >= nx || j >= nz) return -1;
    int o = own[j * nx + i];
    return o == 255 ? -1 : o;
}
float solid(float x, float z) {
    int i = CI(x), j = CJ(z);
    if (i < 0 || j < 0 || i >= nx || j >= nz) return 99;
    int h = hi[j * nx + i];
    return h == 255 ? 99 : h * .25f;
}
int inside(v3 p) {
    if (p.y < 0) return 1;
    float h = solid(p.x, p.z);
    if (p.y < h) return 1;
    int z = zone_at(p.x, p.z);
    return z < 0 || p.y > Z[z].h;
}

float ray(v3 o, v3 d, float max, v3 *n) {
    // cell by cell; between two walls also the floor, the roof and the tops of things
    int i = CI(o.x), j = CJ(o.z), si = d.x > 0 ? 1 : -1, sj = d.z > 0 ? 1 : -1;
    float tx = fabsf(d.x) < 1e-6f ? 1e9f : ((gx + (i + (si > 0)) * .25f) - o.x) / d.x, tz = fabsf(d.z) < 1e-6f ? 1e9f : ((gz + (j + (sj > 0)) * .25f) - o.z) / d.z;
    float dx = fabsf(d.x) < 1e-6f ? 1e9f : .25f / fabsf(d.x), dz = fabsf(d.z) < 1e-6f ? 1e9f : .25f / fabsf(d.z), t = 0;
    v3 side = V(0, 1, 0);
    for (int k = 0; k < 1200; k++) {
        if (i < 0 || j < 0 || i >= nx || j >= nz) break;
        float h = hi[j * nx + i] == 255 ? 99 : hi[j * nx + i] * .25f, roof = own[j * nx + i] == 255 ? 0 : Z[own[j * nx + i]].h;
        float y = o.y + d.y * t, t1 = minf(tx, tz), y1 = o.y + d.y * minf(t1, max);
        if (y < h || y > roof) { if (n) *n = side; return minf(t, max); }       // in at the side
        if (y1 < h) { float q = (h - o.y) / d.y; if (n) *n = V(0, 1, 0); return minf(q, max); }
        if (y1 > roof) { float q = (roof - o.y) / d.y; if (n) *n = V(0, -1, 0); return minf(q, max); }
        if (t1 >= max) break;
        t = t1;
        if (tx < tz) { i += si; tx += dx; side = V(-si, 0, 0); } else { j += sj; tz += dz; side = V(0, 0, -sj); }
    }
    if (n) *n = mul(d, -1);
    return max;
}
int clear_(v3 a, v3 b) {
    v3 d = sub(b, a); float l = len(d);
    return l < .05f || ray(a, mul(d, 1 / l), l, NULL) >= l - .02f;
}

void push_out(v3 *p, float r, float step) {
    for (int pass = 0; pass < 3; pass++) {
        int i0 = CI(p->x - r), i1 = CI(p->x + r), j0 = CJ(p->z - r), j1 = CJ(p->z + r);
        float best = 0; v3 mv = {0};
        for (int j = j0; j <= j1; j++) for (int i = i0; i <= i1; i++) {
            float h = i < 0 || j < 0 || i >= nx || j >= nz || hi[j * nx + i] == 255 ? 99 : hi[j * nx + i] * .25f;
            if (h <= p->y + step) continue;
            float x0 = gx + i * .25f, z0 = gz + j * .25f;
            float cx = clampf(p->x, x0, x0 + .25f), cz = clampf(p->z, z0, z0 + .25f), dx = p->x - cx, dz = p->z - cz, d2 = dx * dx + dz * dz;
            if (d2 >= r * r) continue;
            float d = sqrtf(d2), in = r - d;
            if (d < 1e-4f) { dx = p->x - (x0 + .125f); dz = p->z - (z0 + .125f); d = maxf(sqrtf(dx * dx + dz * dz), 1e-4f); in = r; }
            if (in > best) { best = in; mv = V(dx / d * in, 0, dz / d * in); }
        }
        if (best <= 0) return;
        p->x += mv.x; p->z += mv.z;
    }
}

// ---------------------------------------------------------------- light

void probe_raw(v3 p, float out[16]) {
    int zi = zone_at(p.x, p.z);
    if (zi < 0) {                                            // in a wall: the nearest room
        float best = 1e9f;
        for (int i = 0; i < NZONE; i++) { float dx = maxf(maxf(Z[i].x0 - p.x, p.x - Z[i].x1), 0), dz = maxf(maxf(Z[i].z0 - p.z, p.z - Z[i].z1), 0), d = dx + dz; if (d < best) { best = d; zi = i; } }
    }
    const Zone *z = &Z[zi];
    float x = clampf((p.x - z->x0) / (z->x1 - z->x0) * z->nx - .5f, 0, z->nx - 1.001f), w = clampf((p.z - z->z0) / (z->z1 - z->z0) * z->nz - .5f, 0, z->nz - 1.001f), y = 0;
    if (z->nx < 2) x = 0;
    if (z->nz < 2) w = 0;
    for (int i = 0; i < z->ny - 1; i++) if (p.y > z->ys[i]) y = i + clampf((p.y - z->ys[i]) / (z->ys[i + 1] - z->ys[i]), 0, .999f);
    int i = (int)x, j = (int)w, k = (int)y;
    x -= i; w -= j; y -= k;
    memset(out, 0, 64);
    for (int c = 0; c < 8; c++) {
        float q = (c & 1 ? x : 1 - x) * (c & 2 ? w : 1 - w) * (c & 4 ? y : 1 - y);
        if (q < 1e-4f) continue;
        const float *s = z->probe + (((k + (c >> 2)) * z->nz + mini(j + (c >> 1 & 1), z->nz - 1)) * z->nx + mini(i + (c & 1), z->nx - 1)) * 16;
        for (int e = 0; e < 16; e++) out[e] += s[e] * q;
    }
}
void light_at(v3 p, float rgb[3][4]) {
    float s[16];
    probe_raw(p, s);
    int zi = zone_at(p.x, p.z);
    const Zone *z = &Z[zi < 0 ? 0 : zi];
    for (int c = 0; c < 3; c++) for (int i = 0; i < 4; i++) {
        float v = 0;
        for (int g = 0; g < 4; g++) v += s[g * 4 + i] * z->tint[g][c] * z->k[g];
        rgb[c][i] = v;
    }
}
float lum_at(v3 p, int lampsonly) {
    float s[16];
    probe_raw(p, s);
    int zi = zone_at(p.x, p.z);
    const Zone *z = &Z[zi < 0 ? 0 : zi];
    float v = 0;
    for (int g = 0; g < (lampsonly ? 2 : 4); g++) v += s[g * 4 + 3] * z->k[g] * (z->tint[g][0] * .3f + z->tint[g][1] * .55f + z->tint[g][2] * .15f);
    return v;
}

int lamp_hit(int zi, int i) {
    Lamp *l = &Z[zi].lamp[i];
    if (l->hp <= 0) return 0;
    l->hp -= 1;
    l->flick = 1;
    return l->hp <= 0;
}
int zone_dark(int zi) {
    if (zi < 0) return 0;
    for (int i = 0; i < Z[zi].nlamp; i++) if (Z[zi].lamp[i].hp > 0) return 0;
    return Z[zi].nlamp > 0;
}

void level_step(float dt, float pulse, v3 pl) {
    static Rng r = {77};
    for (int i = 0; i < NZONE; i++) {
        Zone *z = &Z[i];
        float s[2] = {0, 0};
        for (int k = 0; k < z->nlamp; k++) {
            Lamp *l = &z->lamp[k];
            float want = l->hp > 0 ? 1 : 0;
            if (l->flick > 0) { l->flick -= dt * .8f; if (rndf(&r) < .45f) want *= rndf(&r) < .5f ? .15f : 1.2f; }
            else if (l->hp > 0 && pulse > .5f && rndf(&r) < dt * 14) want = .4f;
            l->on += (want - l->on) * minf(1, dt * (want > l->on ? 30 : 18));
            if (l->hp <= 0 && l->flick <= 0) l->on = 0;
            s[l->bank] += l->on;
        }
        for (int b = 0; b < 2; b++) z->k[b] = z->bank[b] ? s[b] / z->bank[b] : 0;
        z->dead = zone_dark(i) ? z->dead + dt : 0;
        float left = z->nlamp ? (s[0] + s[1]) / z->nlamp : 1;
        z->k[3] += ((left < .02f ? .50f : .08f + .5f * (1 - left)) - z->k[3]) * minf(1, dt * 1.6f);
        for (int k = 0; k < z->nwin; k++) {
            Window *w = &z->win[k];
            if (w->breach > 0) { w->breach += dt; w->shut = smooth(4.6f, 5.6f, w->breach); }
        }
    }
    for (int i = 0; i < NDOOR; i++) {
        Door *d = &D[i];
        float dx = pl.x - d->x, dz = pl.z - d->z;
        int want = !d->locked && dx * dx + dz * dz < 4.2f * 4.2f;
        d->open = clampf(d->open + (want ? dt * 1.9f : -dt * 1.6f), 0, 1);
        // shut, it is a wall to everybody
        int h = d->open > .55f ? 0 : 12;
        for (int k = -6; k < 6; k++) for (int s = -1; s < 1; s++) {
            int a = CI(d->alongx ? d->x + (k + .5f) * .25f : d->x + (s + .5f) * .25f), b = CJ(d->alongx ? d->z + (s + .5f) * .25f : d->z + (k + .5f) * .25f);
            hi[b * nx + a] = (uint8_t)h;
        }
    }
}
void level_reset(void) {
    for (int i = 0; i < NZONE; i++) {
        Zone *z = &Z[i];
        z->bank[0] = z->bank[1] = 0;
        for (int k = 0; k < z->nlamp; k++) { z->lamp[k].hp = 2; z->lamp[k].on = 1; z->lamp[k].flick = 0; z->bank[z->lamp[k].bank]++; }
        for (int k = 0; k < z->nwin; k++) { z->win[k].hp = 5; z->win[k].crack = z->win[k].breach = z->win[k].shut = 0; }
        z->k[0] = z->k[1] = 1; z->k[2] = 1; z->k[3] = .1f; z->dead = 0;
    }
    for (int i = 0; i < NDOOR; i++) { D[i].open = 0; D[i].locked = 1; }
}

// ---------------------------------------------------------------- ways

#define FAR_ 30000
void flow_to(int zi, v3 p) {
    Zone *z = &Z[zi];
    static int q[8192];
    int a = 0, b = 0, n = z->wx * z->wz;
    for (int i = 0; i < n; i++) z->flow[i] = FAR_;
    int i = clampf((p.x - z->x0) * 2, 0, z->wx - 1), j = clampf((p.z - z->z0) * 2, 0, z->wz - 1), at = j * z->wx + i;
    for (int r = 0; r < 6 && !z->walk[at]; r++) for (int y = -r; y <= r; y++) for (int x = -r; x <= r; x++) {
        int u = i + x, v = j + y;
        if (u >= 0 && v >= 0 && u < z->wx && v < z->wz && z->walk[v * z->wx + u]) at = v * z->wx + u;
    }
    z->flow[at] = 0; q[b++] = at;
    while (a < b) {
        int c = q[a++], x = c % z->wx, y = c / z->wx;
        for (int d = 0; d < 4; d++) {
            int u = x + (d == 0) - (d == 1), v = y + (d == 2) - (d == 3), o = v * z->wx + u;
            if (u < 0 || v < 0 || u >= z->wx || v >= z->wz || !z->walk[o] || z->flow[o] != FAR_ || b >= 8192) continue;
            z->flow[o] = z->flow[c] + 1; q[b++] = o;
        }
    }
}
v3 flow_dir(int zi, v3 p) {
    const Zone *z = &Z[zi];
    int i = clampf((p.x - z->x0) * 2, 0, z->wx - 1), j = clampf((p.z - z->z0) * 2, 0, z->wz - 1);
    int best = z->flow[j * z->wx + i]; v3 d = {0};
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
        int u = i + x, v = j + y;
        if (u < 0 || v < 0 || u >= z->wx || v >= z->wz) continue;
        if (x && y && (z->flow[j * z->wx + u] == FAR_ || z->flow[v * z->wx + i] == FAR_)) continue;
        int f = z->flow[v * z->wx + u];
        if (f < best) { best = f; d = V(z->x0 + (u + .5f) * .5f - p.x, 0, z->z0 + (v + .5f) * .5f - p.z); }
    }
    return len(d) > .01f ? norm(d) : V(0, 0, 0);
}

// ---------------------------------------------------------------- from the pack

int level_load(void) {
    const uint8_t *g = pak_find("grid", NULL, NULL, NULL, NULL);
    const float *f = pak_find("plan", NULL, NULL, NULL, NULL);
    if (!g || !f) return -1;
    memcpy(&gx, g, 4); memcpy(&gz, g + 4, 4); memcpy(&nx, g + 8, 4); memcpy(&nz, g + 12, 4);
    hi = malloc(nx * nz); own = malloc(nx * nz);
    memcpy(hi, g + 16, nx * nz); memcpy(own, g + 16 + nx * nz, nx * nz);
#define F() (*f++)
#define V3() ({ v3 q_; q_.x = F(); q_.y = F(); q_.z = F(); q_; })
    if ((int)F() != NZONE) return -1;
    for (int i = 0; i < NZONE; i++) {
        Zone *z = &Z[i];
        z->x0 = F(); z->z0 = F(); z->x1 = F(); z->z1 = F(); z->h = F(); z->room = (int)F();
        z->at = V3(); z->nx = (int)F(); z->ny = (int)F(); z->nz = (int)F();
        for (int k = 0; k < 4; k++) z->ys[k] = F();
        for (int k = 0; k < 12; k++) z->tint[k / 3][k % 3] = F();
        z->nrect = (int)F(); for (int k = 0; k < z->nrect; k++) for (int e = 0; e < 4; e++) z->rect[k][e] = F();
        z->nlamp = (int)F(); for (int k = 0; k < z->nlamp; k++) { Lamp *l = &z->lamp[k]; l->p = V3(); l->hx = F(); l->hz = F(); l->bank = (int)F(); }
        z->nwin = (int)F(); for (int k = 0; k < z->nwin; k++) { Window *w = &z->win[k]; w->mid = V(0, 0, 0); for (int e = 0; e < 4; e++) { w->c[e] = V3(); w->mid = mad(w->mid, w->c[e], .25f); } w->n = V3(); }
        z->nred = (int)F(); for (int k = 0; k < z->nred; k++) { z->red[k].p = V3(); z->red[k].n = V3(); }
        z->nspawn = (int)F(); for (int k = 0; k < z->nspawn; k++) { z->spawn[k].p = V3(); z->spawn[k].ground = (int)F(); }
        z->ncell = (int)F(); for (int k = 0; k < z->ncell; k++) { z->cell[k][0] = F(); z->cell[k][1] = F(); }
        char b[32];
        snprintf(b, sizeof b, "probe%d", i);
        z->probe = pak_find(b, NULL, NULL, NULL, NULL);
        z->wx = (int)((z->x1 - z->x0) * 2 + .5f); z->wz = (int)((z->z1 - z->z0) * 2 + .5f);
        z->walk = calloc(z->wx * z->wz, 1); z->flow = calloc(z->wx * z->wz, 2);
        for (int v = 0; v < z->wz; v++) for (int u = 0; u < z->wx; u++) {
            int ok = 1; float x = z->x0 + (u + .5f) * .5f, w = z->z0 + (v + .5f) * .5f;
            for (int e = 0; e < 9 && ok; e++) { float qx = x + (e % 3 - 1) * .5f, qz = w + (e / 3 - 1) * .5f; if (solid(qx, qz) > .1f || zone_at(qx, qz) != i) ok = 0; }
            z->walk[v * z->wx + u] = ok;
        }
    }
    if ((int)F() != NDOOR) return -1;
    for (int i = 0; i < NDOOR; i++) {
        Door *d = &D[i];
        d->x = F(); d->z = F(); d->alongx = (int)F(); d->za = (int)F(); d->zb = (int)F();
        // the wall beside the door, where the way is a little wider than it
        for (int k = -9; k < 9; k++) for (int s = -1; s < 1; s++) if (k < -6 || k >= 6) {
            int a = CI(d->alongx ? d->x + (k + .5f) * .25f : d->x + (s + .5f) * .25f), b = CJ(d->alongx ? d->z + (s + .5f) * .25f : d->z + (k + .5f) * .25f);
            int o = own[b * nx + a];
            if (o != 255 && !Z[o].room) hi[b * nx + a] = 255;
        }
    }
    CORE = V3(); CORER = F(); STARD = V3();
    for (int i = 0; i < 4; i++) LMK[i] = F();
    for (int i = 0; i < NZONE; i++) if (!Z[i].probe) return -1;
    level_reset();
    return 0;
}
