// The game: your steps, your gun, your magnet; the star's pulse; what comes when.
#include "game.h"

Game G;
static int m_gun, m_prong, m_coil, m_door, m_med, m_ring;
static struct { v3 p; float t; int used; } med[6];
#define MBX 1196.f
#define MBY 556.f
#define MBR 112.f

// machines by hall and wave: watchers, walkers, wardens, mines
static const uint8_t WAVE[4][4][4] = {
    {{3, 0, 0, 0}, {3, 1, 0, 0}, {2, 2, 0, 3}, {5, 2, 0, 0}},
    {{4, 1, 0, 0}, {0, 3, 0, 3}, {3, 0, 1, 2}, {4, 2, 1, 0}},
    {{5, 0, 1, 0}, {0, 4, 0, 4}, {6, 0, 2, 0}, {3, 3, 2, 3}},
    {{9, 9, 9, 9}, {0}, {0}, {0}}};
static const char *HALL[4] = {"DOCKING BAY", "ASSEMBLY", "OBSERVATORY", "REACTOR"};
static const char *ENTER[4] = {"HALCYON: THE MACHINES TOOK THE STATION. TAKE IT BACK.", "HALCYON: THEY SEE BY OUR LAMPS. TAP TO SHOOT THEM OUT.",
                               "HALCYON: THAT GLASS IS OLD. AND SPACE IS HUNGRY.", "ATLAS: LITTLE SCRAP OF FLESH. COME CLOSER."};

void game_say(const char *s, int kind, float secs) { snprintf(G.msg, sizeof G.msg, "%s", s); G.msgk = kind; G.msgt = secs; }
void game_big(const char *s) { snprintf(G.big, sizeof G.big, "%s", s); G.bigt = 2.8f; }
void score(int n, const char *why, v3 at) {
    (void)at;
    G.combot = 4.5f; G.combo++; G.maxcombo = maxi(G.maxcombo, G.combo);
    int m = mini(1 + G.combo / 4, 8);
    G.score += n * m;
    snprintf(G.pop, sizeof G.pop, m > 1 ? "%s +%d x%d" : "%s +%d", why, n, m); G.popt = 1.5f;
    if (G.combo % 4 == 0 && m <= 8 && G.combo <= 28) plat_fx("combo", .5f, m * 2 - 4);
}
void hurt(float n, v3 from) {
    if (G.state != ST_PLAY || G.dash > 0 || G.end > 0) return;
    G.hull -= n; G.hurtt = 0; G.hurt = clampf(G.hurt + n * .035f, 0, 1);
    v3 d = sub(from, G.p); G.hurtyaw = atan2f(d.x, -d.z); G.hurtshow = 1.2f;
    if (n > 2) { G.shake = maxf(G.shake, n * .022f); plat_fx("hurt", clampf(.3f + n * .03f, 0, 1), gr(-2, 1)); plat_buzz(70, .7f); }
    if (G.hull <= 0) { G.hull = 0; G.state = ST_DEAD; G.st = 0; G.slowt = 1.4f; plat_fx("down", 1, 0); plat_buzz(500, 1); G.mag = 0; }
}
v3 muzzle(void) { return add(add(V(G.p.x, G.p.y + G.eye, G.p.z), mul(g_fwd, .62f)), add(mul(g_right, .13f), mul(g_up, -.115f))); }

static void axes(void) {                                     // where one looks, also between pictures
    float cy = cosf(G.yaw), sy = sinf(G.yaw), cp = cosf(G.pitch), sp = sinf(G.pitch);
    g_fwd = V(sy * cp, sp, -cy * cp); g_right = V(cy, 0, sy); g_up = cross(g_right, g_fwd);
}
static v3 eyep(void) { return V(G.p.x, G.p.y + G.eye, G.p.z); }

void game_room(int room) {
    fx_clear(); foes_clear(); memset(med, 0, sizeof med);
    level_reset();
    G.room = room; G.wave = 0; G.cleared = 0; G.nqueue = 0; G.wavet = 0; G.held = 0; G.mag = 0; G.end = 0; G.coreheat = 0;
    G.hull = 100; G.energy = 100; G.hurt = 0; G.surge = 0; G.surget = room == 3 ? 24 : 34; G.warned = 0; G.combo = 0; G.base = G.score; G.dark = 0; G.slow = G.slowt = 0; G.ripfoe = -1;
    G.state = ST_PLAY; G.st = 0; G.v = V(0, 0, 0); G.pitch = 0; G.eye = 1.62f;
    for (int r = 0; r < 4; r++) for (int i = 0; i < Z[r * 2].ncell; i++) { Obj *o = obj_new(O_CELL, V(Z[r * 2].cell[i][0], 0, Z[r * 2].cell[i][1]), V(0, 0, 0)); if (o) o->st = OS_FIXED; }
    static const float AT[4][3] = {{0, -1.6f, 0}, {10.75f, -27.6f, 0}, {-6.25f, -52.4f, 0}, {-28.25f, -72.4f, 0}};
    G.p = V(AT[room][0], 0, AT[room][1]); G.yaw = AT[room][2];
    G.zone = zone_at(G.p.x, G.p.z);
    G.bigt = G.msgt = G.popt = 0;
    if (room) { D[room * 2 - 1].locked = 0; G.wave = -1; } else { G.wavet = 4.2f; game_big(HALL[0]); game_say(ENTER[0], 0, 5); }
}
void game_new(int loop, int sc) {
    uint32_t s = G.r.s;
    int best = G.best; float real = G.real;
    memset(&G, 0, sizeof G);
    G.r.s = s ? s : 12345; G.best = best; G.real = real; G.loop = loop; G.score = sc;
    game_room(0);
}

// ---------------------------------------------------------------- what comes when

