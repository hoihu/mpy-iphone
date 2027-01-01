// Letters, signs, the map, and the little that lies over the picture.
#include "game.h"

typedef struct { uint16_t x, y, w, h; int16_t ox, oy, adv, pad; } Glyph;
typedef struct { char name[12]; uint16_t x, y, w, h; } Icon;
static const Glyph *font;
static const Icon *icons;
static int nicon, t_map[2] = {-1, -1}, set_map[2] = {-1, -1}, set_signs;     // the map without and with the secret chamber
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
    set_signs = r_set(r_tex("signs"), -1, -1, -1);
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
void ui_sign(int k, float cx, float cy, float h, const float col[4]) {
    quad(set_signs, cx - h / 2, cy - h / 2, cx + h / 2, cy + h / 2, (k + .01f) / SG_N, .01f, (k + .99f) / SG_N, .99f, col);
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

// Daylight on the map: a sun with rays (a round sign would pass for a coin).
static void daylight(uint8_t *im, float cx, float cy, float h) {
    static const float c[3] = {.96f, .62f, .08f};
    float R = h / 2;
    for (int y = maxi((int)(cy - R), 0); y <= cy + R && y < MP; y++) for (int x = maxi((int)(cx - R), 0); x <= cx + R && x < MP; x++) {
        float dx = x - cx, dy = y - cy, r = sqrtf(dx * dx + dy * dy) / R, t = atan2f(dy, dx) * 8 / 6.2831853f, off = fabsf(t - roundf(t));
        float a = clampf((.48f - r) * R + .5f, 0, 1);
        if (r > .58f && r < 1) a = clampf(((1 - r) * .55f - off) * r * R * .785f + .5f, 0, 1);
        uint8_t *o = im + (y * MP + x) * 4;
        for (int k = 0; k < 3; k++) o[k] = (uint8_t)(o[k] * (1 - a) + 255 * c[k] * a);
    }
}

static void paint(const Level *l, int all) {
    static uint8_t im[MP * MP * 4];
    memcpy(im, pak_find("papyrus", NULL, NULL, NULL, NULL), sizeof im);
    cellpx = (MP - 2 * M0) / (float)l->n;
    static const float REG[5][3] = {{1, .82f, .32f}, {.45f, .60f, .95f}, {.98f, .50f, .36f}, {.42f, .85f, .55f}, {.80f, .74f, .66f}};
    Rng r = {l->seed | 1};
    static float wx[65][65], wy[65][65];
    for (int j = 0; j < 65; j++) for (int i = 0; i < 65; i++) { wx[j][i] = rndr(&r, -1, 1); wy[j][i] = rndr(&r, -1, 1); }
#define SMP(t, x, y, k) ({ float a_ = (x) / (k), b_ = (y) / (k); int i_ = (int)a_ & 63, j_ = (int)b_ & 63; a_ -= (int)a_; b_ -= (int)b_; \
        lerpf(lerpf(t[j_][i_], t[j_][i_ + 1], a_), lerpf(t[j_ + 1][i_], t[j_ + 1][i_ + 1], a_), b_); })
#define SOL(px, py) ({ int a1 = (int)floorf(((px) - M0) / cellpx), b1 = (int)floorf(((py) - M0) / cellpx); a1 < 0 || b1 < 0 || a1 >= l->n || b1 >= l->n ? -1 : l->c[b1 * l->n + a1].kind == SOLID || (!all && l->c[b1 * l->n + a1].zone == 9); })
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
    static const char *RI[R_TYPES] = {"sarco", "cat", "obelisk", "pool", "treasure", "column", "jackal", "guard", "forest", "abyss", "tree", "", "sun"};
    static const float ink[3] = {.62f, .20f, .10f}, fire[3] = {.80f, .26f, .06f}, blue[3] = {.10f, .30f, .60f}, foot[3] = {.24f, .15f, .10f};
