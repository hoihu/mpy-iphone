// Fire, smoke, sparks, scars; and the iron that flies about.
#include "game.h"

Obj ob[NOBJ];
const float C_FIRE[3] = {1, .46f, .12f}, C_BLUE[3] = {.30f, .66f, 1}, C_WHITE[3] = {1, 1, 1}, C_RED[3] = {1, .10f, .03f}, C_WARM[3] = {1, .74f, .42f}, C_GREEN[3] = {.25f, 1, .5f};

enum { P_SPARK_, P_SMOKE_, P_GLINT, P_EMBER, P_PANE, P_DUST };
typedef struct { int k; v3 p, v; float life, max, size, grow, alpha, rot, vr, drag; float rgb[3]; } Part;
#define NPART 520
static Part pt[NPART];
static int npt;
static struct { v3 p, n; float size, rot, alpha, age; int f; } dec[90];
static int ndec;
static struct { v3 p; float t, dur, size, light; int which, flip; } bm[14];
static struct { v3 p; float rgb[3], reach, t, max; } lt[24];
static struct { v3 a, b; float w, t, max, rgb[3]; int seed, tracer; } arc[40];
static struct { v3 p; float t, max, size; } wav[4];
static int m_shard[6], m_junk, m_slug, m_mine, m_plate, m_shield, m_cell, m_bplate;

void fx_load(void) {
    for (int i = 0; i < 6; i++) { char b[16]; snprintf(b, sizeof b, "shard%d", i); m_shard[i] = mesh_id(b); }
    m_junk = mesh_id("junk"); m_slug = mesh_id("slug"); m_mine = mesh_id("mine"); m_plate = mesh_id("plate_side"); m_shield = mesh_id("shield"); m_cell = mesh_id("cell"); m_bplate = mesh_id("boss_plate");
}
void fx_clear(void) {
    npt = ndec = 0;
    memset(bm, 0, sizeof bm); memset(lt, 0, sizeof lt); memset(arc, 0, sizeof arc); memset(wav, 0, sizeof wav); memset(ob, 0, sizeof ob);
}

static Part *part(int k, v3 p, v3 v, float life, float size, const float rgb[3]) {
    int i = npt < NPART ? npt++ : rndi(&G.r, NPART);
    pt[i] = (Part){.k = k, .p = p, .v = v, .life = life, .max = life, .size = size, .alpha = 1, .rot = gr(0, 6.28f)};
    memcpy(pt[i].rgb, rgb, 12);
    return &pt[i];
}
void fx_sparks(v3 p, v3 n, int k, float speed, const float rgb[3]) {
    for (int i = 0; i < k; i++) {
        v3 d = norm(mad(gdir(), n, 1.05f));
        part(P_SPARK_, p, mul(d, speed * gr(.25f, 1.25f)), gr(.18f, .75f), gr(.010f, .022f), rgb);
    }
}
void fx_smoke(v3 p, float size, float alpha, float life) {
    float g = gr(.10f, .22f), c[3] = {g, g, g * 1.05f};
    Part *q = part(P_SMOKE_, p, V(gr(-.25f, .25f), gr(.2f, .7f), gr(-.25f, .25f)), life * gr(.7f, 1.2f), size, c);
    q->grow = size * 1.1f; q->alpha = alpha; q->vr = gr(-.6f, .6f); q->drag = .8f;
}
void fx_glint(v3 p, float size, const float rgb[3], float life) { part(P_GLINT, p, V(0, 0, 0), life, size, rgb)->rot = 0; }
void fx_decal(v3 p, v3 n, float size, int field, float alpha) {
    int i = ndec < 90 ? ndec++ : rndi(&G.r, 90);
    dec[i].p = p; dec[i].n = n; dec[i].size = size; dec[i].rot = gr(0, 6.28f); dec[i].alpha = alpha; dec[i].f = field; dec[i].age = 0;
}
void fx_light(v3 p, float r, float g, float b, float reach, float life) {
    int k = 0;
    for (int i = 0; i < 24; i++) { if (lt[i].t <= 0) { k = i; break; } if (lt[i].t < lt[k].t) k = i; }
    lt[k].p = p; lt[k].rgb[0] = r; lt[k].rgb[1] = g; lt[k].rgb[2] = b; lt[k].reach = reach; lt[k].t = lt[k].max = life;
}
void fx_arc(v3 a, v3 b, float w, const float rgb[3], float life) {
    int k = 0;
    for (int i = 0; i < 40; i++) { if (arc[i].t <= 0) { k = i; break; } if (arc[i].t < arc[k].t) k = i; }
    arc[k].a = a; arc[k].b = b; arc[k].w = w; memcpy(arc[k].rgb, rgb, 12); arc[k].t = arc[k].max = life; arc[k].seed = (int)rnd32(&G.r); arc[k].tracer = 0;
}
void fx_tracer(v3 a, v3 b, const float rgb[3]) {
    fx_arc(a, b, .05f, rgb, .07f);
    int k = 0;
    for (int i = 0; i < 40; i++) if (arc[i].t == .07f) k = i;
    arc[k].tracer = 1;
}
void fx_glass(const Window *w) {
    v3 u = sub(w->c[1], w->c[0]), h = sub(w->c[3], w->c[0]);
    for (int i = 0; i < 90; i++) {
        v3 p = mad(mad(w->c[0], u, gr(0, 1)), h, gr(0, 1));
        Part *q = part(P_PANE, p, mad(mul(gdir(), gr(.5f, 3)), w->n, gr(-9, 1.5f)), gr(.8f, 2.2f), gr(.04f, .16f), C_BLUE);
        q->vr = gr(-9, 9);
    }
}