static void enter_hall(void) {
    int r = G.room;
    D[r * 2 - 1].locked = 1; G.wave = 0; G.wavet = r == 3 ? 4.5f : 2.6f;
    game_big(HALL[r]); game_say(ENTER[r], r == 3, 5.5f);
    G.surget = r == 3 ? 22 : 30;
    plat_fx("lock", .8f, 0);
}
static void waves(float dt) {
    int alive = 0, mines = 0;
    for (int i = 0; i < NFOE; i++) alive += foe[i].used;
    for (int i = 0; i < NOBJ; i++) mines += ob[i].used && ob[i].kind == O_MINE && ob[i].from >= 0 && ob[i].st == OS_FREE;
    G.left = alive + G.nqueue + mines;
    if (G.wave < 0) {                                        // on the way to the next hall
        const Door *d = &D[G.room * 2 - 1]; float in = d->alongx ? d->z - G.p.z : d->x - G.p.x;
        if (G.zone == G.room * 2 && in > 1.7f) enter_hall();
        return;
    }
    if (G.wavet > 0) {
        G.wavet -= dt;
        if (G.wavet <= 0) {
            const uint8_t *w = WAVE[G.room][G.wave];
            G.nqueue = 0; G.queuet = 0;
            if (G.room == 3) { G.queue[G.nqueue++] = F_BOSS; game_big("ATLAS"); plat_fx("alarm", .28f, -5); }
            else {
                int n[4]; for (int k = 0; k < 4; k++) n[k] = w[k] + (w[k] && G.loop ? mini(G.loop, 2) : 0);
                for (int k = 0; k < 9; k++) for (int q = 0; q < 4; q++) if (k < n[q] && G.nqueue < 24) G.queue[G.nqueue++] = q == 3 ? 100 : q;
            }
        }
        return;
    }
    G.queuet -= dt;
    if (G.nqueue && G.queuet <= 0 && alive < 8) {
        int k = G.queue[0], flying = k == F_WASP || k == 100;
        memmove(G.queue, G.queue + 1, sizeof(int) * --G.nqueue);
        const Zone *z = &Z[G.zone]; v3 p = V((z->x0 + z->x1) / 2, 3, (z->z0 + z->z1) / 2); float far = -1;
        if (k == F_BOSS) p = V(CORE.x, 4.2f, CORE.z + 7.5f);
        else for (int t = 0; t < 12; t++) {
            const Spawn *s = &z->spawn[rndi(&G.r, z->nspawn)];
            if (s->ground == flying) continue;
            float d = len(sub(s->p, G.p)); int free = 1;
            for (int i = 0; i < NFOE; i++) if (foe[i].used && len(V(foe[i].p.x - s->p.x, 0, foe[i].p.z - s->p.z)) < 2) free = 0;
            d = free ? minf(d, 11) + gr(0, 4) : 0;
            if (d > far) { far = d; p = s->p; }
        }
        if (k == 100) { Obj *o = obj_new(O_MINE, p, V(0, 0, 0)); if (o) { o->from = 0; o->smoke = .5f; fx_arc(V(p.x, z->h, p.z), p, .14f, C_BLUE, .35f); fx_at("arrive", p, .6f, 8); } }
        else { if (!flying && k != F_BOSS) p.y = 1.1f; foe_new(k, p); }
        G.queuet = gr(.5f, 1.1f);
        return;
    }
    if (!G.nqueue && !alive && !G.cleared && (mines == 0 || G.room == 3)) {
        if (G.room == 3) { if (G.end <= 0) { G.end = .001f; game_big("STATION SAVED"); game_say("HALCYON: LIGHTS ARE COMING BACK ON. WELCOME HOME.", 0, 6); G.score += 5000; } return; }
        G.wave++;
        if (G.wave > 3 || !(WAVE[G.room][G.wave][0] | WAVE[G.room][G.wave][1] | WAVE[G.room][G.wave][2] | WAVE[G.room][G.wave][3])) {
            G.cleared = 1; D[G.room * 2].locked = 0; D[G.room * 2 + 1].locked = 0;
            game_big("HALL CLEAR"); game_say("HALCYON: THE DOOR IS OPEN. GO ON.", 0, 4); plat_fx("clear", .8f, 0);
            G.score += 500 * (G.room + 1); G.hull = minf(100, G.hull + 60);
        } else {
            G.wavet = 3.4f; char b[32]; snprintf(b, sizeof b, "WAVE %d", G.wave + 1); game_big(b);
            if (G.room == 0 && G.wave == 1) game_say("HALCYON: HOLD THE MAGNET. CATCH THEIR SHELLS. LET GO.", 0, 5);
            if (G.room == 0 && G.wave == 2) game_say("HALCYON: PULL THE ARMOUR OFF THE WALKERS.", 0, 5);
            if (G.room == 1 && G.wave == 2) game_say("HALCYON: A WARDEN. ITS SHIELD IS IRON, TOO.", 0, 5);
        }
    }
    if (G.cleared && zone_at(G.p.x, G.p.z) == G.room * 2 + 1) {      // out: the next hall is the one that counts
        const Door *d = &D[G.room * 2];
        float dx = G.p.x - d->x, dz = G.p.z - d->z;
        if (dx * dx + dz * dz > 6) {
            D[G.room * 2].locked = 1; G.room++; G.wave = -1; G.cleared = 0; G.base = G.score;
            for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].kind != O_CELL && ob[i].st != OS_HELD) ob[i].used = 0;
        }
    }
}

// ---------------------------------------------------------------- the star

static void star(float dt) {
    int room = Z[G.zone].room, fight = G.wave >= 0 && !G.cleared && G.end <= 0;
    if (G.surge > 0) {
        G.surge -= dt;
        if (G.surge <= 0) { G.surge = 0; G.surget = G.room == 3 ? gr(20, 26) : gr(32, 42); G.warned = 0; }
        if (rndf(&G.r) < dt * 3 && room) { v3 a = add(G.p, V(gr(-7, 7), gr(1, 5), gr(-7, 7))); if (!inside(a)) { v3 n; v3 d = gdir(); float l = ray(a, d, 6, &n); fx_arc(a, mad(a, d, l), .10f, C_BLUE, .12f); } }
    } else if (room && fight && G.state == ST_PLAY) {
        G.surget -= dt;
        if (G.surget < 3.2f && !G.warned) { G.warned = 1; game_say("STAR PULSE. EVERYTHING IRON IS YOURS.", 1, 3.2f); plat_fx("warn", .4f, 0); }
        if (G.surget <= 0) {
            G.surge = 6; plat_fx("surge", 1, 0); plat_buzz(400, .6f); G.shake = maxf(G.shake, .5f); G.flash = maxf(G.flash, .35f);
            for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].st == OS_FREE) { ob[i].v = V(gr(-.7f, .7f), gr(1.2f, 2.8f), gr(-.7f, .7f)); ob[i].w = mul(gdir(), 2.5f); }
            for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].st == OS_SHOT) { ob[i].st = OS_FREE; ob[i].v = mul(ob[i].v, .1f); ob[i].life = 12; }
        }
    }
    float t = G.time, base = .07f + .05f * powf(.5f + .5f * sinf(t * 1.9f), 6), s = G.surge > 0 ? clampf((6 - G.surge) * 3, 0, 1) * clampf(G.surge * 1.2f, 0, 1) * (.86f + .14f * sinf(t * 23)) : G.warned && G.surget < 3.2f ? .25f * (1 - G.surget / 3.2f) : 0;
    G.pulse += (maxf(base, s) - G.pulse) * minf(1, dt * 9);
    for (int i = 0; i < NZONE; i++) Z[i].k[2] = i == 6 ? .30f + .04f * sinf(t * 2.1f) + .55f * G.pulse : .80f + 1.05f * G.pulse;
}