#define PX(v) (M0 + (v) * cellpx)
    for (int i = 0; i < l->nroom; i++) {
        const Room *q = &l->room[i];
        const float *k = q->type == R_POOL ? blue : ink;
        if (q->type == R_EXIT) { daylight(im, PX(q->x + q->w * .5f), PX(q->z + q->d * .5f), cellpx * 2.6f); continue; }
        if (q->type == R_JARS) continue;                     // (one finds out)
        stamp(im, RI[q->type], PX(q->x + q->w * .5f), PX(q->z + q->d * .5f), cellpx * (mini(q->w, q->d) > 3 ? 3.4f : 2.3f), k, .92f);
    }
    for (int i = 0; i < l->n * l->n; i++) if (l->c[i].shaft && l->c[i].kind == HALL && (all || l->c[i].zone != 9)) daylight(im, PX(i % l->n + .5f), PX(i / l->n + .5f), cellpx * .9f);
    for (int i = 0; i < l->ntorch; i++) if (!l->torch[i].brazier) stamp(im, "fire", PX(l->torch[i].p.x / S), PX(l->torch[i].p.z / S), cellpx * .72f, fire, .9f);
    stamp(im, "foot", PX(l->sx + .5f), PX(l->sz + .5f), cellpx * 1.0f, foot, 1);
    if (all) stamp(im, "treasure", PX(l->secret.x - DX[l->secret.dir] + .5f), PX(l->secret.z - DZ[l->secret.dir] + .5f), cellpx * 1.1f, ink, .95f);
    r_set_free(set_map[all]);
    r_tex_free(t_map[all]);
    t_map[all] = r_tex_new(MP, MP, 1, im, 0);
    set_map[all] = r_set(t_map[all], -1, -1, -1);
}
void ui_map_make(const Level *l) { paint(l, 0); paint(l, 1); }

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
    ui_pic(set_map[l->secret.opening != 0], x, y, MAPS, MAPS, 0, 0, 1, 1, w);
#define SX(c) (x + (M0 + (c) * cellpx) * k)
#define SY(c) (y + (M0 + (c) * cellpx) * k)
    float q = maxf(cellpx * k * 1.15f, 21);
    for (int i = 0; i < l->ncoin; i++) if (!l->coin[i].got) {
        float o[4] = {.35f, .18f, .03f, .8f}, c[4] = {1, .76f, .20f, 1};
        ui_icon("disc", SX(l->coin[i].p.x / S), SY(l->coin[i].p.z / S), 9, o, 0);
        ui_icon("disc", SX(l->coin[i].p.x / S), SY(l->coin[i].p.z / S), 6.5f, c, 0);
    }
    for (int i = 0; i < l->ngate; i++) {
        v3 p = gate_pos(&l->gate[i]);
        float o[4] = {1, .93f, .78f, .9f}, c[4] = {.10f, .07f, .05f, l->gate[i].open > 0 ? .45f : 1};
        ui_icon("disc", SX(p.x / S), SY(p.z / S), q * 1.5f, o, 0);
        ui_icon("jackal", SX(p.x / S), SY(p.z / S), q * .95f, c, 0);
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
    if (G.cat.with) {
        float o[4] = {.25f, .10f, .02f, .9f}, c[4] = {1, .60f, .20f, 1};
        ui_sign(SG_CAT, SX(G.cat.p.x / S), SY(G.cat.p.z / S), 31, o);
        ui_sign(SG_CAT, SX(G.cat.p.x / S), SY(G.cat.p.z / S), 25, c);
    }
    {                                                        // you
        float c[4] = {1, .16f, .05f, 1}, g[4] = {1, .55f, .1f, .6f}, px = SX(G.p.x / S), py = SY(G.p.z / S), pu = fmodf(G.time * .7f, 1), rg[4] = {1, .2f, .05f, .8f * (1 - pu)};
        ui_icon("ring", px, py, 26 + 46 * pu, rg, 0);
        ui_icon("glow", px, py, 70, g, 0);
        ui_icon("arrow", px, py, 32, c, G.yaw);
    }
}

// ---------------------------------------------------------------- over the picture

static int vol; static float volt;
void ui_volume(int p) { vol = p; volt = p < 0 ? 0 : G.time + 1.3f; }

