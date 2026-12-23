// Letters, signs, the map, and the little that lies over the picture.
#include "game.h"

typedef struct { uint16_t x, y, w, h; int16_t ox, oy, adv, pad; } Glyph;
typedef struct { char name[12]; uint16_t x, y, w, h; } Icon;
static const Glyph *font;
static const Icon *icons;
static int nicon, t_map = -1, set_map = -1;
static const uint8_t *atlas;
static const float SIZE[2] = {34, 84};

void ui_load(void) {
    size_t sz;
    font = pak_find("font", NULL, NULL, NULL, NULL);
    icons = pak_find("icons", NULL, NULL, NULL, &sz);
    nicon = (int)(sz / sizeof(Icon));
    int t = r_tex("ui");
    set_ui = r_set(t, -1, -1, -1);
    atlas = pak_find("ui", NULL, NULL, NULL, NULL);
}

static void quad(int set, float x0, float y0, float x1, float y1, float u0, float v0, float u1, float v1, const float c[4]) {
    UiVtx *v = r_ui(1, set);
    if (!v) return;
    uint8_t k[4];
    for (int i = 0; i < 4; i++) k[i] = (uint8_t)(clampf(c[i], 0, 1) * 255 + .5f);
    float p[4][4] = {{x0, y0, u0, v0}, {x1, y0, u1, v0}, {x1, y1, u1, v1}, {x0, y1, u0, v1}};
    for (int i = 0; i < 4; i++) { memcpy(&v[i], p[i], 16); memcpy(v[i].c, k, 4); }
}

float ui_width(const char *s, int big, float size) {
    float w = 0, k = size / SIZE[big];
    for (; *s; s++) if (*s >= 32 && *s < 127) w += font[big * 95 + *s - 32].adv * k;
    return w;
}
void ui_text(float x, float y, const char *s, int big, float size, const float col[4], int align) {
    float k = size / SIZE[big];
    if (align) x -= ui_width(s, big, size) / 2;
    for (int pass = 0; pass < 2; pass++) {
        float q = x, o = pass ? 0 : maxf(size * .045f, 1.5f);
        float sh[4] = {0, 0, 0, col[3] * .75f};
        for (const char *p = s; *p; p++) {
            if (*p < 32 || *p > 126) continue;
            const Glyph *g = &font[big * 95 + *p - 32];
            if (*p != 32) quad(set_ui, q + g->ox * k + o, y + g->oy * k + o, q + (g->ox + g->w) * k + o, y + (g->oy + g->h) * k + o, g->x / 1024.f, g->y / 1024.f, (g->x + g->w) / 1024.f, (g->y + g->h) / 1024.f, pass ? col : sh);
            q += g->adv * k;
        }
    }
}
static const Icon *icon(const char *n) {
    for (int i = 0; i < nicon; i++) if (!strncmp(icons[i].name, n, 12)) return &icons[i];
    return &icons[0];
}
void ui_icon(const char *name, float cx, float cy, float h, const float col[4], float rot) {
    const Icon *i = icon(name);
    UiVtx *v = r_ui(1, set_ui);
    if (!v) return;
    float hw = h * i->w / i->h / 2, hh = h / 2, c = cosf(rot), s = sinf(rot);
    float p[4][2] = {{-hw, -hh}, {hw, -hh}, {hw, hh}, {-hw, hh}};
    for (int k = 0; k < 4; k++) {
        v[k].p[0] = cx + p[k][0] * c - p[k][1] * s; v[k].p[1] = cy + p[k][0] * s + p[k][1] * c;
        v[k].uv[0] = (i->x + (k == 1 || k == 2 ? i->w : 0)) / 1024.f; v[k].uv[1] = (i->y + (k >= 2 ? i->h : 0)) / 1024.f;
        for (int q = 0; q < 4; q++) v[k].c[q] = (uint8_t)(clampf(col[q], 0, 1) * 255 + .5f);
    }
}
void ui_rect(float x, float y, float w, float h, const float col[4]) {
    const Icon *i = icon("white");
    float u = (i->x + i->w / 2) / 1024.f, v = (i->y + i->h / 2) / 1024.f;
    quad(set_ui, x, y, x + w, y + h, u, v, u, v, col);
}
void ui_pic(int set, float x, float y, float w, float h, float u0, float v0, float u1, float v1, const float col[4]) { quad(set, x, y, x + w, y + h, u0, v0, u1, v1, col); }

