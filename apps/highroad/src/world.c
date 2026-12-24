#include "world.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zstd.h>

const float BANK_AT[BANKS] = {7.35f, 8.2f, 9.2f, 10.4f, 12.2f, 14.6f, 17.6f, 21.2f, 25.4f};      // common.py's OFFS

void *world_entry(World *w, const char *name, Entry *e) {
    for (int i = 0; i < w->n_entries; i++) {
        if (strncmp(w->entries[i].name, name, 24)) continue;
        *e = w->entries[i];
        void *p = malloc(e->size);
        size_t r = ZSTD_decompress(p, e->size, w->file + e->offset, e->packed);
        if (ZSTD_isError(r) || r != e->size) {
            fprintf(stderr, "drive: %s is damaged\n", name);
            exit(2);
        }
        return p;
    }
    fprintf(stderr, "drive: no %s in the asset file\n", name);
    exit(2);
}

static int by_square(const void *a, const void *b) {
    const Plant *p = a, *q = b;
    int i = (int)(p->y / 96) * 32 + (int)(p->x / 96), j = (int)(q->y / 96) * 32 + (int)(q->x / 96);
    return i - j;
}

int world_open(World *w, const char *path) {
    memset(w, 0, sizeof *w);
    FILE *f = fopen(path, "rb");
    if (!f) {
        perror(path);
        return -1;
    }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    rewind(f);
    w->file = malloc(n);
    if (fread(w->file, 1, n, f) != (size_t)n || memcmp(w->file, "DPAK", 4)) {
        fprintf(stderr, "%s: not an asset file\n", path);
        fclose(f);
        return -1;
    }
    fclose(f);
    w->n_entries = *(uint32_t *)(w->file + 4);
    w->entries = (Entry *)(w->file + 8);
    Entry e;
    float *m = world_entry(w, "meta", &e);
    w->hn = (int)m[0]; w->cell = m[1]; w->wn = (int)m[2]; w->wcell = m[3]; w->wo = m[4];
    w->half = m[5]; w->ds = m[6]; w->n = (int)m[7];
    w->sun_el = m[8]; w->sun_az = m[9]; w->range = m[10]; w->frange = m[11];
    memcpy(w->sun, m + 12, 12); memcpy(w->sky, m + 15, 12); memcpy(w->fog, m + 18, 12); memcpy(w->fogs, m + 21, 12);
    w->gallery = (int)m[24]; w->gallery_n = (int)m[25]; w->gallery_side = (int)m[26];
    for (int i = 0; i < 8; i++) w->gates[i] = (int)m[28 + i];
    free(m);
    w->dir[0] = cosf(w->sun_el) * cosf(w->sun_az);
    w->dir[1] = cosf(w->sun_el) * sinf(w->sun_az);
    w->dir[2] = sinf(w->sun_el);
    uint16_t *h = world_entry(w, "height", &e);
    w->h = malloc(sizeof(float) * w->hn * w->hn);
    for (int i = 0; i < w->hn * w->hn; i++) w->h[i] = h[i] * (640.0f / 65535) - 40;
    free(h);
    w->wide = world_entry(w, "wideh", &e);
    w->t = world_entry(w, "track", &e);
    w->bank = world_entry(w, "banks", &e);
    w->plants = world_entry(w, "plants", &e);
    w->n_plants = e.size / sizeof(Plant);
    qsort(w->plants, w->n_plants, sizeof(Plant), by_square);
    for (int i = 0, k = 0; k <= 1024; k++) {
        while (i < w->n_plants && (int)(w->plants[i].y / 96) * 32 + (int)(w->plants[i].x / 96) < k) i++;
        w->plant_first[k] = i;
    }
    w->tufts = world_entry(w, "tufts", &e);
    w->n_tufts = e.size / sizeof(Tuft);
    uint8_t *l = world_entry(w, "light", &e);
    w->light_n = e.w / 2;
    w->light = malloc(2 * w->light_n * w->light_n);
    memcpy(w->light, l + 2 * e.w * e.h, 2 * w->light_n * w->light_n);    // its second level
    free(l);
    return 0;
}

float land_z(const World *w, float x, float y) {
    float fx = clampf(x / w->cell, 0, w->hn - 1.001f), fy = clampf(y / w->cell, 0, w->hn - 1.001f);
    int j = (int)fx, i = (int)fy;
    const float *p = w->h + i * w->hn + j, *q = p + w->hn;
    fx -= j; fy -= i;
    return (p[0] * (1 - fx) + p[1] * fx) * (1 - fy) + (q[0] * (1 - fx) + q[1] * fx) * fy;
}