void fx_at(const char *name, v3 p, float loud, float pitch) {
    float d = len(sub(p, G.p));
    loud *= 1 / (1 + d * d * .010f);
    if (loud > .02f) plat_fx(name, loud, pitch - G.slow * 7);
}

// ---------------------------------------------------------------- explosions

void fx_boom(v3 p, float size, int mine) {
    int k = 0;
    for (int i = 0; i < 14; i++) { if (bm[i].dur <= 0) { k = i; break; } if (bm[i].t / bm[i].dur > bm[k].t / bm[k].dur) k = i; }
    for (int q = 0; q < (size > 2.6f ? 3 : 1); q++) {
        bm[k].p = q ? add(p, mul(gdir(), size * .32f)) : p; bm[k].t = q ? -.06f * q : 0; bm[k].dur = gr(1.25f, 1.6f) * (size > 2 ? 1.25f : 1); bm[k].size = size * 1.55f * (q ? .7f : 1); bm[k].which = rndi(&G.r, 2); bm[k].flip = rndi(&G.r, 2);
        k = (k + 1) % 14;
    }
    fx_light(p, 8 * size, 3.7f * size, 1.1f * size, 5 + size * 3.4f, .60f);
    fx_light(p, 2.4f * size, .8f * size, .2f * size, 4 + size * 2, 1.3f);
    fx_glint(p, size * 3.4f, C_WARM, .16f);
    fx_sparks(p, V(0, .5f, 0), (int)(26 + size * 16), 7 + size * 2.5f, C_FIRE);
    fx_sparks(p, V(0, .3f, 0), 12, 13 + size * 2, C_WARM);
    for (int i = 0; i < 6 + size * 3; i++) {                  // embers that hang about
        Part *e = part(P_EMBER, add(p, mul(gdir(), size * .4f)), mul(gdir(), gr(.5f, 3.4f)), gr(1.2f, 3.2f), gr(.012f, .03f), C_FIRE);
        e->drag = 1.4f;
    }
    for (int i = 0; i < 3; i++) { fx_smoke(add(p, mul(gdir(), size * .4f)), size * gr(.7f, 1.0f), .42f, 3.2f); pt[npt - 1].drag = 1.1f; pt[npt - 1].rgb[0] *= .55f; }
    for (int i = 0; i < 4; i++) if (wav[i].t <= 0 || i == 3) { wav[i].p = p; wav[i].t = wav[i].max = .55f; wav[i].size = size; break; }
    // scars on what is near
    static const v3 way[6] = {{0, -1, 0}, {1, 0, 0}, {-1, 0, 0}, {0, 0, 1}, {0, 0, -1}, {0, 1, 0}};
    for (int i = 0; i < 6; i++) { v3 n; float d = ray(p, way[i], size * 1.1f, &n); if (d < size * 1.05f) fx_decal(mad(p, way[i], d), n, size * 2.1f * (1.2f - d / size * .6f), S_SCORCH, .85f); }
    float dist = len(sub(p, G.p));
    G.shake = maxf(G.shake, clampf(size * 1.5f / (1 + dist * .38f), 0, 1.4f));
    G.noise = maxf(G.noise, .4f);
    fx_at(size > 2 ? "bigblast" : "blast", p, 1, gr(-2, 2));
    if (dist < 14) plat_buzz((int)(60 + size * 60), clampf(1.4f * size / (2 + dist), .15f, 1));
    // harm: machines, you, and what else can go up
    float R = size * 1.7f, D0 = 46 * size;
    for (int i = 0; i < NFOE; i++) if (foe[i].used && foe[i].dying <= 0) {
        v3 d = sub(foe_mid(&foe[i]), p); float l = maxf(len(d) - foe_size(&foe[i]), 0);
        if (l < R && clear_(p, foe_mid(&foe[i]))) foe_hit(&foe[i], D0 * (1 - l / R * .8f), foe_mid(&foe[i]), norm(d), 2);
    }
    float l = len(sub(V(G.p.x, G.p.y + 1, G.p.z), p));
    if (l < R && clear_(p, V(G.p.x, G.p.y + 1.2f, G.p.z))) hurt((mine ? 10 : 24) * sqrtf(size) * (1 - l / R), p);
    for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].st != OS_HELD) {
        v3 d = sub(ob[i].p, p); float q = len(d);
        if (q > R * 1.4f) continue;
        if ((ob[i].kind == O_CELL || ob[i].kind == O_MINE) && q < R && q > .05f) { if (ob[i].t >= 0) ob[i].t = -gr(.10f, .28f); }     // they follow
        else if (ob[i].st == OS_FREE) { ob[i].v = add(ob[i].v, mul(add(norm(d), V(0, .5f, 0)), 7 * (1 - q / R / 1.4f))); ob[i].rest = 0; }
    }
    int z = zone_at(p.x, p.z);
    if (z >= 0) for (int i = 0; i < Z[z].nwin; i++) if (Z[z].win[i].breach <= 0) { v3 n = Z[z].win[i].n; float q = fabsf(dot(sub(p, Z[z].win[i].mid), n)); if (q < size * 1.2f && len(sub(p, Z[z].win[i].mid)) < 4 + size) { Z[z].win[i].hp -= size * 1.8f; Z[z].win[i].crack = 1; } }
    // wreckage
    int num = (int)(2 + size * 2.2f);
    for (int i = 0; i < num; i++) {
        Obj *o = obj_new(rndf(&G.r) < .25f ? O_JUNK : O_SHARD, add(p, mul(gdir(), .15f * size)), add(mul(gdir(), gr(2.5f, 8.5f)), V(0, gr(1, 4), 0)));
        if (o) { o->heat = 1.3f; o->smoke = gr(.4f, 1.4f); }
    }
}