// ---------------------------------------------------------------- under the cross

static int lamp_at(v3 o, v3 d, float max, float *dist) {
    const Zone *z = &Z[G.zone]; int b = -1;
    if (d.y < .05f) return -1;
    for (int i = 0; i < z->nlamp; i++) {
        const Lamp *l = &z->lamp[i]; if (l->hp <= 0) continue;
        float t = (l->p.y - .02f - o.y) / d.y; if (t < 0 || t > max + .4f) continue;
        v3 h = mad(o, d, t); float m = .14f + t * .012f;
        if (fabsf(h.x - l->p.x) < l->hx + m && fabsf(h.z - l->p.z) < l->hz + m) { b = i; *dist = t; }
    }
    return b;
}
static int window_at(v3 o, v3 d, float *dist) {
    const Zone *z = &Z[G.zone];
    for (int i = 0; i < z->nwin; i++) {
        const Window *w = &z->win[i]; float dn = dot(d, w->n);
        if (w->breach > 0 || dn > -.02f) continue;
        float t = dot(sub(w->mid, o), w->n) / dn; if (t < 0) continue;
        v3 h = sub(mad(o, d, t), w->c[0]), u = sub(w->c[1], w->c[0]), v = sub(w->c[3], w->c[0]); float a = dot(h, u) / dot(u, u), b = dot(h, v) / dot(v, v);
        if (a > 0 && a < 1 && b > 0 && b < 1) { *dist = t; return i; }
    }
    return -1;
}

static float off_axis(v3 at, float size, float *dist) {      // how far beside the cross, in radians; less than 0: on it
    v3 d = sub(at, eyep()); float l = len(d); *dist = l;
    float c = dot(d, g_fwd) / maxf(l, .01f);
    return c <= 0 ? 9 : acosf(clampf(c, -1, 1)) - atanf(size / maxf(l, .1f));
}
static void look_for(void) {
    G.ttype = 0; G.target = -1;
    float best = .30f, d;
    v3 e = eyep();
    for (int i = 0; i < NFOE; i++) if (foe[i].used && foe[i].dying <= 0) {
        float a = off_axis(foe_mid(&foe[i]), foe_size(&foe[i]) * .8f, &d);
        if (a < best && d < 40 && clear_(e, foe_mid(&foe[i]))) { best = a; G.target = i; G.ttype = 1; G.tdist = d; G.lockt = a; }
    }
    for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].kind == O_MINE && ob[i].st == OS_FREE && ob[i].from >= 0) {
        float a = off_axis(ob[i].p, .24f, &d);
        if (a < best - .02f && d < 22 && clear_(e, ob[i].p)) { best = a; G.target = i; G.ttype = 2; G.tdist = d; G.lockt = a; }
    }
    if (best > .05f) {
        float wall = ray(e, g_fwd, 45, NULL), t; int k;
        for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].kind == O_CELL && ob[i].st == OS_FIXED) { float a = off_axis(add(ob[i].p, V(0, .5f, 0)), .34f, &t); if (a < .01f && t < wall + .4f) { G.ttype = 3; G.target = i; G.tdist = t; G.lockt = a; } }
        if ((k = lamp_at(e, g_fwd, wall, &t)) >= 0) { G.ttype = 4; G.target = k; G.tdist = t; G.lockt = 0; }
        else if ((k = window_at(e, g_fwd, &t)) >= 0 && t < wall + 1.2f && G.ttype != 3) { G.ttype = 5; G.target = k; G.tdist = t; G.lockt = 0; }
    }
}

static void breach(int k) {
    Window *w = &Z[G.zone].win[k];
    w->breach = .001f; w->crack = 1;
    fx_glass(w); fx_light(mad(w->mid, w->n, .8f), 3, 5, 8, 8, .4f);
    plat_fx("glass", 1, 0); plat_fx("vent", 1, 0); plat_buzz(600, .8f); G.shake = maxf(G.shake, 1);
    score(60, "HULL BREACH", w->mid); game_say("HULL BREACH. HOLD ON.", 1, 2.5f);
}

