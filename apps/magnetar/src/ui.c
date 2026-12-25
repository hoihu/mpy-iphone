// Letters, signs, and what the visor shows.
#include "game.h"

typedef struct { uint16_t x, y, w, h; int16_t ox, oy, adv, pad; } Glyph;
typedef struct { char name[12]; uint16_t x, y, w, h; } Icon;
static const Glyph *font;
static const Icon *icons;
static int nicon;
static const float SIZE[2] = {36, 92};

void ui_load(void) {
    size_t sz;
    font = pak_find("font", NULL, NULL, NULL, NULL);
    icons = pak_find("icons", NULL, NULL, NULL, &sz);
    nicon = (int)(sz / sizeof(Icon));
    int t = r_tex("ui");
    set_ui = r_set(t, -1, -1, -1);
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
    if (align) x -= ui_width(s, big, size) / (align == 2 ? 1 : 2);
    for (int pass = 0; pass < 2; pass++) {
        float q = x, o = pass ? 0 : maxf(size * .045f, 1.5f);
        float sh[4] = {0, 0, 0, col[3] * .55f};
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


void ui_slant(float x, float y, float w, float h, float sl, const float col[4]) {      // a leaning bar
    const Icon *i = icon("white");
    UiVtx *v = r_ui(1, set_ui);
    if (!v) return;
    float u = (i->x + i->w / 2) / 1024.f, t = (i->y + i->h / 2) / 1024.f, p[4][2] = {{x + sl, y}, {x + w + sl, y}, {x + w, y + h}, {x, y + h}};
    for (int k = 0; k < 4; k++) { v[k].p[0] = p[k][0]; v[k].p[1] = p[k][1]; v[k].uv[0] = u; v[k].uv[1] = t; for (int q = 0; q < 4; q++) v[k].c[q] = (uint8_t)(clampf(col[q], 0, 1) * 255 + .5f); }
}
void ui_arc(float cx, float cy, float r, float w, float a0, float a1, const float col[4]) {
    int n = maxi(1, (int)(fabsf(a1 - a0) * r / 14));
    const Icon *i = icon("white");
    UiVtx *v = r_ui(n, set_ui);
    if (!v) return;
    float u = (i->x + i->w / 2) / 1024.f, t = (i->y + i->h / 2) / 1024.f;
    for (int k = 0; k < n; k++) {
        float a = lerpf(a0, a1, (float)k / n), b = lerpf(a0, a1, (float)(k + 1) / n), q[4][3] = {{a, r}, {b, r}, {b, r + w}, {a, r + w}};
        for (int e = 0; e < 4; e++, v++) { v->p[0] = cx + sinf(q[e][0]) * q[e][1]; v->p[1] = cy - cosf(q[e][0]) * q[e][1]; v->uv[0] = u; v->uv[1] = t; for (int c = 0; c < 4; c++) v->c[c] = (uint8_t)(clampf(col[c], 0, 1) * 255 + .5f); }
    }
}

static float volt; static int vol = -1;
void ui_volume(int p) { vol = p; volt = p < 0 ? 0 : 1.6f; }

#define COL(n, r, g, b, a) float n[4] = {r, g, b, a}

void ui_hud(void) {
    COL(ice, .78f, .92f, 1, .92f); COL(dim, .60f, .78f, .92f, .55f); COL(bk, .02f, .04f, .07f, .42f); COL(blue, .30f, .70f, 1, .95f); COL(red, 1, .22f, .10f, .95f); COL(gold, 1, .72f, .30f, .95f); COL(green, .35f, 1, .55f, .9f);
    char b[64];
    float t = G.real;
    // hull
    float h = G.hull / 100, *hc = h > .5f ? ice : h > .25f ? gold : red;
    if (h < .25f) hc[3] = .65f + .3f * sinf(t * 9);
    ui_icon("cross", 48, 52, 30, hc, 0);
    ui_slant(78, 38, 264, 26, 10, bk);
    for (int i = 0; i < 12; i++) { float k = clampf(h * 12 - i, 0, 1); if (k > 0) ui_slant(81 + i * 21.6f, 41, 18.6f * k, 20, 8, hc); }
    snprintf(b, sizeof b, "%d", (int)ceilf(G.hull)); ui_text(362, 64, b, 0, 36, hc, 0);
    // score, and how many times it counts
    snprintf(b, sizeof b, "%d", G.score); ui_text(SW - 124, 66, b, 0, 44, ice, 2);
    int m = mini(1 + G.combo / 4, 8);
    if (m > 1) { snprintf(b, sizeof b, "x%d", m); gold[3] = .55f + .4f * clampf(G.combot / 4.5f, 0, 1); ui_text(SW - 124, 108, b, 0, 40, gold, 2); ui_slant(SW - 254, 116, 128 * clampf(G.combot / 4.5f, 0, 1), 4, 0, gold); }
    COL(pb, .8f, .92f, 1, .6f); ui_rect(SW - 66, 34, 8, 30, pb); ui_rect(SW - 50, 34, 8, 30, pb);
    // the star
    if (G.wave >= 0 && !G.cleared && G.end <= 0) {
        float full = G.room == 3 ? 24 : 38, k = G.surge > 0 ? G.surge / 6 : 1 - clampf(G.surget / full, 0, 1), w = 230;
        float *c = G.surge > 0 ? blue : G.surget < 3.2f ? gold : dim;
        ui_slant(SW / 2 - w / 2, 34, w, 8, 4, bk); ui_slant(SW / 2 - w / 2, 34, w * k, 8, 4, c);
        ui_text(SW / 2, 70, G.surge > 0 ? "STAR PULSE" : "MAGNETAR", 0, G.surge > 0 ? 30 : 22, c, 1);
        if (G.room == 3) for (int i = 0; i < NFOE; i++) if (foe[i].used && foe[i].kind == F_BOSS && foe[i].dying <= 0) {
            float q = clampf(foe[i].hp / foe[i].max, 0, 1); ui_slant(SW / 2 - 260, 88, 520, 14, 6, bk); ui_slant(SW / 2 - 258, 90, 516 * q, 10, 5, red);
            for (int e = 1; e < 3; e++) ui_rect(SW / 2 - 258 + 516 * e / 3.f, 88, 3, 14, bk);
            int n = 0; for (int e = 0; e < 6; e++) n += foe[i].plate[e] > 0;
            for (int e = 0; e < 6; e++) ui_slant(SW / 2 - 100 + e * 34, 108, 28, 7, 3, e < n ? ice : bk);
        }
        if (G.room < 3 && G.left > 0 && G.wavet <= 0) { snprintf(b, sizeof b, "%d LEFT", G.left); ui_text(SW / 2, 100, b, 0, 24, dim, 1); }
    }
    // the cross
    float gap = 9 + 13 * G.spread + 5 * G.recoil, l = 11; int on = (G.ttype == 1 || G.ttype == 2) && G.lockt < .03f;
    float *cc = on ? red : ice, cx = SW / 2, cy = SH / 2;
    if (G.ttype >= 4 || G.ttype == 3) {
        ui_arc(cx, cy, 26, 3, 0, 6.2832f, gold);
        ui_text(cx, cy + 66, G.ttype == 4 ? "TAP: LAMP" : G.ttype == 5 ? "TAP: GLASS" : "TAP: FUEL CELL", 0, 22, gold, 1);
    }
    ui_rect(cx - gap - l, cy - 1.2f, l, 2.4f, cc); ui_rect(cx + gap, cy - 1.2f, l, 2.4f, cc); ui_rect(cx - 1.2f, cy - gap - l, 2.4f, l, cc); ui_rect(cx - 1.2f, cy + gap, 2.4f, l, cc); ui_rect(cx - 1.3f, cy - 1.3f, 2.6f, 2.6f, cc);
    if (G.ripfoe >= 0) { float r = clampf(foe[G.ripfoe].rip, 0, 1); ui_arc(cx, cy, 42, 6, 0, 6.2832f, bk); ui_arc(cx, cy, 42, 6, 0, 6.2832f * r, blue); ui_text(cx, cy + 84, "PULL", 0, 26, blue, 1); }
    else if (G.ttype == 1 && G.lockt < .10f && !G.mag) { v3 at; if (foe[G.target].kind != F_WASP && foe_rippable(&foe[G.target], G.p, &at) && G.tdist < (foe[G.target].kind == F_BOSS ? 17 : 11)) ui_icon("magnet", cx + 56, cy - 34, 28, blue, .3f); }
    // the magnet: what it has left, what it holds
    float e = G.energy / 100, R = 78; COL(ring, .30f, .70f, 1, .85f); if (e < .2f) { ring[0] = 1; ring[1] = .4f; ring[2] = .2f; }
    COL(face, .10f, .22f, .34f, G.mag ? .60f : .30f); ui_icon("disc", 1196, 556, R * 2, face, 0);
    ui_arc(1196, 556, R, 9, 0, 6.2832f, bk); ui_arc(1196, 556, R, 9, 0, 6.2832f * e, ring);
    COL(mg, .85f, .95f, 1, G.mag ? 1 : .8f); if (G.surge > 0) { mg[0] = 1; mg[1] = .85f; mg[2] = .5f; } ui_icon("magnet", 1196, 556, 74 + 8 * G.magflash, mg, 0);
    for (int i = 0; i < 12; i++) { float a = -2.4f + i * .21f; COL(pip, .55f, .85f, 1, i < G.held ? .95f : .16f); ui_arc(1196, 556, R + 17, 12, a, a + .15f, pip); }
    if (G.held) { snprintf(b, sizeof b, "%d", G.held); ui_text(1196 - 118, 556 - 78, b, 0, 44, blue, 2); }
    // the left thumb
    if (G.stick) { COL(th, .6f, .85f, 1, .16f); ui_icon("ring", G.sx0, G.sy0, 196, th, 0); th[3] = .24f; ui_icon("disc", G.sx0 + G.stickx * 88, G.sy0 + G.sticky * 88, 84, th, 0); }
    else if (G.room == 0 && G.time < 9) { COL(th, .6f, .85f, 1, .30f); ui_icon("ring", 210, 540, 190, th, 0); ui_text(210, 548, "MOVE", 0, 28, dim, 1); ui_text(210, 672, "FLICK: DASH", 0, 22, dim, 1); ui_text(1010, 412, "LOOK. YOUR GUN FIRES BY ITSELF.", 0, 24, dim, 1); ui_text(1180, 716, "HOLD: CATCH   LET GO: THROW", 0, 22, dim, 1); }
    // where it came from
    if (G.hurtshow > 0) { float a = wrapa(G.hurtyaw - G.yaw); red[3] = clampf(G.hurtshow, 0, 1) * .8f; ui_arc(cx, cy, 150, 14, a - .32f, a + .32f, red); red[3] = .95f; }
    // unseen
    if (G.dark > .3f && G.room < 3) { int seen = 0; for (int i = 0; i < NFOE; i++) seen |= foe[i].used && foe[i].aware; float *c = seen ? red : green; c[3] = .9f * G.dark; ui_text(48, 104, seen ? "SEEN" : "HIDDEN", 0, 30, c, 0); }
    // the way on
    if (G.cleared || G.wave < 0) {
        const Door *d = &D[G.cleared ? G.room * 2 : G.room * 2 - 1]; v3 p = V(d->x, 1.6f, d->z); float x, y, dist = len(sub(p, G.p));
        if (dist > 2.5f) {
            int f = project(p, &x, &y);
            if (f && x > .05f && x < .95f && y > .1f && y < .9f) { ui_icon("arrow", x * SW, y * SH - 14 + 6 * sinf(t * 5), 34, green, 3.1416f); snprintf(b, sizeof b, "%d M", (int)dist); ui_text(x * SW, y * SH - 42, b, 0, 24, green, 1); }
            else { float a = wrapa(atan2f(p.x - G.p.x, -(p.z - G.p.z)) - G.yaw); ui_icon("arrow", cx + sinf(a) * 250, cy - cosf(a) * 210, 44, green, a); }
        }
    }
    if (G.popt > 0) { float a = clampf(G.popt * 2, 0, 1); gold[3] = a; ui_text(cx, cy - 92 - 26 * (1.5f - G.popt), G.pop, 0, 30, gold, 1); }
    if (G.bigt > 0) { float a = clampf(G.bigt * 1.6f, 0, 1) * clampf((2.8f - G.bigt) * 5, 0, 1); ice[3] = a; ui_text(cx, 206, G.big, 1, 84, ice, 1); COL(li, .3f, .7f, 1, a * .8f); float w = 300 * clampf((2.8f - G.bigt) * 2.5f, 0, 1); ui_rect(cx - w, 226, 2 * w, 3, li); ice[3] = .92f; }
    if (G.msgt > 0) { float a = clampf(G.msgt * 2, 0, 1), *c = G.msgk ? red : ice, w = ui_width(G.msg, 0, 27) + 44; bk[3] = .45f * a; ui_slant(cx - w / 2, 652, w, 44, 12, bk); bk[3] = .42f; float s = c[3]; c[3] = a; ui_text(cx, 683, G.msg, 0, 27, c, 1); c[3] = s; }
    if (volt > 0) { volt -= .025f; snprintf(b, sizeof b, "VOLUME %d", vol); ui_text(cx, 140, b, 0, 28, ice, 1); }
}