// ---------------------------------------------------------------- things of iron

Obj *obj_new(int kind, v3 p, v3 v) {
    int k = -1;
    for (int i = 0; i < NOBJ; i++) if (!ob[i].used) { k = i; break; }
    if (k < 0) {                                             // the oldest bit of wreckage goes
        float t = -1;
        for (int i = 0; i < NOBJ; i++) if (ob[i].kind <= O_JUNK && ob[i].st == OS_FREE && ob[i].t > t) { t = ob[i].t; k = i; }
        if (k < 0) return NULL;
    }
    static const float R[O_KINDS] = {.11f, .13f, .07f, .24f, .34f, .62f, .30f, .70f}, DM[O_KINDS] = {34, 42, 38, 0, 85, 130, 0, 150}, HP[O_KINDS] = {1, 1, 1, 14, 1, 1, 10, 1};
    Obj *o = &ob[k];
    *o = (Obj){.used = 1, .kind = kind, .st = OS_FREE, .p = p, .v = v, .w = mul(gdir(), gr(2, 13)), .r = m4spin(gdir(), gr(0, 6)), .rad = R[kind], .dmg = DM[kind], .hp = HP[kind], .from = -1};
    o->mesh = kind == O_SHARD ? m_shard[rndi(&G.r, 6)] : kind == O_JUNK ? m_junk : kind == O_SLUG ? m_slug : kind == O_MINE ? m_mine : kind == O_PLATE ? m_plate : kind == O_SHIELD ? m_shield : kind == O_BPLATE ? m_bplate : m_cell;
    o->life = kind <= O_JUNK ? gr(24, 40) : 1e9f;
    return o;
}
void obj_boom(Obj *o) {
    int k = o->kind, mine = o->st == OS_THROWN || o->st == OS_HELD || o->from == -2;
    if (o->st == OS_HELD) G.held--;
    o->used = 0;
    fx_boom(o->p, k == O_CELL ? 2.5f : 1.5f, mine);
}