static int nearest(const World *w, float x, float y, int hint) {
    int best = 0;
    float bd = 1e30f;
    if (hint >= 0) {
        for (int k = -12; k <= 12; k++) {
            int i = (hint + k + w->n) % w->n;
            float dx = w->t[i].x - x, dy = w->t[i].y - y, d = dx * dx + dy * dy;
            if (d < bd) bd = d, best = i;
        }
        if (bd < 60 * 60) return best;
    }
    for (int i = 0; i < w->n; i += 4) {
        float dx = w->t[i].x - x, dy = w->t[i].y - y, d = dx * dx + dy * dy;
        if (d < bd) bd = d, best = i;
    }
    return best;
}

void ground_at(const World *w, float x, float y, int hint, Ground *g) {
    int i = nearest(w, x, y, hint);
    for (int k = 0; k < 6; k++) {                   // onto the very nearest
        const Track *a = &w->t[(i + 1) % w->n], *b = &w->t[(i + w->n - 1) % w->n], *c = &w->t[i];
        float da = hypotf(a->x - x, a->y - y), db = hypotf(b->x - x, b->y - y), dc = hypotf(c->x - x, c->y - y);
        if (da < dc && da <= db) i = (i + 1) % w->n;
        else if (db < dc) i = (i + w->n - 1) % w->n;
        else break;
    }
    const Track *t = &w->t[i];
    float c = cosf(t->head), s = sinf(t->head), dx = x - t->x, dy = y - t->y;
    float along = dx * c + dy * s, o = -dx * s + dy * c;
    // the middle line bends within a sample
    o -= 0.5f * t->curv * along * along;
    const Track *u = &w->t[along >= 0 ? (i + 1) % w->n : (i + w->n - 1) % w->n];
    float f = clampf(fabsf(along) / w->ds, 0, 1);
    float mid = mixf(t->z, u->z, f), bank = mixf(t->bank, u->bank, f);
    float grade = (w->t[(i + 1) % w->n].z - w->t[(i + w->n - 1) % w->n].z) / (2 * w->ds);
    g->i = i;
    g->s = i * w->ds + along;
    g->o = o;
    float a = fabsf(o), k = smooth(w->half + 0.5f, w->half + 3.4f, a);
    float road = mid + o * sinf(bank) - 0.10f * smooth(w->half, w->half + 1.4f, a);
    g->surface = a < w->half ? ASPHALT : a < w->half + 1.3f ? SHOULDER : GRASS;
    float rx = grade * c - bank * s, ry = grade * s + bank * c;
    if (k <= 0) {
        g->z = road; g->nx = rx; g->ny = ry;
        return;
    }
    float z, lx, ly;
    if (a < BANK_AT[BANKS - 1]) {                   // the slope beside the road, between two samples
        const float *p = w->bank[i][o < 0], *q = w->bank[along >= 0 ? (i + 1) % w->n : (i + w->n - 1) % w->n][o < 0];
        int b = 0;
        while (b < BANKS - 2 && a > BANK_AT[b + 1]) b++;
        float t2 = clampf((a - BANK_AT[b]) / (BANK_AT[b + 1] - BANK_AT[b]), 0, 1);
        float z0 = mixf(p[b], q[b], f), z1 = mixf(p[b + 1], q[b + 1], f);
        z = mixf(z0, z1, t2);
        float across = (z1 - z0) / (BANK_AT[b + 1] - BANK_AT[b]) * (o < 0 ? -1 : 1);
        float len = (mixf(q[b], q[b + 1], t2) - mixf(p[b], p[b + 1], t2)) / w->ds * (along >= 0 ? 1 : -1);
        lx = len * c - across * s; ly = len * s + across * c;
    } else {
        z = land_z(w, x, y);
        lx = (land_z(w, x + 1, y) - land_z(w, x - 1, y)) * 0.5f; ly = (land_z(w, x, y + 1) - land_z(w, x, y - 1)) * 0.5f;
    }
    g->z = mixf(road, z, k); g->nx = mixf(rx, lx, k); g->ny = mixf(ry, ly, k);
}

void light_at(const World *w, float x, float y, float *sun, float *sky) {
    int n = w->light_n;
    float p = 3072.0f / n;
    int j = (int)clampf(x / p, 0, n - 1), i = (int)clampf(y / p, 0, n - 1);
    const uint8_t *l = w->light + 2 * (i * n + j);
    float r = l[0] / 255.0f;
    *sun = fminf(r * r / w->dir[2], 1);
    *sky = l[1] / 255.0f;
}