static void fire(int tapped) {
    v3 e = eyep(), d = g_fwd, m = muzzle(), n;
    if (G.shotcool > 0) return;
    G.shotcool = .118f; G.shots++;
    if (G.ttype == 1 && G.lockt < .16f) { Foe *f = &foe[G.target]; int p; if (foe_ray(f, e, d, 60, 0, &p) > 60) d = norm(sub(foe_mid(f), e)); }
    else if (G.ttype == 2 && G.lockt < .16f) d = norm(sub(ob[G.target].p, e));
    d = norm(add(d, mul(gdir(), .006f + G.spread * .012f)));
    G.spread = minf(1, G.spread + .16f); G.recoil = 1; G.muzzle = 1; G.kick += .006f; G.noise = 1.0f; G.coreheat = minf(1, G.coreheat + .05f);
    plat_fx("shot", .62f, gr(-.6f, .6f) - G.slow * 7); plat_buzz(12, .25f);
    fx_light(add(m, mul(g_fwd, .15f)), 1.7f, 2.9f, 4.6f, 6.5f, .07f);
    float t = ray(e, d, 60, &n); int what = 0, who = 0, part = 0, k; float q;
    if (tapped && (k = lamp_at(e, d, t, &q)) >= 0) { what = 4; who = k; t = q; }
    if (tapped && !what && (k = window_at(e, d, &q)) >= 0 && q < t + 1.2f) { what = 5; who = k; t = q; }
    for (int i = 0; i < NFOE; i++) if (foe[i].used && foe[i].dying <= 0) { int p; q = foe_ray(&foe[i], e, d, t, .05f, &p); if (q < t) { t = q; what = 1; who = i; part = p; } }
    for (int i = 0; i < NOBJ; i++) if (ob[i].used && (ob[i].kind == O_MINE || ob[i].kind == O_CELL) && ob[i].st != OS_HELD) {
        v3 c = sub(add(ob[i].p, V(0, ob[i].kind == O_CELL && ob[i].st == OS_FIXED ? .5f : 0, 0)), e); float b = dot(c, d), h = dot(c, c) - b * b, r = ob[i].kind == O_CELL ? .38f : .30f;
        if (b > 0 && h < r * r && b < t) { t = b; what = 2; who = i; }
    }
    v3 at = mad(e, d, t);
    fx_tracer(add(m, mul(d, .2f)), at, C_BLUE);
    if (what == 1) {
        Foe *f = &foe[who];
        if (part == 1) { fx_sparks(at, mad(mul(d, -1), gdir(), .5f), 9, 7, C_WARM); fx_at("ping", at, .7f, gr(0, 6)); fx_light(at, 1.6f, 1, .5f, 2.5f, .06f); foe_hit(f, f->kind == F_BOSS ? .4f : 1.4f, at, d, 0); f->flash = .4f; }
        else { fx_sparks(at, mul(d, -1), 7, 5, C_FIRE); fx_at("hit", at, .6f, gr(-1, 2) + (part == 2 ? 4 : 0)); fx_glint(at, part == 2 ? .7f : .4f, C_WARM, .08f); foe_hit(f, (part == 2 ? 18 : 9) * (f->kind == F_BOSS ? .72f : 1), at, d, 0); }
    } else if (what == 2) {
        Obj *o = &ob[who]; fx_sparks(at, mul(d, -1), 6, 5, C_FIRE); fx_at("ping", at, .5f, 0); o->hp -= 7.1f; o->heat = 1;
        if (o->hp <= 0) { if (o->kind == O_MINE) score(40, "MINE", at); obj_boom(o); }
    } else if (what == 4) {
        Lamp *l = &Z[G.zone].lamp[who]; fx_sparks(at, V(0, -1, 0), 16, 4, C_WARM); fx_at("glass", at, .45f, 9);
        if (lamp_hit(G.zone, who)) {
            fx_sparks(l->p, V(0, -1, 0), 46, 6, C_WARM); fx_light(add(l->p, V(0, -.3f, 0)), 9, 7, 4, 9, .3f); fx_smoke(l->p, .5f, .4f, 2); fx_at("lamp", l->p, 1, 0);
            if (zone_dark(G.zone)) { score(100, "LIGHTS OUT", at); game_say("DARK. THEY SEE ONLY WHAT THEY LIGHT.", 0, 4); }
        }
    } else if (what == 5) {
        Window *w = &Z[G.zone].win[who]; w->hp -= 1.7f; w->crack = clampf(w->crack + .4f, 0, 1); fx_sparks(at, w->n, 8, 3, C_BLUE); fx_at("glass", at, .5f, 5);
    } else { fx_sparks(at, n, 6, 4, C_WARM); fx_decal(at, n, .16f, S_HIT, .95f); fx_smoke(at, .12f, .25f, .7f); if (rndf(&G.r) < .5f) fx_at("chip", at, .5f, gr(-3, 3)); }
}

// ---------------------------------------------------------------- the magnet