static void hits_wall(Obj *o, v3 n, float speed) {
    if (speed > 3) fx_at("clang", o->p, clampf(speed / 26, .05f, .7f) * (o->kind == O_SLUG ? .5f : 1), gr(-4, 5) - (o->rad > .3f ? 7 : 0));
    if (speed > 6) { fx_sparks(o->p, n, speed > 12 ? 9 : 4, speed * .35f, C_WARM); if (speed > 14) fx_decal(o->p, n, .22f, S_HIT, .9f); }
}

static void strike_foes(Obj *o, v3 was) {
    for (int i = 0; i < NFOE; i++) {
        Foe *f = &foe[i];
        if (!f->used || f->dying > 0) continue;
        v3 d = sub(o->p, was); float l = len(d), hit; int partn = 0;
        if (l < 1e-4f) continue;
        hit = foe_ray(f, was, mul(d, 1 / l), l + o->rad, o->rad * .8f, &partn);
        if (hit > l + o->rad) continue;
        v3 at = mad(was, d, hit / l);
        if (o->kind == O_MINE || o->kind == O_CELL) { o->p = at; obj_boom(o); return; }
        fx_sparks(at, mul(norm(d), -1), 22, 8, C_WARM); fx_light(at, 5, 2.6f, 1, 5, .12f);
        fx_at("crunch", at, .9f, gr(-3, 3));
        float dmg = o->dmg * (G.surge > 0 ? 1.4f : 1);
        G.returned++;
        foe_hit(f, dmg, at, norm(d), 1);
        // the heavy ones go on through
        if (o->rad > .3f && dmg > 60 && o->t < 2 && f->dying > 0) { o->v = mul(o->v, .8f); continue; }
        o->st = OS_FREE; o->v = add(mul(o->v, -.12f), V(gr(-2, 2), gr(1, 4), gr(-2, 2))); o->heat = .9f; o->life = gr(14, 24); o->t = 0;
        return;
    }
}

