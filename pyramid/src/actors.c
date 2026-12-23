// What moves: spiders on their eight legs, beetles, blades, arrows, the
// diamonds, and the torch in your hand.
#include "game.h"

static int m_spider, m_gem, m_eye, m_coin, m_arrow, m_blade, m_spikes, m_scarab, m_boulder, m_torch;
static const Vtx *spv, *scv;
static const uint32_t *spi, *sci;
static int spn, spni, spbody, spbodyv, scn, scni, ib_spider, set_grain;

static Push flat;                                            // for things already in the world: no matrix

void actors_load(void) {
    m_spider = mesh_id("spider"); m_gem = mesh_id("gem"); m_eye = mesh_id("eye"); m_coin = mesh_id("coin"); m_arrow = mesh_id("arrow"); m_blade = mesh_id("blade");
    m_spikes = mesh_id("spikes"); m_scarab = mesh_id("scarab"); m_boulder = mesh_id("boulder"); m_torch = mesh_id("handtorch");
    spv = pak_find("spider", &spn, &spni, NULL, NULL);
    spi = (const uint32_t *)(spv + spn);
    const uint32_t *b = pak_find("spider_body", NULL, NULL, NULL, NULL);
    spbody = (int)*b;
    for (int i = 0; i < spbody; i++) spbodyv = maxi(spbodyv, (int)spi[i] + 1);
    ib_spider = r_vbuf(spi, (size_t)spni * 4);
    scv = pak_find("scarab", &scn, &scni, NULL, NULL);
    sci = (const uint32_t *)(scv + scn);
    set_grain = r_set(r_tex("grain_c"), r_tex("grain_n"), r_tex("env"), -1);
    memset(&flat, 0, sizeof flat);
    flat.m[0] = flat.m[5] = flat.m[10] = 1;
    flat.k[0] = flat.k[1] = flat.k[3] = 1;
    for (int i = 0; i < 4; i++) flat.tint[i] = 1;
}

static void light_flat(v3 p, Push *q) {
    // draw_mesh() works out the light; here it is needed alone
    float s[16];
    probe_at(g_world, p, s);
    static const float C[3][3] = {{1, .68f, .40f}, {1, .97f, .90f}, {1, .83f, .62f}};
    float *o[3] = {q->lr, q->lg, q->lb};
    for (int c = 0; c < 3; c++) for (int i = 0; i < 4; i++) o[c][i] = s[i] * C[0][c] * g_flick + s[4 + i] * C[1][c] + s[12 + i] * C[2][c];
}
static float lum_at(v3 p) {
    float s[16];
    probe_at(g_world, p, s);
    v3 d = sub(p, g_cam.p);
    return s[3] * .72f * g_flick + s[7] + s[15] * .85f + .7f * g_cam.hand / (dot(d, d) + .9f);
}

static inline void put(Vtx *o, const Vtx *v, const m4 *m) {
    *o = *v;
    v3 p = m4p(m, V(v->p[0], v->p[1], v->p[2])), n = m4d(m, V(v->n[0], v->n[1], v->n[2])), t = m4d(m, V(v->t[0], v->t[1], v->t[2]));
    o->p[0] = p.x; o->p[1] = p.y; o->p[2] = p.z;
    n = mul(norm(n), 127); t = mul(norm(t), 127);
    o->n[0] = (int8_t)n.x; o->n[1] = (int8_t)n.y; o->n[2] = (int8_t)n.z;
    o->t[0] = (int8_t)t.x; o->t[1] = (int8_t)t.y; o->t[2] = (int8_t)t.z;
}

static m4 along(v3 a, v3 b, v3 up, float s) {                // z from a to b
    v3 z = norm(sub(b, a)), x = norm(cross(up, z)), y = cross(z, x);
    return m4basis(mul(x, s), mul(y, s), mul(z, s), a);
}
// two links of given lengths from a to c: where the joint is, bent towards up
static v3 bend(v3 a, v3 c, float l1, float l2, v3 up) {
    v3 d = sub(c, a);
    float D = clampf(len(d), fabsf(l1 - l2) + .001f, l1 + l2 - .001f);
    v3 x = norm(d), y = norm(sub(up, mul(x, dot(up, x))));
    float u = (l1 * l1 - l2 * l2 + D * D) / (2 * D), h = sqrtf(maxf(l1 * l1 - u * u, 0));
    return add(a, add(mul(x, u), mul(y, h)));
}