// ---------------------------------------------------------------- the map

#define MP 1024
#define M0 88                       // the plan's margin on the sheet
static float cellpx;

static void stamp(uint8_t *im, const char *name, float cx, float cy, float h, const float rgb[3], float al) {
    const Icon *ic = icon(name);
    h = minf(h, h * 1.15f * ic->h / ic->w);
    float k = ic->h / h, w = h * ic->w / ic->h;
    for (int y = (int)(cy - h / 2); y < cy + h / 2; y++) for (int x = (int)(cx - w / 2); x < cx + w / 2; x++) {
        if (x < 0 || y < 0 || x >= MP || y >= MP) continue;
        // the sign is much larger than its place: take the mean of what falls on a pixel
        int u0 = ic->x + (int)((x - (cx - w / 2)) * k), v0 = ic->y + (int)((y - (cy - h / 2)) * k), u1 = u0 + maxi(1, (int)(k + .5f)), v1 = v0 + maxi(1, (int)(k + .5f));
        float a = 0, l = 0; int n = 0;
        for (int v = v0; v < v1; v++) for (int u = u0; u < u1; u++) {
            if (u < ic->x || v < ic->y || u >= ic->x + ic->w || v >= ic->y + ic->h) { n++; continue; }
            const uint8_t *q = atlas + (v * 1024 + u) * 4;
            a += q[3]; l += q[0] * q[3] / 255.f; n++;
        }
        if (!n || a <= 0) continue;
        l /= a; a /= n * 255.f;
        a *= al;
        uint8_t *o = im + (y * MP + x) * 4;
        for (int c = 0; c < 3; c++) o[c] = (uint8_t)(o[c] * (1 - a) + 255 * rgb[c] * l * a);
    }
}

void ui_map_make(const Level *l) {
    static uint8_t im[MP * MP * 4];
    memcpy(im, pak_find("papyrus", NULL, NULL, NULL, NULL), sizeof im);
    cellpx = (MP - 2 * M0) / (float)l->n;
    static const float REG[5][3] = {{1, .82f, .32f}, {.45f, .60f, .95f}, {.98f, .50f, .36f}, {.42f, .85f, .55f}, {.80f, .74f, .66f}};
    Rng r = {l->seed | 1};
    static float wx[65][65], wy[65][65];
    for (int j = 0; j < 65; j++) for (int i = 0; i < 65; i++) { wx[j][i] = rndr(&r, -1, 1); wy[j][i] = rndr(&r, -1, 1); }
#define SMP(t, x, y, k) ({ float a_ = (x) / (k), b_ = (y) / (k); int i_ = (int)a_ & 63, j_ = (int)b_ & 63; a_ -= (int)a_; b_ -= (int)b_; \
        lerpf(lerpf(t[j_][i_], t[j_][i_ + 1], a_), lerpf(t[j_ + 1][i_], t[j_ + 1][i_ + 1], a_), b_); })