static void objs_step(float dt) {
    v3 eye = V(G.p.x, G.p.y + G.eye, G.p.z), hold = add(mad(eye, g_fwd, 1.95f), mul(g_up, -.12f));
    int nh = 0;
    for (int i = 0; i < NOBJ; i++) {
        Obj *o = &ob[i];
        if (!o->used) continue;
        if (o->t < 0) { o->t += dt; if (o->t >= 0) { o->from = -2; obj_boom(o); } else if (o->st == OS_FIXED) o->heat = 1; if (!o->used) continue; } else o->t += dt;
        if (o->kind == O_SHARD || o->kind == O_JUNK) { o->life -= dt; if (o->life < 0 && o->st == OS_FREE) { o->used = 0; continue; } }
        o->heat = maxf(0, o->heat - dt * (o->st == OS_HELD ? .5f : .33f));
        if (o->st == OS_FIXED) continue;
        v3 was = o->p;
        if (o->st == OS_HELD) {
            float a = G.ringa + 6.2832f * nh / maxi(G.held, 1), rr = .52f + .016f * G.held + (o->rad > .3f ? .24f : 0);
            nh++;
            v3 want = add(hold, add(mul(g_right, cosf(a) * rr * 1.25f), mul(g_up, sinf(a) * rr * .85f)));
            o->p = lerp3(o->p, want, 1 - expf(-dt * 16)); o->v = mul(sub(o->p, was), 1 / maxf(dt, .001f));
            o->r = m4mul(m4spin(norm(o->w), dt * 3), o->r);
            continue;
        }
        if (o->st == OS_PULL) {
            v3 d = sub(hold, o->p); float l = len(d), pull = (o->rad > .3f ? 26 : 48) * (G.surge > 0 ? 1.8f : 1);
            o->v = add(mul(o->v, expf(-dt * 4)), mul(norm(d), pull * dt * (1 + 2 / (l + .4f))));
            if (!G.mag || l > 19) { o->st = OS_FREE; o->from = -1; }
            else if (l < 1.0f + o->rad) {
                if (G.held < 12) {
                    o->st = OS_HELD; G.held++; G.magflash = 1; G.energy = minf(100, G.energy + 2.5f);
                    plat_fx("catch", clampf(.35f + o->rad, 0, .8f), G.held * 1.0f - 4); plat_buzz(18, .35f); fx_light(o->p, .5f, 1.1f, 2, 3, .15f);
                    if (G.held == 8) score(50, "FULL RING", o->p);
                } else o->st = OS_FREE;
            }
        }
        // what falls, falls; in a surge of the star it rises
        float g = o->st == OS_FREE ? 9.8f : o->st == OS_THROWN ? (o->rad > .3f ? 1.2f : .6f) : 0;
        if (G.surge > 0 && o->st == OS_FREE && o->kind != O_CELL) { g = -1.1f * clampf(G.surge, 0, 1) * (o->p.y < 1.8f + (i % 7) * .35f ? 1 : -1.4f); o->v = mul(o->v, expf(-dt * 1.2f)); o->rest = 0; if (o->rest <= 0 && rndf(&G.r) < dt) o->w = mul(gdir(), 2.5f); }
        if (o->kind == O_MINE && o->st == OS_FREE && o->from >= 0) {      // it seeks you
            v3 d = sub(V(G.p.x, G.p.y + 1.0f, G.p.z), o->p); float l = len(d);
            int stun = G.surge > 2.4f;
            if (!stun && G.state == ST_PLAY) {
                v3 way = d;
                int z = zone_at(o->p.x, o->p.z);
                if (z >= 0 && !clear_(o->p, V(G.p.x, G.p.y + 1.0f, G.p.z))) { way = flow_dir(z, o->p); way.y = (1.3f - o->p.y); }
                o->v = add(mul(o->v, expf(-dt * 1.5f)), mul(norm(way), dt * (6.4f + G.loop)));
                o->p.y += sinf(G.time * 4 + i) * dt * .2f;
                g = 0;
                o->heat = maxf(o->heat, l < 4 ? .5f + .5f * sinf(G.time * (26 - l * 4)) : 0);
                o->smoke -= dt; if (o->smoke <= 0) { o->smoke = clampf(l * .09f, .10f, .8f); fx_at("beep", o->p, .4f, clampf(8 - l, 0, 8)); }
                if (l < 1.15f) { o->from = -1; obj_boom(o); continue; }
            }
        }
        o->v.y -= g * dt;
        o->p = mad(o->p, o->v, dt);
        // a broken window: out it goes
        int z = zone_at(o->p.x, o->p.z);
        if (z < 0) {
            int out = 0;
            for (int q = 0; q < NZONE && !out; q++) for (int w = 0; w < Z[q].nwin; w++) if (Z[q].win[w].breach > 0 && Z[q].win[w].breach < 5.2f && len(sub(o->p, Z[q].win[w].mid)) < 4.5f) out = 1;
            if (out) { if (len(sub(o->p, G.p)) > 30) o->used = 0; if (o->used && o->t > 6) o->used = 0; if (o->used) continue; }
        }
        // against walls, floors, crates
        float sp = len(o->v);
        if (inside(V(o->p.x, o->p.y - (o->v.y < 0 ? o->rad * .4f : -o->rad * .3f), o->p.z))) {
            v3 n = V(0, 1, 0); v3 d = sub(o->p, was); float l = len(d);
            if (l > 1e-5f && !inside(was)) { float t = ray(was, mul(d, 1 / l), l + o->rad, &n); if (t > l + o->rad - .001f) n = V(0, o->v.y > 0 ? -1 : 1, 0); }
            if (o->st == OS_SHOT) { hits_wall(o, n, sp); fx_light(was, 2, .9f, .3f, 3, .08f); o->st = OS_FREE; o->life = gr(8, 14); }
            if (o->st == OS_THROWN) {
                if (o->kind == O_MINE || o->kind == O_CELL) { o->p = was; obj_boom(o); continue; }
                hits_wall(o, n, sp * 1.3f); G.shake = maxf(G.shake, .08f); o->st = OS_FREE; o->life = gr(14, 22);
                int zz = zone_at(was.x, was.z);
                if (zz >= 0) for (int w = 0; w < Z[zz].nwin; w++) { Window *q = &Z[zz].win[w]; if (q->breach <= 0 && fabsf(dot(sub(was, q->mid), q->n)) < 1.2f && len(sub(was, q->mid)) < 3.4f) { q->hp -= 2; q->crack = 1; } }
            } else if (sp > 2.5f) hits_wall(o, n, sp);
            o->p = was;
            float vn = dot(o->v, n);
            if (vn < 0) { o->v = mad(o->v, n, -vn * 1.36f); o->v = mul(o->v, .70f); o->w = mul(gdir(), minf(sp * 2.2f, 14)); }
            if (n.y > .5f && len(o->v) < 1.1f) { o->v = V(0, 0, 0); o->rest += dt; if (o->rest > .1f) o->w = mul(o->w, expf(-dt * 12)); }
            if (inside(o->p)) { o->p.y += dt * 2; if (o->p.y > 14 || zone_at(o->p.x, o->p.z) < 0) o->used = 0; }
        }
        if (o->st == OS_SHOT) {
            v3 d = sub(V(G.p.x, G.p.y + 1.15f, G.p.z), o->p); d.y *= .55f;
            if (dot(d, d) < .42f * .42f && G.dash <= 0) { hurt(o->dmg, sub(o->p, o->v)); fx_sparks(o->p, norm(o->v), 8, 4, C_WARM); o->st = OS_FREE; o->v = mul(o->v, -.1f); o->life = 8; }
            if (o->t > 8) o->used = 0;
        }
        if (o->st == OS_THROWN) { strike_foes(o, was); if (!o->used) continue; if (o->t > 5) o->st = OS_FREE; }
        float w = len(o->w);
        if (o->st == OS_SHOT || (o->st == OS_THROWN && o->kind == O_SLUG)) o->r = m4look(V(0, 0, 0), o->v, V(0, 1, 0));
        else if (w > .05f) o->r = m4mul(m4spin(mul(o->w, 1 / w), w * dt), o->r);
        if (o->kind <= O_JUNK && o->smoke > 0) { o->smoke -= dt; if (rndf(&G.r) < dt * 11) fx_smoke(o->p, .16f, .35f, .9f); }
    }
}