// base: the body's frame (z ahead, y up) in the world, unscaled units; hang 0..1: legs drawn in
static void spider(const m4 *base, float gait, float moving, float rear, float hang, float scale, float curl, v3 lightp) {
    static m4 bone[26];
    v3 wup = norm(m4d(base, V(0, 1, 0)));
    m4 body = m4mul(*base, m4mul(m4trans(V(0, .115f + .015f * sinf(gait * 6.28f) * moving + .05f * rear, 0)), m4rotx(-.62f * rear)));
    bone[0] = body;
    bone[1] = m4mul(body, m4mul(m4trans(V(0, .002f, -.065f)), m4mul(m4rotx(.10f + .06f * sinf(G.time * 2.1f) + .3f * rear), m4trans(V(0, 0, .012f)))));
    static const float L1 = .215f, L2 = .195f, L3 = .225f;
    for (int i = 0; i < 8; i++) {
        int k = i & 3, sd = i < 4 ? 1 : -1;
        static const float an[4] = {.52f, 1.12f, 1.78f, 2.55f}, rr[4] = {.43f, .37f, .37f, .46f};
        float a = an[k], sa = sinf(a) * sd, ca = cosf(a);
        v3 root = m4p(&body, V(sa * .050f, -.006f, ca * .058f));
        float ph = gait + ((k + (sd > 0)) & 1) * .5f + k * .06f;
        ph -= floorf(ph);
        float st = ph < .55f ? .5f - ph / .55f : (ph - .55f) / .45f - .5f, lift = ph < .55f ? 0 : sinf((ph - .55f) / .45f * 3.1416f);
        v3 f = V(sa * rr[k], lift * .075f * moving, ca * rr[k] + st * .17f * moving);
        if (rear > .01f && k < 2) f = lerp3(f, V(sa * .30f, .40f + .05f * sinf(G.time * 19 + i), .22f + ca * .22f), rear);
        if (hang > .01f) f = lerp3(f, V(sa * (.24f + .03f * sinf(G.time * 3 + i * 1.7f)), -.10f + .035f * sinf(G.time * 4.1f + i * 2.1f), ca * .36f), hang);
        if (curl > .01f) f = lerp3(f, V(sa * .12f, .12f, ca * .12f), curl);
        v3 foot = m4p(base, f), j1 = bend(root, foot, L1 * scale, (L2 + L3) * .93f * scale, wup), out = norm(sub(foot, root));
        v3 j2 = bend(j1, foot, L2 * scale, L3 * scale, norm(add(mul(out, 1.0f), mul(wup, .35f))));
        v3 end = add(j2, mul(norm(sub(foot, j2)), L3 * scale));
        int b = 2 + i * 3;
        bone[b] = along(root, j1, wup, scale); bone[b + 1] = along(j1, j2, wup, scale); bone[b + 2] = along(j2, end, out, scale);
    }
    float dist = len(sub(lightp, g_cam.p));
    int hair = dist < 4.2f && r_tris < TRI_FULL - 12000, nv = hair ? spn : spbodyv, v0;
    Vtx *o = r_dynv(nv, &v0);
    if (!o) return;
    for (int i = 0; i < nv; i++) put(o + i, &spv[i], &bone[(uint8_t)spv[i].n[3]]);
    Push q = flat;
    light_flat(lightp, &q);
    r_pipe(P_PROP); r_bind(set_grain); r_push(&q);
    r_draw(-1, ib_spider, 0, hair ? spni : spbody, v0);
}