static void magnet_on(void) {
    if (G.energy < 8) { plat_fx("empty", .25f, 0); return; }
    G.mag = 1; G.magt = 0; plat_fx("mag", .7f, 0);
    // at the last moment
    float near = 9;
    for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].st == OS_SHOT) { v3 d = sub(eyep(), ob[i].p); float l = len(d); if (l < 3.8f && dot(d, ob[i].v) > 0) near = minf(near, l); }
    if (near < 3.8f) { G.slowt = 1.3f; G.perfect = 1; G.energy = minf(100, G.energy + 30); score(120, "SPLIT SECOND", G.p); plat_fx("slow", .9f, 0); }
}
static void magnet_off(void) {
    G.mag = 0;
    plat_loop(1, "hum", 0, 0);
    if (!G.held) return;
    v3 e = eyep(), aim = mad(e, g_fwd, minf(ray(e, g_fwd, 45, NULL), 45)), tv = {0};
    float size = .2f; int kind = -1;
    if (G.ttype == 1 && G.lockt < .24f) { aim = foe_mid(&foe[G.target]); tv = foe[G.target].v; size = foe_size(&foe[G.target]) * .55f; kind = foe[G.target].kind; }
    else if (G.ttype == 2 && G.lockt < .2f) { aim = ob[G.target].p; tv = ob[G.target].v; }
    int n = 0; float heavy = 0;
    for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].st == OS_HELD) {
        Obj *o = &ob[i]; float sp = (o->rad > .3f ? 27 : 33) + gr(-3, 3);
        v3 to = add(add(aim, mul(gdir(), size * gr(0, 1) * (kind < 0 ? 1.6f : 1))), mul(tv, len(sub(aim, o->p)) / sp));
        o->st = OS_THROWN; o->t = 0; o->v = mul(norm(sub(to, o->p)), sp); o->w = mul(gdir(), 14); o->from = -1; n++; heavy += o->rad;
        fx_arc(muzzle(), mad(o->p, norm(o->v), 1.2f), .09f, C_BLUE, .10f);
    }
    G.held = 0; G.recoil = 1.6f; G.kick += .02f + .006f * n; G.shake = maxf(G.shake, .12f + .05f * n); G.muzzle = .8f; G.noise = 1;
    fx_light(muzzle(), 3, 6, 10, 8, .16f); fx_glint(muzzle(), .8f, C_BLUE, .10f);
    plat_fx("throw", clampf(.55f + n * .06f, 0, 1), -heavy * 2); plat_buzz(60 + n * 10, .9f);
}
static void magnet(float dt, float real) {
    G.magflash = maxf(0, G.magflash - real * 5);
    G.open += ((G.mag ? 1 : 0) - G.open) * minf(1, real * 14);
    G.ringa += dt * (2.6f + G.held * .12f);
    if (!G.mag) {
        G.energy = minf(100, G.energy + real * 17); G.ripfoe = -1;
        for (int i = 0; i < NFOE; i++) foe[i].rip = maxf(0, foe[i].rip - dt * 2);
        return;
    }
    G.magt += real;
    if (G.surge <= 0) G.energy -= real * (14 + G.held * .6f); else G.energy = minf(100, G.energy + real * 20);
    if (G.energy <= 0) { G.energy = 0; magnet_off(); return; }
    v3 e = eyep(); float reach = G.surge > 0 ? 18 : 11;
    int got = 0;
    for (int i = 0; i < NOBJ; i++) if (ob[i].used && ob[i].st != OS_HELD && ob[i].st != OS_PULL && ob[i].st != OS_THROWN && ob[i].t >= 0) {
        v3 d = sub(add(ob[i].p, V(0, ob[i].st == OS_FIXED ? .5f : 0, 0)), e); float l = len(d), c = dot(d, g_fwd) / maxf(l, .01f);
        float cone = ob[i].st == OS_SHOT ? .62f : ob[i].st == OS_FIXED ? .985f : .84f;
        if (l > (ob[i].st == OS_SHOT ? 8.5f : reach) || (c < cone && l > 1.6f)) continue;
        if (ob[i].kind == O_CELL && G.magt < .35f) continue;
        if (!clear_(e, add(ob[i].p, V(0, .2f, 0)))) continue;
        if (ob[i].st == OS_SHOT) { G.caught++; score(10, "CAUGHT", ob[i].p); G.popt = .7f; G.combot = 4.5f; }
        ob[i].st = OS_PULL; ob[i].t = 0; ob[i].from = -1; ob[i].w = mul(gdir(), 9); got++;
        if (ob[i].kind == O_MINE) { score(40, "MINE TAMED", ob[i].p); }
        if (ob[i].kind == O_CELL) ob[i].p.y += .5f;
        fx_arc(muzzle(), ob[i].p, .12f, C_BLUE, .14f);
    }
    if (got) plat_buzz(15, .3f);
    // armour that hangs on something
    G.ripfoe = -1;
    v3 at;
    if (G.ttype == 1 && G.lockt < .20f && G.tdist < (foe[G.target].kind == F_BOSS ? 17 : reach) && foe_rippable(&foe[G.target], G.p, &at)) {
        Foe *f = &foe[G.target]; G.ripfoe = G.target;
        float T = f->kind == F_BOSS ? 1.25f : f->kind == F_WARDEN ? 1.0f : .75f;
        f->rip += real / T * (G.surge > 0 ? 2.4f : 1);
        if (rndf(&G.r) < real * 40) fx_arc(muzzle(), add(at, mul(gdir(), .25f)), .13f + .10f * f->rip, C_BLUE, .08f);
        if (rndf(&G.r) < real * 25) fx_sparks(at, norm(sub(e, at)), 3, 4, C_WARM);
        G.shake = maxf(G.shake, .05f + .10f * f->rip);
        if (f->rip >= 1) { f->rip = 0; foe_rip(f, G.p); }
    }
    for (int i = 0; i < NFOE; i++) if (i != G.ripfoe) foe[i].rip = maxf(0, foe[i].rip - dt * 2);
    plat_loop(1, "hum", .16f + .02f * G.held + (G.ripfoe >= 0 ? .18f : 0), G.held * .5f + (G.ripfoe >= 0 ? foe[G.ripfoe].rip * 9 : 0) - G.slow * 7);
    if (rndf(&G.r) < real * 9) { v3 m = muzzle(); fx_arc(m, add(m, mul(add(gdir(), g_fwd), gr(.15f, .5f))), .05f, C_BLUE, .06f); }
    fx_light(add(muzzle(), mul(g_fwd, .35f)), .35f, .8f, 1.5f, 5, .05f);
}

// ---------------------------------------------------------------- fingers