// ---------------------------------------------------------------- a step

void fx_step(float dt, float real) {
    objs_step(dt);
    v3 suck = {0}; int sw = 0;
    int z = G.zone;
    for (int i = 0; i < Z[z].nwin; i++) if (Z[z].win[i].breach > 0 && Z[z].win[i].breach < 5) { suck = Z[z].win[i].mid; sw = 1; }
    for (int i = 0; i < npt;) {
        Part *p = &pt[i];
        p->life -= dt;
        if (p->life <= 0) { *p = pt[--npt]; continue; }
        float g = p->k == P_SPARK_ || p->k == P_PANE ? 8.5f : 0;
        if (G.surge > 0) g = p->k == P_SPARK_ ? 0 : g * -.1f;
        p->v.y -= g * dt;
        if (p->drag) p->v = mul(p->v, expf(-dt * p->drag));
        if (sw && p->k != P_GLINT) { v3 d = sub(suck, p->p); float l = len(d); p->v = add(p->v, mul(norm(d), dt * 120 / (l + 2))); }
        v3 was = p->p;
        p->p = mad(p->p, p->v, dt);
        if (p->k == P_SPARK_ || p->k == P_PANE || p->k == P_EMBER) if (inside(p->p) && zone_at(p->p.x, p->p.z) >= 0) { p->p = was; if (p->p.y < .2f || solid(p->p.x, p->p.z) > 0) p->v = V(p->v.x * .5f, fabsf(p->v.y) * .4f, p->v.z * .5f); else p->v = mul(p->v, -.35f); }
        p->rot += p->vr * dt; p->size += p->grow * dt;
        i++;
    }
    for (int i = 0; i < 14; i++) if (bm[i].dur > 0) { bm[i].t += dt; if (bm[i].t > bm[i].dur) bm[i].dur = 0; }
    for (int i = 0; i < 24; i++) if (lt[i].t > 0) lt[i].t -= dt;
    for (int i = 0; i < 40; i++) if (arc[i].t > 0) arc[i].t -= real;
    for (int i = 0; i < 4; i++) if (wav[i].t > 0) wav[i].t -= dt;
    for (int i = 0; i < ndec; i++) dec[i].age += dt;
}

void fx_waves(float w[2][4]) {
    memset(w, 0, 32);
    int k = 0;
    for (int i = 0; i < 4 && k < 2; i++) if (wav[i].t > 0) {
        float x, y, a = 1 - wav[i].t / wav[i].max, d = len(sub(wav[i].p, g_cam.p));
        if (!project(wav[i].p, &x, &y)) continue;
        w[k][0] = x; w[k][1] = y; w[k][2] = .03f + (1 - (1 - a) * (1 - a)) * wav[i].size * 1.5f / (d + .8f); w[k][3] = .085f * (1 - a) * (1 - a) * clampf(wav[i].size * 2.4f / (d + 1), 0, 1); k++;
    }
}

// ---------------------------------------------------------------- drawing