#define SOL(px, py) ({ int a1 = (int)floorf(((px) - M0) / cellpx), b1 = (int)floorf(((py) - M0) / cellpx); a1 < 0 || b1 < 0 || a1 >= l->n || b1 >= l->n ? -1 : l->c[b1 * l->n + a1].kind == SOLID; })
    for (int y = 0; y < MP; y++) for (int x = 0; x < MP; x++) {
        float px = x + SMP(wx, x, y, 23.f) * 1.6f + SMP(wx, x, y, 7.f) * .8f, py = y + SMP(wy, x, y, 23.f) * 1.6f + SMP(wy, x, y, 7.f) * .8f;
        int s = SOL(px, py);
        if (s < 0) continue;
        uint8_t *o = im + (y * MP + x) * 4;
        float worn = .5f + .5f * SMP(wx, x + 300, y + 77, 61.f), fade = .74f + .26f * smooth(.10f, .45f, worn);
        int cx = (int)((px - M0) / cellpx), cy = (int)((py - M0) / cellpx);
        const Cell *c = &l->c[mini(cy, l->n - 1) * l->n + mini(cx, l->n - 1)];
        float m[3] = {1, 1, 1};
        if (s) {                                             // walls: brown wash, with strokes
            float st = ((x + y) % 9 < 2) ? .86f : 1;
            m[0] = .60f * st; m[1] = .47f * st; m[2] = .36f * st;
        } else {
            float q = c->kind == ROOM ? .62f : .26f;
            for (int k = 0; k < 3; k++) m[k] = lerpf(1.08f, REG[c->style][k] * 1.1f, q);
        }
        if (!s && c->dark == 3) { m[0] = .20f; m[1] = .26f; m[2] = .34f; }       // the abyss
        int e = 0;
        for (int k = 0; k < 4; k++) if (SOL(px + DX[k] * 2.6f, py + DZ[k] * 2.6f) == !s) e = 1;
        if (e) { m[0] = .30f; m[1] = .20f; m[2] = .13f; }
        for (int k = 0; k < 3; k++) o[k] = (uint8_t)clampf(o[k] * lerpf(1, m[k], fade), 0, 255);
    }
    static const char *RI[R_TYPES] = {"sarco", "cat", "obelisk", "pool", "treasure", "column", "jackal", "guard", "forest", "abyss", "tree"};
    static const float ink[3] = {.62f, .20f, .10f}, sun[3] = {.95f, .66f, .10f}, fire[3] = {.80f, .26f, .06f}, blue[3] = {.10f, .30f, .60f}, foot[3] = {.24f, .15f, .10f};
#define PX(v) (M0 + (v) * cellpx)
    for (int i = 0; i < l->nroom; i++) {
        const Room *q = &l->room[i];
        const float *k = q->type == R_POOL ? blue : ink;
        stamp(im, RI[q->type], PX(q->x + q->w * .5f), PX(q->z + q->d * .5f), cellpx * (mini(q->w, q->d) > 3 ? 3.4f : 2.3f), k, .92f);
    }
    for (int i = 0; i < l->n * l->n; i++) if (l->c[i].shaft && l->c[i].kind == HALL) stamp(im, "sun", PX(i % l->n + .5f), PX(i / l->n + .5f), cellpx * .80f, sun, 1);
    for (int i = 0; i < l->ntorch; i++) if (!l->torch[i].brazier) stamp(im, "fire", PX(l->torch[i].p.x / S), PX(l->torch[i].p.z / S), cellpx * .72f, fire, .9f);
    stamp(im, "foot", PX(l->sx + .5f), PX(l->sz + .5f), cellpx * 1.0f, foot, 1);
    stamp(im, "sun", MP - 48, 50, 54, sun, .95f);            // where the sunbeams come from
    r_set_free(set_map);
    r_tex_free(t_map);
    t_map = r_tex_new(MP, MP, 1, im, 0);
    set_map = r_set(t_map, -1, -1, -1);
}

#define MAPS 690.f                  // the open map on the screen
static float mapx(void) { return -MAPS - 30 + (MAPS + 48) * G.mapt; }
int ui_map_hit(float x, float y, float *u, float *v) {
    float a = (x - mapx()) / MAPS, b = (y - 30) / MAPS;
    if (a < 0 || b < 0 || a > 1 || b > 1) return 0;
    *u = (a * MP - M0) / cellpx; *v = (b * MP - M0) / cellpx;
    return 1;
}