static void swarm(const Trap *t) {
    enum { N = 38 };
    v3 c = centre(t->x, t->z), run = t->axis ? V(0, 0, 1) : V(1, 0, 0), side = t->axis ? V(1, 0, 0) : V(0, 0, 1);
    float ph = fmodf(G.time + t->phase, t->period) / t->period, front = (ph / .62f) * 1.9f - .2f;
    m4 m[N];
    int n = 0;
    for (int i = 0; i < N; i++) {
        uint32_t h = hash32(i * 977 + t->x * 31 + t->z);
        float lag = (h & 255) / 255.f, lane = ((h >> 8 & 255) / 255.f - .5f) * .92f, u = front - lag * 1.0f;
        if (u < -.03f || u > 1.03f || ph > .62f + .4f) continue;
        float wob = sinf(G.time * 9 + i) * .05f;
        v3 p = mad(mad(c, side, (u - .5f) * 2.44f), run, lane + wob);
        p.y = .004f + .002f * (i & 3);
        v3 z = norm(mad(side, run, cosf(G.time * 9 + i) * .35f)), x = cross(V(0, 1, 0), z);
        float s = 1.35f + (h >> 16 & 255) / 255.f * .8f;
        m[n++] = m4basis(mul(x, s), V(0, s, 0), mul(z, s), p);
    }
    if (!n) return;
    int v0; uint32_t i0;
    Vtx *o = r_dynv(n * scn, &v0);
    uint32_t *ix = r_dyni(n * scni, &i0);
    if (!o || !ix) return;
    for (int k = 0; k < n; k++) {
        for (int i = 0; i < scn; i++) put(o++, &scv[i], &m[k]);
        for (int i = 0; i < scni; i++) *ix++ = sci[i] + k * scn;
    }
    Push q = flat;
    light_flat(add(c, V(0, .3f, 0)), &q);
    r_pipe(P_PROP); r_bind(set_grain); r_push(&q);
    r_draw(-1, -1, i0, n * scni, v0);
}

static void ground(v3 p, float yaw, float w, float l, int field, const float rgb[3], float bright, float al, float solid) {
    v3 f = yawdir(yaw), r = V(-f.z, 0, f.x);
    v3 c[4] = {mad(mad(p, r, -w / 2), f, -l / 2), mad(mad(p, r, w / 2), f, -l / 2), mad(mad(p, r, w / 2), f, l / 2), mad(mad(p, r, -w / 2), f, l / 2)};
    float uv[4] = {(field % 4) / 4.f + .003f, (field / 4) / 4.f + .003f, (field % 4 + 1) / 4.f - .003f, (field / 4 + 1) / 4.f - .003f};
    sprite_quad(c, uv, set_sprites, rgb, bright, al, solid);
}

static void jet(v3 a, v3 d, float t) {                       // fire out of a stone mouth
    static const float w1[3] = {1, .74f, .62f}, warm[3] = {1, .5f, .18f};
    float on = smooth(0, .14f, t) * smooth(1.35f, 1.1f, t), L = 2.25f * on;
    for (int k = 0; k < 3; k++) {
        int f = (int)(G.time * 34 + k * 19) & 63;
        v3 up = k & 1 ? V(0, 1, 0) : norm(cross(d, V(0, 1, 0)));
        if (k == 2) up = norm(add(up, V(0, 1, 0)));
        if (k == 3) up = norm(sub(up, V(0, 1, 0)));
        v3 o = mad(a, d, -.10f), e = mad(o, d, L * (1 + .06f * sinf(G.time * 31 + k)));
        float w0 = .22f, w = .62f;
        v3 c[4] = {mad(o, up, -w0), mad(o, up, w0), mad(e, up, w), mad(e, up, -w)};
        float uv[4] = {(f % 8) / 8.f + .003f, (f / 8) / 8.f + .002f, (f % 8 + 1) / 8.f - .003f, (f / 8 + 1) / 8.f - .002f};
        sprite_quad(c, uv, set_fire, w1, .85f, on, .5f);
    }
    sprite(mad(a, d, 1.0f), 3.2f, 2.6f, 1, warm, 1.0f, .38f * on, 0, 0);
}