static void control(float real, const Input *in, float *mx, float *mz) {
    float lx = in->mx, ly = in->my; int fired = in->fire, dash = in->dash, want = in->mag;
    G.stick = 0;
    for (int i = 0; i < in->n; i++) {
        const Finger *f = &in->f[i];
        int k = 0;
        while (k < 8 && !(G.touch[k].role && G.touch[k].id == f->id)) k++;
        if (k == 8) {
            for (k = 0; k < 8 && G.touch[k].role; k++) {}
            if (k == 8) continue;
            float dx = f->x - MBX, dy = f->y - MBY;
            G.touch[k].id = f->id; G.touch[k].x0 = G.touch[k].x = f->x; G.touch[k].y0 = G.touch[k].y = f->y; G.touch[k].t = G.real; G.touch[k].mx = 0;
            G.touch[k].role = f->x > SW - 110 && f->y < 90 ? 4 : dx * dx + dy * dy < MBR * MBR * 1.35f ? 3 : f->x < SW * .42f ? 1 : 2;
            if (G.touch[k].role == 1) { G.sx0 = f->x; G.sy0 = f->y; }
        }
        float dx = f->x - G.touch[k].x, dy = f->y - G.touch[k].y;
        G.touch[k].x = f->x; G.touch[k].y = f->y; G.touch[k].mx += fabsf(dx) + fabsf(dy); G.touch[k].my = G.real;
        if (G.touch[k].role == 1) {
            float x = f->x - G.sx0, y = f->y - G.sy0, l = sqrtf(x * x + y * y), R = 88;
            if (l > R) { G.sx0 += x * (1 - R / l); G.sy0 += y * (1 - R / l); x *= R / l; y *= R / l; l = R; }      // the stick follows a thumb that goes far
            float s = l < 9 ? 0 : smooth(6, R * .82f, l);
            G.stick = 1; G.stickx = x / maxf(l, 1) * s; G.sticky = y / maxf(l, 1) * s;
        } else if (G.touch[k].role == 2 || G.touch[k].role == 3) {
            float sp = sqrtf(dx * dx + dy * dy), a = 1 + clampf((sp - 7) * .045f, 0, 1.3f);          // a quick flick turns further
            lx += dx * a; ly += dy * a;
            if (G.touch[k].role == 3) want = 1;
        }
    }
    for (int k = 0; k < 8; k++) if (G.touch[k].role) {
        int down = 0;
        for (int i = 0; i < in->n; i++) down |= in->f[i].id == G.touch[k].id;
        if (down) continue;
        float held = G.real - G.touch[k].t;
        if (G.touch[k].role == 2 && held < .26f && G.touch[k].mx < 22) fired = 1;
        if (G.touch[k].role == 1 && held < .24f && G.touch[k].mx > 34) {      // a flick on the left: dash
            float x = G.touch[k].x - G.touch[k].x0, y = G.touch[k].y - G.touch[k].y0, l = sqrtf(x * x + y * y);
            if (l > 24) { dash = 1; G.stickx = x / l; G.sticky = y / l; }
        }
        if (G.touch[k].role == 4 && G.st > .3f) { G.state = ST_PAUSE; G.st = 0; plat_fx("ui", .5f, 0); }
        G.touch[k].role = 0;
    }
    if (in->esc) { G.state = ST_PAUSE; G.st = 0; }
    if (!G.stick) { if (!dash) G.stickx = G.sticky = 0; if (in->kx || in->ky) { float l = sqrtf(in->kx * in->kx + in->ky * in->ky); G.stickx = in->kx / maxf(l, 1); G.sticky = in->ky / maxf(l, 1); } }
    // looking: slower while something is under the cross, and drawn to it a little
    float fine = (G.ttype == 1 || G.ttype == 2) && G.lockt < .05f ? .58f : 1, S = .0036f;
    G.yaw = wrapa(G.yaw + lx * S * fine); G.pitch = clampf(G.pitch - ly * S * .9f * fine, -1.25f, 1.25f);
    G.sway += (clampf(-lx * .0011f, -.05f, .05f) - G.sway) * minf(1, real * 9); G.swayp += (clampf(ly * .0010f, -.04f, .04f) - G.swayp) * minf(1, real * 9);
    if ((G.ttype == 1 || G.ttype == 2) && G.lockt < .17f && (fabsf(lx) + fabsf(ly) > .3f || G.stick)) {
        v3 d = sub(G.ttype == 1 ? foe_mid(&foe[G.target]) : ob[G.target].p, eyep());
        float dy = wrapa(atan2f(d.x, -d.z) - G.yaw), dp = atan2f(d.y, sqrtf(d.x * d.x + d.z * d.z)) - G.pitch, k = minf(1, real * 2.6f);
        G.yaw = wrapa(G.yaw + dy * k); G.pitch += dp * k;
    }
    if (want && !G.mag && G.magt >= 0) magnet_on();
    if (!want) { if (G.mag) magnet_off(); G.magt = 0; }
    if (want && !G.mag) G.magt = -1;                         // run dry: let go first
    if (dash && G.dashcool <= 0) {
        float x = G.stickx, y = G.sticky; if (fabsf(x) + fabsf(y) < .1f) y = -1;
        v3 f = yawdir(G.yaw), r = V(-f.z, 0, f.x); G.dashv = norm(add(mul(r, x), mul(f, -y))); G.dash = .20f; G.dashcool = 1.1f; plat_fx("dash", .7f, 0); plat_buzz(25, .4f);
    }
    if (fired) fire(1);
    else if (!G.mag && ((G.ttype == 1 && G.lockt < .028f) || (G.ttype == 2 && G.lockt < .02f)) && G.tdist < 34) fire(0);
    *mx = G.stickx; *mz = G.sticky;
}

// ---------------------------------------------------------------- a step

void game_step(float real, const Input *in) {
    G.real += real; G.st += real;
    G.slowt = maxf(0, G.slowt - real);
    G.slow += ((G.slowt > 0 ? 1 : 0) - G.slow) * minf(1, real * (G.slowt > 0 ? 14 : 5));
    float dt = real * (1 - .74f * G.slow), mx = 0, mz = 0;
    G.time += dt;
    G.shotcool -= dt; G.spread = maxf(0, G.spread - real * 1.7f); G.recoil = maxf(0, G.recoil - real * 9); G.muzzle = maxf(0, G.muzzle - real * 15);
    G.shake = maxf(0, G.shake - real * 2.2f); G.hurt = maxf(0, G.hurt - real * .8f); G.flash = maxf(0, G.flash - real * 1.3f); G.hurtshow -= real; G.noise = maxf(0, G.noise - dt * .9f);
    G.popt -= real; G.bigt -= real; G.msgt -= real; G.dashcool -= dt; G.perfect = maxf(0, G.perfect - real); G.coreheat = maxf(0, G.coreheat - real * .35f);
    G.combot -= dt; if (G.combot <= 0) G.combo = 0;
    int z = zone_at(G.p.x, G.p.z); if (z >= 0) G.zone = z;
    axes(); look_for();
    if (G.state == ST_PLAY) { control(real, in, &mx, &mz); axes(); }
    if (G.state == ST_PLAY) {
        G.kick = maxf(0, G.kick - real * .22f);
        v3 f = yawdir(G.yaw), r = V(-f.z, 0, f.x), w = add(mul(r, mx * 4.5f), mul(f, -mz * (mz < 0 ? 5.2f : 4.0f)));
        if (G.mag) w = mul(w, .78f);
        float mine = 1 - .74f * G.slow * .45f;               // you are a little quicker than time
        G.v.x += (w.x - G.v.x) * minf(1, real * 11); G.v.z += (w.z - G.v.z) * minf(1, real * 11);
        v3 v = mul(G.v, mine);
        if (G.dash > 0) { G.dash -= real; v = mul(G.dashv, 15); }
        for (int i = 0; i < Z[G.zone].nwin; i++) { const Window *q = &Z[G.zone].win[i]; if (q->breach > 0 && q->breach < 4.8f) { v3 d = sub(q->mid, G.p); d.y = 0; float l = len(d); v = add(v, mul(norm(d), 13 / (l + 2.2f))); G.shake = maxf(G.shake, .10f); if (l < 1.3f) hurt(22 * real, q->mid); } }
        v3 p = mad(G.p, v, real);
        push_out(&p, .36f, .3f);
        // machines stand in the way
        for (int i = 0; i < NFOE; i++) if (foe[i].used && foe[i].kind != F_WASP && foe[i].dying <= 0) { v3 d = sub(p, foe[i].p); d.y = 0; float l = len(d), m = foe[i].kind == F_BOSS ? 0 : 1.0f; if (l < m && l > .01f) p = mad(p, d, (m - l) / l); }
        push_out(&p, .36f, .3f);
        float gone = len(sub(p, G.p));
        G.p = p;
        float was = G.bob; G.bob += gone * 1.75f;
        if (floorf(was / 3.1416f) != floorf(G.bob / 3.1416f) && G.dash <= 0) plat_fx("step", .22f, gr(-2, 2));
        G.roll += (-mx * .014f - G.roll) * minf(1, real * 6);
        G.hurtt += real; if (G.hurtt > 4.2f && G.hull < 100) G.hull = minf(100, G.hull + real * 9);
        magnet(dt, real);
        waves(dt);
        for (int i = 0; i < 6; i++) if (med[i].used) { med[i].t += dt; v3 d = sub(med[i].p, G.p); if (d.x * d.x + d.z * d.z < .8f) { med[i].used = 0; G.hull = minf(100, G.hull + 40); plat_fx("heal", .8f, 0); game_say("HULL REPAIRED", 0, 1.2f); } }
        G.dark += ((zone_dark(G.zone) ? 1 : 0) - G.dark) * minf(1, dt * 3);
    }
    // glass that has had enough
    for (int i = 0; i < Z[G.zone].nwin; i++) { Window *w = &Z[G.zone].win[i]; if (w->breach <= 0 && w->hp <= 0) { breach(i); } }
    if (G.end > 0) { G.end += real; if (G.end > 8 && G.state == ST_PLAY) { G.state = ST_WON; G.st = 0; } }
    star(dt);
    level_step(dt, G.pulse, G.p);
    static float dopen[NDOOR];
    for (int i = 0; i < NDOOR; i++) { if (dopen[i] < .02f && D[i].open >= .02f) fx_at("door", V(D[i].x, 1, D[i].z), .8f, 0); dopen[i] = D[i].open; }
    foes_step(dt);
    // the bigger ones leave something behind
    static int kills;
    if (G.kills > kills && rndf(&G.r) < .22f && G.hull < 80) for (int i = 0; i < 6; i++) if (!med[i].used) {
        const Zone *q = &Z[G.zone]; v3 p = {0}; for (int t = 0; t < 20; t++) { p = V(gr(q->x0 + 1, q->x1 - 1), 0, gr(q->z0 + 1, q->z1 - 1)); if (solid(p.x, p.z) < .1f && len(sub(p, G.p)) < 9 && clear_(V(p.x, .5f, p.z), V(G.p.x, 1, G.p.z))) break; }
        if (solid(p.x, p.z) < .1f) { med[i].used = 1; med[i].t = 0; med[i].p = p; } break; }
    kills = G.kills;
    fx_step(dt, real);
}