void ui_hud(void) {
    float in = clampf(G.time - 1.2f, 0, 1);
    float dark[4] = {0, 0, 0, .38f * in};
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
    // your purse; it jumps a little when something goes in or out
    static int had; static float hop;
    if (G.gold != had) { had = G.gold; hop = G.time + .18f; }
    {
        char b[24];
        snprintf(b, sizeof b, "%d", G.gold);
        float k = 1 + .18f * clampf((hop - G.time) * 6, 0, 1), x = SW - 130, o[4] = {0, 0, 0, .5f * in}, c[4] = {1, .78f, .30f, in}, t[4] = {1, .93f, .72f, in}, w = ui_width(b, 0, 44);
        ui_sign(SG_COIN, x - w - 36 + 2, 46, 52 * k, o);
        ui_sign(SG_COIN, x - w - 36, 44, 50 * k, c);
        ui_text(x - w, 60, b, 0, 44, t, 0);
    }
    // what the guardian asks for, above his bowl
    if (G.gate >= 0 && G.state == ST_PLAY && G.mapt < .3f) {
        const Gate *g = &G.l->gate[G.gate];
        float x, y;
        if (scene_project(add(g->bowl, V(0, 1.45f, 0)), &x, &y)) {
            char b[24];
            snprintf(b, sizeof b, "%d / %d", g->paid, g->price);
            float w = ui_width(b, 0, 46), bg[4] = {.04f, .025f, .015f, .72f}, rim[4] = {1, .78f, .42f, .9f}, c[4] = {1, .78f, .30f, 1}, t[4] = {1, .93f, .74f, 1}, part = (float)g->paid / g->price;
            x = clampf(x, w / 2 + 70, SW - w / 2 - 230); y = clampf(y, 150, SH - 190);
            float W = w + 96, fill[4] = {.95f, .62f, .18f, .9f};
            ui_rect(x - W / 2 - 2, y - 38, W + 4, 80, rim);
            ui_rect(x - W / 2, y - 36, W, 76, bg); ui_rect(x - W / 2, y - 36, W, 76, bg);
            ui_sign(SG_COIN, x - W / 2 + 38, y - 4, 50, c);
            ui_text(x - W / 2 + 74, y + 12, b, 0, 46, t, 0);
            ui_rect(x - W / 2 + 10, y + 28, (W - 20) * part, 6, fill);
        }
    }
    // the hand: it is there when there is something to do, and shows what
    if (G.act && G.state == ST_PLAY && G.mapt < .3f) {
        float a = clampf(G.actt * 6, 0, 1), k = 1 + .05f * sinf(G.time * 5), dim = G.act == A_GIVE && !G.gold ? .45f : 1;
        float d[4] = {.30f, .15f, .04f, .78f * a}, r[4] = {1, .82f, .46f, a * dim}, c[4] = {1, .95f, .82f, a * dim}, g[4] = {1, .80f, .32f, a * dim}, pu = fmodf(G.time * .9f, 1), rg[4] = {1, .82f, .46f, a * dim * (1 - pu) * .7f};
        ui_icon("disc", CATBX, HANDBY, 142 * k, d, 0);
        ui_icon("ring", CATBX, HANDBY, 142 * k, r, 0);
        ui_icon("ring", CATBX, HANDBY, 142 + 60 * pu, rg, 0);
        if (G.act == A_GIVE) { ui_sign(SG_HAND, CATBX, HANDBY + 12, 82 * k, c); ui_sign(SG_COIN, CATBX + 4, HANDBY - 36, 44 * k, g); }
        else ui_sign(SG_HAND, CATBX, HANDBY, 92 * k, c);
    }
    // the cat's button; it glows when she wants to show something
    if (G.cat.with && (G.state == ST_PLAY || G.state == ST_FALL) && G.mapt < .5f) {
        int on = G.callt > 0, busy = G.cat.state == CAT_LEAD || G.cat.state == CAT_SHOW;
        float pu = fmodf(G.time * 1.1f, 1), d[4] = {busy ? .42f : 0, busy ? .22f : 0, busy ? .05f : 0, .55f}, r[4] = {1, .82f, .46f, on || busy ? 1 : .55f}, c[4] = {1, on ? .74f : .86f, on ? .34f : .66f, on || busy ? 1 : .85f}, rg[4] = {1, .74f, .30f, (1 - pu) * .9f};
        float k = on ? 1 + .06f * sinf(G.time * 9) : 1;
        ui_icon("disc", CATBX, CATBY, 126 * k, d, 0);
        ui_icon("ring", CATBX, CATBY, 126 * k, r, 0);
        if (on) ui_icon("ring", CATBX, CATBY, 126 + 70 * pu, rg, 0);
        ui_sign(SG_CAT, CATBX, CATBY - 2, 84 * k, c);
        // not before your eyes: a small arrow on the rim says which way to turn
        v3 h = sub(G.cat.p, G.p);
        int w = -1, a = at(G.l, cellof(G.p.x), cellof(G.p.z)), b = at(G.l, cellof(G.cat.p.x), cellof(G.cat.p.z)), s = sees(G.l, G.p.x, G.p.z, G.cat.p.x, G.cat.p.z);
        if (!s && (w = way(a, b)) >= 0) h = sub(centre(w % G.l->n, w / G.l->n), G.p);
        float e = wrapa(atan2f(h.x, -h.z) - G.yaw);
        if (G.mapt < .1f && (!s || fabsf(e) > .62f)) ui_icon("arrow", CATBX + 84 * sinf(e), CATBY - 84 * cosf(e), 44, c, e);
        // the hand for her: always there
        int pet = G.cat.state == CAT_PET;
        float q[4] = {pet ? .42f : 0, pet ? .16f : 0, pet ? .08f : 0, .5f}, p[4] = {1, .82f, .46f, pet ? 1 : .5f}, o[4] = {1, .93f, .80f, pet ? 1 : .8f}, hr[4] = {1, .45f, .40f, pet ? 1 : .9f};
        ui_icon("disc", PETBX, CATBY, 112, q, 0);
        ui_icon("ring", PETBX, CATBY, 112, p, 0);
        ui_sign(SG_HAND, PETBX - 5, CATBY + 5, 64, o); ui_sign(SG_HEART, PETBX + 27, CATBY - 26, 29, hr);
    }
    // she likes it
    if (G.cat.state == CAT_PET) for (int i = 0; i < 5; i++) {
        float u = G.cat.t * .75f - i * .22f, x, y;
        if (u <= 0 || u >= 1 || !scene_project(add(G.cat.p, V(0, .75f, 0)), &x, &y)) continue;
        float c[4] = {1, .40f, .36f, sinf(u * 3.14f)};
        ui_sign(SG_HEART, x + 46 * sinf(i * 2.4f + u * 3), y - 30 - 130 * u, 30 + 14 * sinf(i * 1.7f), c);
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
    if (G.time < 8.5f && G.time > 2.0f && G.state == ST_PLAY) {
        float a = smooth(2, 2.6f, G.time) * smooth(8.5f, 7.7f, G.time) * .8f, c[4] = {1, 1, 1, a * .8f}, t = G.time * 2.2f, y = 560;
        float pr = 96 + 12 * sinf(t * 1.4f);
        ui_icon("ring", 210, y, pr + 70, c, 0);
        ui_icon("disc", 210, y, pr, c, 0);
        ui_text(210, y + 142, "HOLD: WALK", 0, 34, c, 1);
        ui_icon("disc", 1090 + 90 * sinf(t), y - 30, 74, c, 0);
        ui_text(1090, y + 142, "LOOK", 0, 34, c, 1);
        c[3] = a;
        ui_text(150, 70, "MAP", 0, 34, c, 0);
    }
    // the thumb on the left
    if (G.stick && G.state == ST_PLAY) {
        float d[4] = {1, 1, 1, .13f};
        ui_icon("disc", G.sx0, G.sy0, 104, d, 0);
    }
}