static void map(void) {
    if (G.mapt < .02f) return;
    const Level *l = G.l;
    float x = mapx(), y = 30, k = MAPS / MP, a = 1;
    float w[4] = {1, 1, 1, a};
    ui_pic(set_map, x, y, MAPS, MAPS, 0, 0, 1, 1, w);
#define SX(c) (x + (M0 + (c) * cellpx) * k)
#define SY(c) (y + (M0 + (c) * cellpx) * k)
    float q = maxf(cellpx * k * 1.15f, 21);
    for (int i = 0; i < l->ngem; i++) {
        const Gem *g = &l->gem[i];
        const float *c = GEMCOL[g->kind];
        float cx = SX(g->p.x / S), cy = SY(g->p.z / S);
        if (g->got) { float d[4] = {.25f, .16f, .10f, .55f}; ui_icon("gem", cx, cy, q * .8f, d, 0); }
        else {
            float o[4] = {.12f, .06f, .03f, .9f}, col[4] = {c[0], c[1], c[2], 1}, p = 1 + .07f * sinf(G.time * 3 + i);
            ui_icon("gem", cx, cy, q * 1.26f * p, o, 0);
            ui_icon("gem", cx, cy, q * p, col, 0);
        }
    }
    for (int i = 0; i < G.npin; i++) {                       // your own marks: a red cross
        float c[4] = {.75f, .06f, .03f, 1}, o[4] = {1, .95f, .85f, .9f}, px = SX(G.pin[i].x), py = SY(G.pin[i].y);
        for (int s = 0; s < 2; s++) { ui_icon("white", px, py, 7, s ? c : o, 0); }
        UiVtx *v;
        for (int s = -1; s <= 1; s += 2) if ((v = r_ui(1, set_ui))) {
            const Icon *ic = icon("white");
            float L = 11, T = 2.6f, dx = .7071f, dy = .7071f * s, U = (ic->x + 8) / 1024.f, W = (ic->y + 8) / 1024.f;
            float p[4][2] = {{px - dx * L - dy * T, py - dy * L + dx * T}, {px + dx * L - dy * T, py + dy * L + dx * T}, {px + dx * L + dy * T, py + dy * L - dx * T}, {px - dx * L + dy * T, py - dy * L - dx * T}};
            for (int j = 0; j < 4; j++) { v[j].p[0] = p[j][0]; v[j].p[1] = p[j][1]; v[j].uv[0] = U; v[j].uv[1] = W; v[j].c[0] = 190; v[j].c[1] = 16; v[j].c[2] = 8; v[j].c[3] = 255; }
        }
    }
    if (G.revealt > 0) {                                     // the eye's gift
        float al = clampf(G.revealt, 0, 1) * (.75f + .25f * sinf(G.time * 9)), c[4] = {1, .16f, .05f, al}, g[4] = {1, .55f, .1f, al * .8f}, px = SX(G.p.x / S), py = SY(G.p.z / S);
        float pu = fmodf(G.time * 1.2f, 1), rg[4] = {1, .2f, .05f, al * (1 - pu)};
        ui_icon("ring", px, py, 30 + 90 * pu, rg, 0);
        ui_icon("glow", px, py, 84, g, 0);
        ui_icon("arrow", px, py, 34, c, G.yaw);
    }
}

// ---------------------------------------------------------------- over the picture

static int vol; static float volt;
void ui_volume(int p) { vol = p; volt = p < 0 ? 0 : G.time + 1.3f; }