void actors_draw(void) {
    const Level *l = G.l;
    static const float one[4] = {1, 1, 1, 1}, grey[3] = {.62f, .46f, .30f}, dark[3] = {0, 0, 0}, silk[3] = {1, .95f, .85f}, warm[3] = {1, .5f, .18f};
    // on the ground first: your own tracks, shadows
    for (int i = 0; i < G.nprint; i++) {
        v3 p = G.print[i].p, d = sub(p, g_cam.p);
        float dist = len(d);
        if (dist > 11 || dot(d, g_fwd) < -.3f || !cell_seen(at(l, cellof(p.x), cellof(p.z)))) continue;
        ground(add(p, V(0, .012f, 0)), G.print[i].yaw, .15f, .33f, 5 + G.print[i].foot, grey, lum_at(add(p, V(0, .1f, 0))) * .75f, .80f * smooth(11, 7, dist), 1);
    }
    for (int i = 0; i < G.nsp; i++) {
        const Spider *s = &G.sp[i];
        if (!cell_seen(at(l, cellof(s->p.x), cellof(s->p.z)))) continue;
        ground(V(s->p.x, .014f, s->p.z), s->yaw, .85f * s->scale, .85f * s->scale, 10, dark, 1, s->alive ? .55f : .35f, 1);
    }
    for (int i = 0; i < l->ngem; i++) if (!l->gem[i].got) {
        v3 p = l->gem[i].p;
        if (cell_seen(l->gem[i].cell)) ground(V(p.x, .735f, p.z), 0, .5f, .5f, 10, dark, 1, .5f, 1);
    }
    for (int i = 0; i < l->ntrap; i++) {
        const Trap *t = &l->trap[i];
        if (t->kind != T_SPIKES || !cell_seen(at(l, t->x, t->z))) continue;
        v3 c = centre(t->x, t->z);
        for (int a = 0; a < 25; a++) ground(add(c, V((a % 5 - 2) * .42f, .013f, (a / 5 - 2) * .42f)), 0, .17f, .17f, 0, dark, 1, 1, 1);
    }
    sprites_flush();

    for (int i = 0; i < G.nsp; i++) {
        const Spider *s = &G.sp[i];
        if (!cell_seen(at(l, cellof(s->p.x), cellof(s->p.z))) || (!s->alive && s->t > 12)) continue;
        float sc = s->scale;
        m4 b = m4mul(m4trans(s->p), m4mul(m4roty(s->yaw), s->alive ? m4scale(sc) : m4scale3(sc * 1.1f, sc * .22f, sc * 1.1f)));
        float mv = s->moving;
        spider(&b, s->gait, s->alive ? mv : 0, s->pitch, 0, sc, s->alive ? 0 : .5f, add(s->p, V(0, .3f, 0)));
    }
    for (int i = 0; i < l->ntrap; i++) {
        const Trap *t = &l->trap[i];
        int cell = at(l, t->x, t->z);
        v3 c = centre(t->x, t->z), side = t->axis ? V(1, 0, 0) : V(0, 0, 1);
        float turn = t->axis ? 0 : -1.5707963f;
        int vis = cell_seen(cell);
        if (t->kind == T_BOULDER) {
            if (t->t < 0 || t->state != 1) continue;
            v3 p = boulder_pos(t);
            float yaw = atan2f(t->b.x, t->b.z);
            m4 m = m4mul(m4trans(p), m4mul(m4roty(yaw), m4mul(m4rotx(t->phase / 1.0f), m4scale(1.02f))));
            draw_mesh(m_boulder, &m, p, one, 1, 1, 0, P_PROP);
            ground(V(p.x, .02f, p.z), 0, 2.6f, 2.6f, 10, dark, 1, .8f, 1);
            continue;
        }
        if (!vis) continue;
        switch (t->kind) {
        case T_PIT: {
            m4 m = m4mul(m4trans(add(c, V(0, -PITD, 0))), t->axis ? m4scale3(1.12f, 1.15f, .76f) : m4scale3(.76f, 1.15f, 1.12f));
            float dim[4] = {.45f, .45f, .45f, 1};
            draw_mesh(m_spikes, &m, add(c, V(0, .3f, 0)), dim, 1, 1, 0, P_PROP);
            break;
        }
        case T_SPIKES: {
            float w = t->state / 1000.f;
            if (w <= .001f) break;
            m4 m = m4trans(add(c, V(0, (w - 1) * .86f, 0)));
            draw_mesh(m_spikes, &m, add(c, V(0, .5f, 0)), one, .8f, 1, 0, P_PROP);
            break;
        }
        case T_BLADE: {
            float ph = G.time * 6.2831853f / t->period + t->phase, an = BL_AMP * sinf(ph);
            m4 m = m4mul(m4trans(add(c, V(0, BL_TOP, 0))), m4mul(m4roty(turn), m4rotz(an)));
            draw_mesh(m_blade, &m, add(c, V(0, 1.4f, 0)), one, 1, 1, 0, P_PROP);
            break;
        }
        case T_SWARM: swarm(t); break;
        case T_DROP: {
            float q = t->t, y = drop_y(q);
            v3 p = add(c, V(.03f * sinf(G.time * 1.7f), y, .03f * cosf(G.time * 1.3f)));
            m4 b = m4mul(m4trans(p), m4mul(m4roty(G.time * .5f + i), m4mul(m4rotx(q < 0 ? 0 : 1.35f), m4scale(q < 0 ? -.0f + 1.05f : 1.05f))));
            if (q < 0) b = m4mul(m4trans(V(p.x, HC - .02f, p.z)), m4mul(m4roty(i), m4mul(m4rotz(3.14159f), m4scale(1.0f))));       // waits on the ceiling
            spider(&b, 0, 0, 0, q < 0 ? 0 : 1, 1.05f, 0, V(p.x, minf(p.y, 3.3f), p.z));
            if (q >= 0) {
                v3 a = V(c.x, HC, c.z), r = mul(g_right, .004f);
                v3 k[4] = {sub(p, r), add(p, r), add(a, r), sub(a, r)};
                float uv[4] = {.01f, .01f, .02f, .02f};
                (void)uv;
                float dot_[4] = {.12f, .12f, .13f, .13f};
                sprite_quad(k, dot_, set_sprites, silk, lum_at(V(p.x, 2, p.z)), .7f, .7f);
            }
            break;
        }
        case T_FLAME: {
            v3 mo = mad(t->a, t->b, .16f);
            sprite(mo, .22f, .22f, 1, warm, 2, .8f, 0, 0);
            if (t->state) jet(mo, t->b, (t->state - 1) / 100.f);
            break;
        }
        }
        (void)side;
    }
    for (int i = 0; i < G.nar; i++) {
        const Arrow *a = &G.ar[i];
        m4 m = along(a->p, add(a->p, a->d), V(0, 1, 0), 1.15f);
        draw_mesh(m_arrow, &m, a->p, one, 1, 1, 0, P_PROP);
        if (!a->stuck) {                                     // the air behind it
            v3 d = norm(a->d), r = norm(cross(d, sub(a->p, g_cam.p))), e = mad(a->p, d, -1.6f);
            v3 k[4] = {mad(e, r, -.002f), mad(e, r, .002f), mad(a->p, r, .022f), mad(a->p, r, -.022f)};
            float uv[4] = {.10f, .02f, .15f, .125f};
            sprite_quad(k, uv, set_sprites, silk, 1.0f, .35f, 0);
        }
    }
    // diamonds, turning in their own light
    for (int i = 0; i < l->ngem; i++) {
        const Gem *g = &l->gem[i];
        if (g->got || !cell_seen(g->cell)) continue;
        v3 p = add(g->p, V(0, .035f * sinf(G.time * 1.6f + i), 0));
        const float *k = GEMCOL[g->kind];
        float tint[4] = {k[0], k[1], k[2], 0};
        m4 m = m4mul(m4trans(p), m4mul(m4roty(G.time * .8f + i), m4rotx(.16f)));
        draw_mesh(m_gem, &m, p, tint, 1, 1, .10f, P_GEM);
        float tw = powf(maxf(sinf(G.time * 1.9f + i * 2), 0), 8);
        v3 q = mad(p, norm(sub(g_cam.p, p)), .24f);
        sprite(p, 1.5f, 1.5f, 1, k, 1.1f, .34f, 0, 0);
        sprite(add(q, mul(g_right, .07f)), .55f * tw + .02f, .55f * tw + .02f, 9, one, 3, tw, 0, .4f);
        // light that rises from it
        for (int j = 0; j < 7; j++) {
            float u = G.time * .32f + j / 7.f;
            u -= floorf(u);
            float a = j * 2.4f + G.time * .5f;
            sprite(add(p, V(cosf(a) * .22f, u * .9f - .25f, sinf(a) * .22f)), .028f, .028f, 0, k, 3, sinf(u * 3.14f) * .8f, 0, 0);
        }
    }
    for (int i = 0; i < l->ncoin; i++) {
        const Coin *c = &l->coin[i];
        if (c->got || !cell_seen(c->cell) || r_tris > TRI_FULL) continue;
        v3 p = add(c->p, V(0, .04f * sinf(G.time * 2.4f + i), 0)), d = sub(p, g_cam.p);
        float dist = len(d);
        if (dist > 20 || dot(d, g_fwd) < 0) continue;
        m4 m = m4mul(m4trans(p), m4roty(G.time * 2.1f + i * .7f));
        draw_mesh(m_coin, &m, p, one, 1, 1, .06f, P_PROP);
        float tw = powf(maxf(sinf(G.time * 2.7f + i * 1.3f), 0), 14);
        if (tw > .05f) sprite(mad(p, norm(d), -.14f), .34f * tw, .34f * tw, 9, one, 2.5f, tw, 0, .3f);
    }
    for (int i = 0; i < l->neye; i++) {
        const Eye *e = &l->eye[i];
        if (e->got || !cell_seen(e->cell)) continue;
        v3 p = add(e->p, V(0, .05f * sinf(G.time * 2), 0));
        m4 m = m4mul(m4trans(p), m4roty(G.time * 1.3f));
        draw_mesh(m_eye, &m, p, one, 1, 1, .12f, P_PROP);
        static const float au[3] = {1, .72f, .3f};
        sprite(p, 1.1f, 1.1f, 1, au, 1, .30f, 0, 0);
    }
    // dust, sparks
    for (int i = 0; i < 260; i++) if (G.part[i].life > 0) {
        float u = G.part[i].life / G.part[i].max;
        v3 p = G.part[i].p;
        const float *c = G.part[i].rgb;
        if (G.part[i].kind == 0) sprite(p, G.part[i].size * (1.6f - .8f * u), G.part[i].size * (1.6f - .8f * u), 7, c, lum_at(p) * .8f, .34f * smooth(0, .4f, u), .9f, i);
        else if (G.part[i].kind == 1) sprite(p, G.part[i].size, G.part[i].size, i & 1 ? 9 : 0, c, 3.5f, smooth(0, .5f, u), 0, 0);
        else sprite(p, G.part[i].size, G.part[i].size, 0, c, lum_at(p), smooth(0, .3f, u), 1, 0);
    }
    // the torch in your hand (half as large, half as far: so it never sticks in a wall)
    if (G.state != ST_DEAD) {
        float lag = clampf(wrapa(G.yaw - g_cam.yaw), -.1f, .1f), bx = g_cam.bobside * .014f + lag, by = g_cam.bob * .016f;
        float low = G.map ? .10f * G.mapt : 0;
        v3 e = add(add(mad(g_cam.p, g_fwd, .215f), mul(g_right, .168f + bx * .5f)), mul(g_up, -.071f - by * .5f - low - .02f * g_cam.crouch));
        v3 y = norm(add(add(g_up, mul(g_right, -.16f)), mul(g_fwd, .22f))), x = norm(cross(y, mul(g_fwd, -1))), z = cross(x, y);
        const float s = .235f;
        m4 m = m4basis(mul(x, s), mul(y, s), mul(z, s), e);
        draw_mesh(m_torch, &m, add(g_cam.p, mul(g_fwd, .1f)), one, 1, 1, 0, P_PROP);
        v3 top = mad(e, y, .037f);
        int f = (int)(G.time * 27) & 63;
        float w = .064f, h = .128f;
        v3 fy = norm(add(add(V(0, 1, 0), mul(G.v, -.05f)), mul(g_right, -bx * 3))), b = mad(top, fy, -.015f), fx = norm(cross(g_fwd, fy));
        v3 c[4] = {mad(b, fx, -w / 2), mad(b, fx, w / 2), mad(mad(b, fx, w / 2), fy, h), mad(mad(b, fx, -w / 2), fy, h)};
        float uv[4] = {(f % 8) / 8.f + .003f, (f / 8) / 8.f + .002f, (f % 8 + 1) / 8.f - .003f, (f / 8 + 1) / 8.f - .002f};
        static const float w1[3] = {1, .74f, .62f};
        sprite_quad(c, uv, set_fire, w1, .62f, .95f, .55f);
        sprite(add(top, mul(fy, .03f)), .30f, .30f, 1, warm, .7f, .18f, 0, 0);
    }
}