// ---------------------------------------------------------------- drawing

static void doors(void) {
    for (int i = 0; i < NDOOR; i++) {
        const Door *d = &D[i];
        if (!zone_seen(d->za) && !zone_seen(d->zb)) continue;
        float o = smooth(0, 1, d->open) * 1.44f;
        v3 p = V(d->x, 0, d->z), at = add(p, V(d->alongx ? 0 : (G.p.x > d->x ? .7f : -.7f), 1.4f, d->alongx ? (G.p.z > d->z ? .7f : -.7f) : 0));
        for (int s = 0; s < 2; s++) {
            m4 m = m4mul(m4trans(p), m4mul(m4roty((d->alongx ? 0 : 1.5708f) + (s ? 3.14159f : 0)), m4trans(V(-o, 0, 0))));
            draw_mesh(m_door, &m, at, &PLAIN);
        }
        // a sign over it: shut or open
        const float *c = d->locked ? C_RED : C_GREEN;
        for (int s = -1; s <= 1; s += 2) { v3 q = add(p, V(d->alongx ? 0 : s * .40f, 3.22f, d->alongx ? s * .40f : 0)); sprite(q, .9f, .30f, S_DOT, c, 1.6f, .75f, 0, 0); }
    }
}

void game_draw(void) {
    Cam c = {.yaw = G.yaw, .pitch = G.pitch + G.kick, .t = G.time, .fovy = .98f - .05f * G.open + .10f * clampf(G.dash * 5, 0, 1)};
    float s = G.shake * G.shake, t = G.real * 31;
    c.p = eyep();
    c.p.y += sinf(G.bob * 2) * .020f; 
    c.yaw += s * .035f * sinf(t * 1.1f) + sinf(G.bob) * .0022f; c.pitch += s * .035f * sinf(t * 1.37f + 1); c.roll = G.roll + s * .05f * sinf(t * .91f + 2);
    if (G.state == ST_DEAD) { float k = smooth(0, 1.1f, G.st); c.p.y -= 1.1f * k; c.roll += .5f * k; }
    scene_begin(&c, G.pulse);
    // the gun, close to the eye and half as large, so that no wall gets into it
    if (G.state != ST_TITLE && G.state != ST_DEAD) {
        float b = sinf(G.bob) * .006f, u = fabsf(cosf(G.bob)) * -.007f, k = G.recoil * .035f, h = G.open;
        v3 at = add(c.p, mul(add(add(mul(g_right, .190f + b + G.sway - .02f * h), mul(g_up, -.172f + u + G.swayp - .010f * G.recoil + .012f * h)), mul(g_fwd, .47f - k)), .5f));
        v3 f = norm(add(add(g_fwd, mul(g_right, -.055f + G.sway * 1.6f)), mul(g_up, .030f + G.swayp * 1.6f + G.recoil * .035f)));
        m4 g = m4mul(m4look(at, f, add(g_up, mul(g_right, .04f + G.sway))), m4scale(.40f));
        Look l = PLAIN; l.glow = 1 + .5f * G.magflash; l.gloss = .9f;
        v3 la = add(c.p, mul(g_fwd, -.1f));
        draw_mesh(m_gun, &g, la, &l);
        Look cl = PLAIN; cl.glow = .6f + 1.6f * h; cl.heat = clampf(G.coreheat * .8f + G.muzzle * .3f, 0, .9f);
        m4 q = m4mul(g, m4mul(m4trans(V(0, .009f, .47f)), m4rotz(G.real * (1.5f + 16 * h)))); draw_mesh(m_coil, &q, la, &cl);
        cl.heat = 0;
        for (int i = 0; i < 3; i++) { m4 p = m4mul(g, m4mul(m4trans(V(0, .009f, .485f)), m4mul(m4rotz(i * 2.0944f), m4mul(m4trans(V(0, .050f, 0)), m4rotx(.10f - .62f * h))))); draw_mesh(m_prong, &p, la, &cl); }
        v3 m = m4p(&g, V(0, .009f, .60f));
        if (G.muzzle > .1f) { sprite(m, .11f * (.7f + G.muzzle), .11f * (.7f + G.muzzle), S_FLASH, C_BLUE, 2.4f * G.muzzle, .9f, 0, G.shots * 1.7f); sprite(m, .30f, .30f, S_GLOW, C_BLUE, 1.5f * G.muzzle, .8f, 0, 0); }
        if (h > .05f) { sprite(m, .16f + .03f * sinf(G.real * 30), .16f, S_GLOW, C_BLUE, 1.8f * h, .9f * h, 0, 0); if (rndf(&G.r) < .5f * h) fx_arc(m4p(&g, V(0, .07f, .60f)), m4p(&g, V(gr(-.06f, .06f), -.05f, .60f)), .012f, C_BLUE, .04f); }
    }
    doors();
    // the reactor's heart
    if (zone_seen(6)) {
        float q = CORER * (.94f + .03f * sinf(G.time * 3.1f) + .16f * G.pulse);
        m4 m = m4mul(m4trans(CORE), m4mul(m4roty(G.time * .3f), m4scale(q))); draw_core(&m, 1 + 1.4f * G.pulse);
        for (int i = 0; i < 3; i++) { m4 r = m4mul(m4trans(CORE), m4mul(m4spin(norm(V(sinf(i * 2.1f), .4f, cosf(i * 2.1f))), G.time * (.5f + .23f * i) * (1 + G.pulse)), m4scale(1.62f + .24f * i))); draw_mesh(m_ring, &r, add(CORE, V(0, 0, 3)), &PLAIN); }
        sprite(CORE, q * 6, q * 6, S_GLOW, C_BLUE, .9f + .8f * G.pulse, .6f, 0, 0); sprite(CORE, q * 9, q * 5, S_FLARE, C_BLUE, .9f + 1.5f * G.pulse, .6f, 0, 0);
        scene_light(CORE, .7f, 1.8f, 2.9f, 15);
        if (rndf(&G.r) < .10f + G.pulse * .5f) fx_arc(add(CORE, mul(gdir(), q)), add(CORE, V(gr(-.7f, .7f), rndf(&G.r) < .5f ? -1.8f : 1.9f, gr(-.7f, .7f))), .16f, C_BLUE, .12f);
    }
    // the star's picture on the table in the observatory
    if (zone_seen(4)) {
        v3 p = V(-10, 1.75f, -62.5f); float w = .5f + .5f * G.pulse;
        sprite(p, .9f, .9f, S_GLOW, C_BLUE, 1.4f, .8f, 0, 0); sprite(p, .22f, .22f, S_DOT, C_WHITE, 2, 1, 0, 0);
        for (int i = 0; i < 9; i++) { float a = G.time * .4f + i * .698f; v3 was = p; for (int k = 1; k <= 7; k++) { float h = 3.1416f * k / 7, r = .62f * sinf(h) * sinf(h) * (1 + .3f * w); v3 q = add(p, V(cosf(a) * r * sinf(h), .62f * sinf(h) * sinf(h) * cosf(h) * 1.3f, sinf(a) * r * sinf(h))); sprite_line(was, q, .016f, S_TRAIL, C_BLUE, 1.1f, .55f, 0); was = q; } }
    }
    for (int i = 0; i < 6; i++) if (med[i].used) { v3 p = add(med[i].p, V(0, .45f + .08f * sinf(G.time * 2.4f), 0)); m4 m = m4mul(m4trans(p), m4roty(G.time * 1.6f)); draw_mesh(m_med, &m, p, &PLAIN); sprite(p, 1.1f, 1.1f, S_GLOW, C_GREEN, .9f, .5f, 0, 0); }
    foes_draw();
    scene_glass(G.pulse);
    fx_draw();
    // the star itself, in the lens
    if (Z[G.zone].nwin && G.zone != 6) {
        v3 far = mad(c.p, STARD, 60), hit; float d;
        for (int i = 0; i < Z[G.zone].nwin; i++) {
            const Window *w = &Z[G.zone].win[i]; float dn = dot(STARD, w->n); if (dn > -.02f || w->shut > .5f) continue;
            d = dot(sub(w->mid, c.p), w->n) / dn; if (d < 0) continue;
            hit = sub(mad(c.p, STARD, d), w->c[0]); v3 u = sub(w->c[1], w->c[0]), v = sub(w->c[3], w->c[0]); float a = dot(hit, u) / dot(u, u), b2 = dot(hit, v) / dot(v, v);
            if (a > 0 && a < 1 && b2 > 0 && b2 < 1 && clear_(c.p, mad(c.p, STARD, d - .7f))) { static const float sc[3] = {.7f, .85f, 1}; sprite(mad(c.p, STARD, d - .06f), d * (.9f + 2.4f * G.pulse), d * (.55f + 1.3f * G.pulse), S_FLARE, sc, 2.4f + 3 * G.pulse, 1, 0, 0); sprite(mad(c.p, STARD, d - .06f), d * (.5f + 1.2f * G.pulse), d * (.5f + 1.2f * G.pulse), S_GLOW, sc, 1.6f + 2 * G.pulse, .9f, 0, 0); }
        }
        (void)far;
    }
    // dust, bright where it is light
    for (int i = 0; i < 90; i++) {
        uint32_t h = hash32(i * 7919 + 13); float a = (h & 1023) / 1023.f, b = (h >> 10 & 1023) / 1023.f, q = (h >> 20 & 1023) / 1023.f, R = 8;
        v3 p = V(a * R + sinf(G.time * .13f + i) * .3f, b * 3.4f + sinf(G.time * .09f + i) * .4f + .1f, q * R + cosf(G.time * .11f + i * 2) * .3f);
        p.x = c.p.x + (p.x - c.p.x - floorf((p.x - c.p.x) / R + .5f) * R); p.z = c.p.z + (p.z - c.p.z - floorf((p.z - c.p.z) / R + .5f) * R);
        float d = len(sub(p, c.p)); if (inside(p)) continue;
        sprite(p, .010f, .010f, S_DOT, C_WHITE, .7f + G.pulse * 2, (.20f + .5f * G.pulse) * smooth(.4f, 1, d) * smooth(4.2f, 2.6f, d), 0, 0);
    }
    sprites_flush();
}

void game_load(void) {
    m_gun = mesh_id("gun"); m_prong = mesh_id("prong"); m_coil = mesh_id("coil"); m_door = mesh_id("door"); m_med = mesh_id("medkit"); m_ring = mesh_id("ring");
    fx_load(); foes_load();
}