void ui_hud(void) {
    float in = clampf(G.time - 1.2f, 0, 1);
    float white[4] = {1, 1, 1, .92f * in}, dark[4] = {0, 0, 0, .38f * in};
    map();
    // the map's corner, pause
    float gold[4] = {1, .84f, .52f, .95f * in};
    ui_icon("disc", 62, 56, 84, dark, 0);
    ui_icon("map", 62, 56, 74, gold, 0);
    if (G.state == ST_PLAY || G.state == ST_FALL) {
        float p[4] = {1, 1, 1, .55f * in};
        ui_icon("disc", SW - 44, 44, 56, dark, 0);
        ui_rect(SW - 53, 33, 6, 22, p); ui_rect(SW - 41, 33, 6, 22, p);
    }
    // life
    for (int i = 0; i < 5; i++) {
        int on = i < G.hearts;
        float c[4] = {on ? 1.f : .1f, on ? .30f : .08f, on ? .22f : .07f, (on ? 1 : .55f) * in}, x = SW - 112 - i * 38;
        float h = 48 + (i == G.hearts && G.hurt > 0 ? 22 * G.hurt : 0) + (on && G.hearts == 1 ? 5 * sinf(G.time * 7) : 0);
        float o[4] = {0, 0, 0, .55f * in};
        ui_icon("ankh", x + 2, 46, h, o, 0);
        ui_icon("ankh", x, 44, h, c, 0);
    }
    // diamonds
    int n = G.l->ngem;
    float x0 = SW / 2 - (n - 1) * 21;
    if (G.mapt > .3f) x0 = SW - 330 - (n - 1) * 42;
    for (int i = 0, k = 0; i < n; i++) {
        const Gem *g = &G.l->gem[i];
        const float *c = GEMCOL[g->kind];
        float o[4] = {0, 0, 0, .55f * in}, col[4] = {c[0], c[1], c[2], in}, em[4] = {.32f, .30f, .28f, .65f * in};
        ui_icon("gem", x0 + k * 42, 42, 42, o, 0);
        ui_icon("gem", x0 + k * 42, 42, 36, g->got ? col : em, 0);
        k++;
    }
    if (G.time < volt) {
        float a = clampf((volt - G.time) * 3, 0, 1), b[4] = {0, 0, 0, .5f * a}, c[4] = {1, .84f, .52f, .9f * a};
        ui_rect(SW / 2 - 164, SH - 46, 328, 18, b);
        ui_rect(SW / 2 - 160, SH - 42, 3.2f * vol, 10, c);
    }
    // a word in the middle
    if (G.msgt > 0) {
        float a = clampf(G.msgt * 4, 0, 1), k = 1 + .15f * clampf(G.msgt - .55f, 0, .3f), c[4] = {1, .86f, .50f, a}, cx = G.mapt > .5f ? 1020 : SW / 2;
        if (G.msgk) {
            float r[4] = {1, .42f, .16f, a}, b = sinf(G.time * 14) * 9;
            ui_icon("arrow", cx, SH / 2 - 60 + (G.msgk == 1 ? b : -b), 150 * k, r, G.msgk == 1 ? 3.14159f : 0);
            ui_text(cx, SH / 2 + 95, G.msg, 1, 66, c, 1);
        } else {
            float size = strlen(G.msg) > 20 ? 34 : 48;
            ui_text(cx, SH * .27f, G.msg, size > 40, size, c, 1);
        }
    }
    // the first steps: where the thumbs go
    if (G.l->number == 1 && G.time < 9.5f && G.time > 2.0f && G.state == ST_PLAY) {
        float a = smooth(2, 2.6f, G.time) * smooth(9.5f, 8.7f, G.time) * .8f, c[4] = {1, 1, 1, a * .8f}, t = G.time * 2.2f, y = 560;
        float pr = 96 + 12 * sinf(t * 1.4f);
        ui_icon("ring", 210, y, pr + 70, c, 0);
        ui_icon("disc", 210, y, pr, c, 0);
        ui_text(210, y + 142, "HOLD: WALK", 0, 34, c, 1);
        float ph = fmodf(G.time, 4.5f);
        float dx = ph < 1.5f ? 90 * sinf(ph * 4.2f) : 0, dy = ph > 1.5f && ph < 3 ? -130 * smooth(1.6f, 1.9f, ph) : ph >= 3 ? 130 * smooth(3.1f, 3.4f, ph) : 0;
        ui_icon("disc", 1090 + dx, y - 30 + dy, 74, c, 0);
        ui_text(1090, y + 142, ph < 1.5f ? "LOOK" : ph < 3 ? "FLICK UP: JUMP" : "FLICK DOWN: DUCK", 0, 34, c, 1);
        c[3] = a;
        ui_text(150, 70, "MAP", 0, 34, c, 0);
    }
    // the thumb on the left
    if (G.stick && G.state == ST_PLAY) {
        float d[4] = {1, 1, 1, .13f};
        ui_icon("disc", G.sx0, G.sy0, 104, d, 0);
    }
    // what it is worth so far
    if (in > 0) {
        char b[24];
        snprintf(b, sizeof b, "%d", G.score);
        float c[4] = {1, .84f, .52f, .9f * in};
        ui_text(SW - 28 - ui_width(b, 0, 30), 104, b, 0, 30, c, 0);
    }
    (void)white;
}