void fx_draw(void) {
    for (int i = 0; i < NOBJ; i++) {
        const Obj *o = &ob[i];
        if (!o->used) continue;
        v3 d = sub(o->p, g_cam.p); float dist = len(d);
        if (dot(d, g_fwd) < -o->rad * 2 || (o->kind <= O_JUNK && dist > 24)) continue;
        if (zone_at(o->p.x, o->p.z) >= 0 && !zone_seen(zone_at(o->p.x, o->p.z))) continue;
        Look l = PLAIN;
        l.heat = clampf(o->heat, 0, 1);
        if (o->kind == O_SLUG) l.glow = o->st == OS_SHOT ? 1.4f : o->st == OS_FREE ? .12f : .5f;
        m4 m = m4at(o->r, o->p);
        if (o->kind == O_CELL && o->st == OS_FIXED) m = m4trans(o->p);
        // (large things are drawn smaller while they are held: one wants to see past them)
        if (o->st == OS_HELD && o->rad > .25f) m = m4mul(m, m4scale(o->kind == O_BPLATE ? .28f : o->kind == O_SHIELD ? .42f : .6f));
        if (o->kind == O_BPLATE) m = m4mul(m, m4trans(V(0, 0, -1.4f)));
        draw_mesh(o->mesh, &m, o->st == OS_FIXED ? add(o->p, V(0, .6f, 0)) : o->p, &l);
        if (o->st == OS_SHOT) {
            sprite(o->p, .62f, .62f, S_GLOW, C_FIRE, 2.2f, .9f, 0, 0);
            sprite_line(mad(o->p, o->v, -.055f), o->p, .11f, S_SPARK, C_FIRE, 2.4f, .8f, 0);
            if (dist < 9) scene_light(o->p, .8f, .34f, .08f, 2.6f);
        }
        if (o->st == OS_THROWN) sprite_line(mad(o->p, o->v, -.045f), o->p, o->rad * 1.4f, S_SPARK, C_BLUE, 2.0f, .75f, 0);
        if ((o->st == OS_HELD || o->st == OS_PULL)) { sprite(o->p, o->rad * 5 + .2f, o->rad * 5 + .2f, S_GLOW, C_BLUE, 1.1f, .42f, 0, 0); if (rndf(&G.r) < .22f / maxi(G.held, 3)) fx_arc(muzzle(), o->p, .055f, C_BLUE, .07f); }
        if (o->kind == O_MINE) sprite(o->p, .95f, .95f, S_GLOW, C_RED, .9f + o->heat, .45f, 0, 0);
        if (o->kind == O_CELL && o->t < 0) sprite(add(o->p, V(0, .5f, 0)), 2, 2, S_GLOW, C_FIRE, 2, .8f, 0, 0);
        // its shadow
        float fl = solid(o->p.x, o->p.z), h = o->p.y - (fl > 50 ? 0 : fl);
        if (h < 2.2f && dist < 14 && o->kind != O_CELL) sprite_flat(V(o->p.x, o->p.y - h, o->p.z), V(0, 1, 0), o->rad * 3.2f + h * .3f, S_SHADOW, C_WHITE, 0, .55f * (1 - h / 2.2f), 1, 0);
    }
    for (int i = 0; i < ndec; i++) if (dot(sub(dec[i].p, g_cam.p), g_fwd) > 0) {
        float hot = dec[i].f == S_SCORCH ? 1 - dec[i].age * .5f : 1 - dec[i].age * 1.3f;
        sprite_flat(dec[i].p, dec[i].n, dec[i].size, dec[i].f, C_WHITE, dec[i].f == S_HIT ? .4f : 1, dec[i].alpha, 1, dec[i].rot);
        if (hot > 0) sprite_flat(mad(dec[i].p, dec[i].n, .004f), dec[i].n, dec[i].size * (dec[i].f == S_SCORCH ? .8f : .6f), S_GLOW, C_FIRE, 1.6f * hot, .7f * hot, 0, 0);
    }
    for (int i = 0; i < npt; i++) {
        const Part *p = &pt[i]; float a = p->life / p->max, d = len(sub(p->p, g_cam.p));
        if (p->k == P_SPARK_) { float k = maxf(p->size, d * .0016f); sprite_line(mad(p->p, p->v, -.022f), p->p, k * 2.4f, S_SPARK, p->rgb, 1.2f + 3.4f * a, minf(1, a * 2.5f), 0); }
        else if (p->k == P_EMBER) sprite(p->p, maxf(p->size, d * .002f) * 2.4f, maxf(p->size, d * .002f) * 2.4f, S_DOT, p->rgb, 2.6f * a, minf(1, a * 2) * (.6f + .4f * sinf(p->rot * 9 + G.time * 21)), 0, 0);
        else if (p->k == P_GLINT) sprite(p->p, p->size * (1.4f - a * .4f), p->size * (1.4f - a * .4f), S_FLARE, p->rgb, 3.2f * a, a, 0, 0);
        else if (p->k == P_PANE) sprite(p->p, p->size, p->size * .8f, S_CRACK, p->rgb, .9f + (i % 5 == 0) * 2.5f * fabsf(sinf(p->rot * 3)), .7f * minf(1, a * 3), .25f, p->rot);
        else {
            float l[3][4]; light_at(p->p, l);                // smoke is as bright as the place it is in
            float m = maxf(l[0][3], maxf(l[1][3], l[2][3])) + .02f, c[3] = {maxf(l[0][3], 0) / m, maxf(l[1][3], 0) / m, maxf(l[2][3], 0) / m};
            for (int e = 0; e < 3; e++) c[e] = c[e] * .7f + .3f;
            sprite(p->p, p->size, p->size, i & 1 ? S_SMOKE : S_SMOKE2, c, clampf(m * g_exposure * p->rgb[0] * 4.2f, .02f, .55f), p->alpha * smooth(p->max > 2 ? .10f : 0, p->max > 2 ? .5f : .25f, 1 - a) * smooth(0, .7f, a), 1, p->rot);
        }
    }
    for (int i = 0; i < 14; i++) if (bm[i].dur > 0 && bm[i].t >= 0) {
        float a = bm[i].t / bm[i].dur, fr = 62 * powf(a, .72f), hot = 1 - smooth(.18f, .46f, a);
        sprite_boom(add(bm[i].p, V(0, bm[i].size * .10f * a, 0)), bm[i].size * (1 + .15f * a), bm[i].which, fr, .72f + .45f * hot, 1 - smooth(.72f, 1, a) , bm[i].flip);
        if (hot > .02f) sprite(bm[i].p, bm[i].size * 2.1f, bm[i].size * 2.1f, S_GLOW, C_FIRE, .9f * hot, .5f * hot, 0, 0);
        // the floor under it shines back
        float fl = solid(bm[i].p.x, bm[i].p.z);
        if (fl < 50 && hot > .02f) sprite_flat(V(bm[i].p.x, fl, bm[i].p.z), V(0, 1, 0), bm[i].size * 2.6f, S_GLOW, C_FIRE, .9f * hot, .6f * hot, 0, 0);
    }
    for (int i = 0; i < 24; i++) if (lt[i].t > 0) { float a = lt[i].t / lt[i].max; a *= a; scene_light(lt[i].p, lt[i].rgb[0] * a, lt[i].rgb[1] * a, lt[i].rgb[2] * a, lt[i].reach); }
    for (int i = 0; i < 40; i++) if (arc[i].t > 0) {
        float a = arc[i].t / arc[i].max;
        if (arc[i].tracer) { sprite_line(arc[i].a, arc[i].b, arc[i].w * 1.6f, S_TRAIL, arc[i].rgb, 2.6f * a, a, 0); continue; }
        v3 d = sub(arc[i].b, arc[i].a); float l = len(d); int n = clampf(l / (arc[i].w * 9) + 1, 1, 7);
        Rng r = {(uint32_t)arc[i].seed + (uint32_t)(G.real * 30) * 7919u + 1};
        v3 was = arc[i].a;
        for (int k = 1; k <= n; k++) {
            v3 q = mad(arc[i].a, d, (float)k / n);
            if (k < n) q = add(q, mul(V(rndr(&r, -1, 1), rndr(&r, -1, 1), rndr(&r, -1, 1)), arc[i].w * 1.1f));
            sprite_line(was, q, arc[i].w * rndr(&r, 1.5f, 2.8f), S_ARC, arc[i].rgb, 2.1f, minf(1, a * 1.5f) * .85f, 0);
            was = q;
        }
    }
    static const float hot[3] = {1, .8f, .55f};
    for (int i = 0; i < 4; i++) if (wav[i].t > 0) { float a = 1 - wav[i].t / wav[i].max; sprite(wav[i].p, wav[i].size * 5 * sqrtf(a), wav[i].size * 5 * sqrtf(a), S_RING, hot, .8f, .30f * (1 - a) * (1 - a), 0, 0); }
}
