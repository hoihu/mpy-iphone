// What there is to find, and who stands in the way: coins, jars, golden
// scarabs, the guardians with their bowls, the secret door and its chest.
#include "game.h"
#define R g_rng

#define PLINTH .98f               // the guardian's stone: breast high, nobody squeezes past

static int m_coin, m_scarab, m_jackal, m_jackal_far, m_shard, m_slab = -1, m_plinth = -1;
static const float one[4] = {1, 1, 1, 1}, GOLD[3] = {1, .74f, .32f};
static const float UP[8] = {0, 2, 4, 7, 9, 12, 14, 16};      // one coin soon after the other rings higher

// ---------------------------------------------------------------- ways

int shut(int cell) {
    const Level *l = G.l;
    for (int i = 0; i < l->ngate; i++) {
        const Gate *g = &l->gate[i];
        if (at(l, g->x, g->z) == cell) return g->open < .75f;
        if (at(l, g->x + g->side, g->z) == cell) return 1;   // his niche is his
    }
    return l->secret.x && at(l, l->secret.x, l->secret.z) == cell && l->secret.open < .9f;
}

// steps from a cell to all others that one can walk to, -1: one cannot
void steps(int from, int16_t *d) {
    static int q[CELLS];
    const Level *l = G.l;
    int n = l->n, a = 0, b = 0;
    for (int i = 0; i < n * n; i++) d[i] = -1;
    d[from] = 0; q[b++] = from;
    while (a < b) {
        int c = q[a++];
        for (int k = 0; k < 4; k++) {
            int x = c % n + DX[k], z = c / n + DZ[k], o = at(l, x, z);
            if (walk_(l, x, z) && d[o] < 0 && !shut(o)) { d[o] = d[c] + 1; q[b++] = o; }
        }
    }
}

int way(int from, int to) {
    static int16_t d[CELLS];
    const Level *l = G.l;
    if (from == to) return to;
    steps(to, d);
    int best = -1, n = l->n;
    for (int k = 0; k < 4; k++) {
        int x = from % n + DX[k], z = from / n + DZ[k], o = at(l, x, z);
        if (walk_(l, x, z) && d[o] >= 0 && (best < 0 || d[o] < d[best])) best = o;
    }
    return best;
}

v3 gate_pos(const Gate *g) {
    float u = smooth(0, 1, g->open);
    return add(centre(g->x, g->z), V(g->side * S * u, 0, 0));
}
v3 slab_pos(void) {
    const Secret *s = &G.l->secret;
    return mad(centre(s->x, s->z), V(DX[s->dir], 0, DZ[s->dir]), S * .5f);
}

int gate_next(void) {                                        // they are listed from the way out
    for (int i = G.l->ngate - 1; i >= 0; i--) if (G.l->gate[i].open <= 0) return i;
    return -1;
}

static int near_gold(v3 *to) {
    const Level *l = G.l;
    int best = 9999;
    for (int i = 0; i < l->ncoin; i++) if (!l->coin[i].got && G.away[l->coin[i].cell] >= 0 && G.away[l->coin[i].cell] < best) { best = G.away[l->coin[i].cell]; *to = l->coin[i].p; }
    for (int i = 0; i < l->njar; i++) if (!l->jar[i].broken) {
        const Prop *p = &l->prop[l->jar[i].prop];
        if (G.away[p->cell] >= 0 && G.away[p->cell] < best) { best = G.away[p->cell]; *to = p->p; }
    }
    to->y = 0;
    return best < 9999;
}

int go_next(v3 *to) {
    const Level *l = G.l;
    const Secret *s = &l->secret;
    int i = gate_next();
    if (i < 0) { *to = add(l->door, V(0, 0, 1.0f)); return GO_EXIT; }
    const Gate *g = &l->gate[i];
    v3 front = centre(g->x, g->z + 1);
    if (G.gold >= g->price - g->paid) { *to = front; return GO_GATE; }
    if (i < l->ngate - 1 && s->x) {
        if (!s->opening) { *to = centre(s->x + DX[s->dir], s->z + DZ[s->dir]); return GO_SECRET; }
        if (!s->taken && s->open > .9f) { *to = add(l->prop[s->chest].p, mul(V(DX[s->dir], 0, DZ[s->dir]), .95f)); return GO_CHEST; }
    }
    if (near_gold(to)) return GO_GOLD;
    *to = front;
    return GO_GATE;
}

// ---------------------------------------------------------------- gold

static void drop_coin(v3 p, v3 v) {
    Level *l = G.l;
    int k = -1;
    for (int i = 0; i < l->ncoin && l->ncoin >= MAXCOIN - 60; i++) if (l->coin[i].got) k = i;      // a place that has become free
    if (k < 0) { if (l->ncoin >= MAXCOIN) { G.gold++; return; } k = l->ncoin++; }
    l->coin[k] = (Coin){.p = p, .v = v, .loose = 1, .cell = at(l, cellof(p.x), cellof(p.z))};
}
void spill(v3 from, int n) {
    for (n = mini(n, G.gold); n > 0; n--) {
        float a = rndr(&R, 0, 6.28f);
        G.gold--;
        drop_coin(add(from, V(0, .9f, 0)), V(cosf(a) * 2.2f, rndr(&R, 1.5f, 2.8f), sinf(a) * 2.2f));
    }
}
static void gain(int n) { G.gold += n; G.found += n; }

static void coins(float dt) {
    Level *l = G.l;
    G.streakt -= dt;
    if (G.streakt <= 0) G.streak = 0;
    for (int i = 0; i < l->ncoin; i++) {
        Coin *c = &l->coin[i];
        if (c->got) continue;
        if (c->loose) {
            c->t += dt;
            if (c->loose == 1) {
                c->v.y -= 10 * dt;
                c->p = mad(c->p, c->v, dt);
                float y = c->p.y;
                collide(&c->p, .14f, maxf(y, 0), 0);
                if (c->p.y < .13f) {
                    c->p.y = .13f;
                    if (c->v.y < -1.2f) fxat("coin", c->p, 8, .16f, -5 + 2 * (i & 3));
                    c->v = V(c->v.x * .55f, -c->v.y * .42f, c->v.z * .55f);
                    if (fabsf(c->v.y) < .6f) { c->loose = 2; c->v = V(0, 0, 0); }
                }
                c->cell = at(l, cellof(c->p.x), cellof(c->p.z));
            } else c->p.y += (.50f - c->p.y) * (1 - expf(-dt * 3));
            if (c->t < .55f) continue;
        }
        v3 d = V(G.p.x - c->p.x, 0, G.p.z - c->p.z);
        float q = len(d);
        if (G.state != ST_PLAY || q > 1.5f || G.p.y > 1.3f) continue;
        if (q > .60f) { if (!shut(c->cell) && sees(l, c->p.x, c->p.z, G.p.x, G.p.z)) c->p = mad(c->p, d, minf(dt * 4.5f / q, 1)); continue; }      // gold comes to meet you
        c->got = 1;
        gain(1);
        plat_fx("coin", .5f, UP[mini(G.streak, 7)]);
        G.streak++; G.streakt = 2.5f;
        for (int k = 0; k < 7; k++) puff(c->p, mul(norm(V(rndr(&R, -1, 1), rndr(&R, 0, 1.4f), rndr(&R, -1, 1))), rndr(&R, .4f, 1.3f)), rndr(&R, .03f, .07f), rndr(&R, .3f, .7f), 1, GOLD[0], GOLD[1], GOLD[2]);
    }
}

static void smash(Jar *j, v3 dir) {
    Level *l = G.l;
    Prop *p = &l->prop[j->prop];
    j->broken = 1; p->gone = 1; p->r = 0;
    G.jars++;
    fxat("jar", p->p, 12, .8f, rndr(&R, -2, 2));
    plat_buzz(45, .6f);
    for (int k = 0, n = 0; k < 48 && n < 11; k++) if (G.shard[k].life <= 0) {
        float a = rndr(&R, 0, 6.28f);
        G.shard[k].p = add(p->p, V(cosf(a) * .15f, rndr(&R, .1f, .5f), sinf(a) * .15f));
        G.shard[k].v = add(mul(dir, rndr(&R, .2f, 1.0f)), V(cosf(a) * rndr(&R, .4f, 1.5f), rndr(&R, .8f, 2.6f), sinf(a) * rndr(&R, .4f, 1.5f)));
        G.shard[k].n = norm(V(rndr(&R, -1, 1), rndr(&R, -1, 1), rndr(&R, -1, 1)));
        G.shard[k].a = a; G.shard[k].w = rndr(&R, 4, 12); G.shard[k].life = rndr(&R, 9, 13);
        n++;
    }
    for (int k = 0; k < 9; k++) puff(add(p->p, V(0, .25f, 0)), V(rndr(&R, -.9f, .9f), rndr(&R, .1f, .8f), rndr(&R, -.9f, .9f)), .42f, .9f, 0, .70f, .52f, .34f);
    for (int k = 0; k < j->gold; k++) {
        float a = atan2f(dir.z, dir.x) + rndr(&R, -1.1f, 1.1f);
        drop_coin(add(p->p, V(0, .35f, 0)), V(cosf(a) * 1.5f, rndr(&R, 2.0f, 3.0f), sinf(a) * 1.5f));
    }
}

static void jars(float dt) {
    Level *l = G.l;
    for (int i = 0; i < l->njar; i++) {
        Jar *j = &l->jar[i];
        if (j->broken) continue;
        const Prop *p = &l->prop[j->prop];
        v3 d = V(p->p.x - G.p.x, 0, p->p.z - G.p.z);
        if (len(d) < p->r + .30f + .16f && dot(G.v, norm(d)) > .25f && G.state == ST_PLAY) smash(j, norm(d));
    }
    for (int k = 0; k < 48; k++) if (G.shard[k].life > 0) {
        G.shard[k].life -= dt;
        if (G.shard[k].w == 0) continue;
        G.shard[k].v.y -= 9.5f * dt;
        G.shard[k].p = mad(G.shard[k].p, G.shard[k].v, dt);
        G.shard[k].a += G.shard[k].w * dt;
        collide(&G.shard[k].p, .05f, 1, 0);
        if (G.shard[k].p.y < .025f) {
            G.shard[k].p.y = .025f;
            G.shard[k].v = V(G.shard[k].v.x * .5f, -G.shard[k].v.y * .3f, G.shard[k].v.z * .5f);
            if (G.shard[k].v.y < .5f) { G.shard[k].w = 0; G.shard[k].n = norm(V(G.shard[k].n.x * .15f, 1, G.shard[k].n.z * .15f)); }
        }
    }
}

// ---------------------------------------------------------------- scarabs

static void bugs(float dt) {
    const Level *l = G.l;
    int n = l->n;
    float loud = 0;
    for (int i = 0; i < G.nbug; i++) {
        Bug *b = &G.bug[i];
        if (b->got) continue;
        v3 d = V(b->p.x - G.p.x, 0, b->p.z - G.p.z), g = sub(b->goal, b->p);
        float dist = len(d);
        if (dist > 20) continue;
        int see = dist < 4.2f && sees(l, b->p.x, b->p.z, G.p.x, G.p.z), c = at(l, cellof(b->p.x), cellof(b->p.z));
        if (see && b->scare <= 0) { b->scare = .01f; b->goal = b->p; g = V(0, 0, 0); fxat("tink", b->p, 9, .5f, 0); }
        if (b->scare > 0) { b->scare += dt; if (dist > 7) b->scare = b->rest = 0; }
        g.y = 0;
        if (len(g) < .22f || (b->scare <= 0 && (b->rest -= dt) < -6)) {
            int o[4], k = 0, best = -1;
            for (int q = 0; q < 4; q++) {
                int x = c % n + DX[q], z = c / n + DZ[q], e = at(l, x, z);
                if (!walk_(l, x, z) || l->c[e].dark || shut(e) || l->c[e].no == 1) continue;
                if (best < 0 || G.away[e] > G.away[best]) best = e;
                if (q != ((b->dir + 2) & 3)) o[k++] = q;
            }
            int e = c;
            if (b->scare > 0) { if (best >= 0 && G.away[best] > G.away[c]) e = best; }       // as far from you as it can; in a corner it is caught
            else if (b->rest < 0) { b->dir = k ? o[rndi(&R, k)] : (b->dir + 2) & 3; int x = c % n + DX[b->dir], z = c / n + DZ[b->dir]; if (walk_(l, x, z) && !shut(at(l, x, z)) && !l->c[at(l, x, z)].dark) e = at(l, x, z); b->rest = rndr(&R, .4f, 2.2f); }
            if (e != c || b->scare > 0) b->goal = add(centre(e % n, e / n), V(rndr(&R, -.65f, .65f), 0, rndr(&R, -.65f, .65f)));
            g = sub(b->goal, b->p); g.y = 0;
        }
        // off like a dart, then its legs grow tired
        float want = b->scare > 0 ? lerpf(4.3f, 1.9f, smooth(1.0f, 3.2f, b->scare)) : len(g) > .2f ? .7f : 0;
        b->speed += (want - b->speed) * (1 - expf(-dt * 9));
        if (len(g) > .02f) b->yaw = wrapa(b->yaw + clampf(wrapa(atan2f(g.x, g.z) + (b->scare > 0 ? .35f * sinf(G.time * 11 + i) : 0) - b->yaw), -dt * 12, dt * 12));
        b->p = add(b->p, mul(V(sinf(b->yaw), 0, cosf(b->yaw)), b->speed * dt));
        collide(&b->p, .17f, 0, 1);
        if (b->speed > .3f) {
            float k = (1 - dist / 9) * minf(b->speed / 3, 1);
            loud = maxf(loud, k);
            if (b->scare > 0 && rndf(&R) < dt * 22) puff(add(b->p, V(0, .08f, 0)), V(rndr(&R, -.2f, .2f), rndr(&R, .2f, .6f), rndr(&R, -.2f, .2f)), .045f, .7f, 1, GOLD[0], GOLD[1], GOLD[2]);
        }
        if (dist < .78f && G.p.y < .9f && G.state == ST_PLAY) {
            b->got = 1;
            G.bugs++;
            gain(3);
            plat_fx("gem", .7f, 3);
            plat_buzz(60, .7f);
            game_say("+3", 0, 1.0f);
            for (int k = 0; k < 26; k++) puff(add(b->p, V(0, .15f, 0)), mul(norm(V(rndr(&R, -1, 1), rndr(&R, .2f, 1.6f), rndr(&R, -1, 1))), rndr(&R, .6f, 2.4f)), rndr(&R, .04f, .10f), rndr(&R, .5f, 1.1f), 1, GOLD[0], GOLD[1], GOLD[2]);
        }
    }
    plat_loop(1, "skitter", clampf(loud, 0, 1) * .3f, 7);
}

// ---------------------------------------------------------------- guardians, the slab, the chest

static void dust(v3 a, v3 b, int n) {
    for (int k = 0; k < n; k++) puff(add(lerp3(a, b, rndf(&R)), V(rndr(&R, -.1f, .1f), rndr(&R, 0, .2f), rndr(&R, -.1f, .1f))), V(rndr(&R, -.3f, .3f), rndr(&R, .05f, .45f), rndr(&R, -.3f, .3f)), .55f, 1.3f, 0, .66f, .50f, .33f);
}

static void fly(v3 a, v3 b) {
    for (int i = 0; i < 24; i++) if (G.fly[i].t <= 0) { G.fly[i] = (Fly){a, b, .001f}; return; }
}

static void guardians(float dt) {
    Level *l = G.l;
    float roll = 0;
    G.gate = -1;
    for (int i = 0; i < l->ngate; i++) {
        Gate *g = &l->gate[i];
        v3 c = centre(g->x, g->z), d = sub(c, G.p);
        if (g->open <= 0 && d.z < 0 && hypotf(d.x, d.z + S * .5f) < 2.6f) G.gate = i;
        if (g->open > 0 && g->open < 1) {
            float o = g->open;
            g->open = minf(1, g->open + dt / 3.0f);
            roll = .8f;
            G.shake = maxf(G.shake, .22f);
            v3 p = gate_pos(g);
            if (rndf(&R) < dt * 40) dust(add(p, V(-1, 0, .95f)), add(p, V(1, 0, .95f)), 1);
            if (o < 1 && g->open >= 1) { fxat("crash", p, 20, .5f, -6); plat_buzz(120, .8f); G.shake = .5f; dust(add(p, V(-1, 0, .9f)), add(p, V(1, 0, .9f)), 14); }
        }
    }
    // coin after coin out of your purse
    if (G.giving && G.gate >= 0) {
        Gate *g = &l->gate[G.gate];
        G.givet -= dt;
        if (G.givet <= 0 && G.gold > 0 && g->paid < g->price) {
            G.givet = .075f;
            G.gold--; g->paid++;
            fly(add(mad(G.p, yawdir(G.yaw), .45f), V(0, 1.15f, 0)), add(g->bowl, V(0, .86f, 0)));
            plat_fx("coin", .5f, -3 + 15.f * g->paid / g->price);
        }
        if (g->paid >= g->price) {
            g->open = .001f; G.giving = 0;
            plat_fx("gem", .9f, 0); plat_fx("rumble", .8f, 0); plat_buzz(300, .6f);
            G.flash = maxf(G.flash, .25f);
        } else if (!G.gold) {
            char b[40];
            G.giving = 0;
            snprintf(b, sizeof b, "%d MORE", g->price - g->paid);
            game_say(b, 0, 1.6f);
        }
    } else G.giving = 0;
    for (int i = 0; i < 24; i++) if (G.fly[i].t > 0 && (G.fly[i].t += dt * 2.2f) >= 1) {
        v3 b = G.fly[i].b;
        G.fly[i].t = 0;
        for (int k = 0; k < 4; k++) puff(b, V(rndr(&R, -.5f, .5f), rndr(&R, .3f, 1.1f), rndr(&R, -.5f, .5f)), .05f, .5f, 1, GOLD[0], GOLD[1], GOLD[2]);
    }
    Secret *s = &l->secret;
    if (s->opening && s->open < 1) {
        v3 p = slab_pos(), t = V(DZ[s->dir], 0, DX[s->dir]);
        s->open = minf(1, s->open + dt / 2.6f);
        roll = .7f;
        G.shake = maxf(G.shake, .16f);
        if (rndf(&R) < dt * 50) dust(mad(p, t, -1.1f), mad(p, t, 1.1f), 1);
        if (s->open >= 1) { fxat("land", p, 15, .9f, -8); plat_buzz(80, .7f); }
    }
    plat_loop(2, "roll", roll, -2);
}

void things_act(void) {
    Level *l = G.l;
    Secret *s = &l->secret;
    switch (G.act) {
    case A_GIVE: if (G.gold > 0) { G.giving = 1; G.givet = 0; } else plat_fx("click", .4f, 0); break;
    case A_OPEN:
        s->opening = s->known = 1;
        plat_fx("gem", .8f, 5); plat_fx("rumble", .7f, 3); plat_buzz(200, .6f);
        break;
    case A_CHEST: {
        v3 p = l->prop[s->chest].p, o = V(DX[s->dir], 0, DZ[s->dir]);
        s->taken = 1;
        plat_fx("won", .5f, 4); plat_buzz(120, .7f);
        for (int k = 0; k < SECRET_GOLD; k++) {
            float a = atan2f(o.z, o.x) + rndr(&R, -1.0f, 1.0f), v = rndr(&R, .5f, 2.0f);
            drop_coin(add(p, V(0, .65f, 0)), V(cosf(a) * v, rndr(&R, 2.6f, 4.6f), sinf(a) * v));
        }
        for (int k = 0; k < 40; k++) puff(add(p, V(0, .6f, 0)), V(rndr(&R, -1, 1), rndr(&R, .6f, 2.6f), rndr(&R, -1, 1)), rndr(&R, .05f, .12f), rndr(&R, .6f, 1.6f), 1, GOLD[0], GOLD[1], GOLD[2]);
        break;
    }
    }
}

// what would a tap do?
static int look_for_act(void) {
    const Level *l = G.l;
    const Secret *s = &l->secret;
    v3 f = yawdir(G.yaw);
    if (G.state != ST_PLAY || G.map) return A_NONE;
    if (G.gate >= 0 && dot(f, norm(sub(centre(l->gate[G.gate].x, l->gate[G.gate].z), V(G.p.x, 0, G.p.z)))) > .25f) return A_GIVE;
    if (s->x && !s->opening) {
        v3 d = sub(slab_pos(), V(G.p.x, 0, G.p.z)), o = V(-DX[s->dir], 0, -DZ[s->dir]);
        if (dot(d, o) > 0 && len(d) < 2.1f && dot(f, o) > .5f) return A_OPEN;
    }
    if (s->x && s->open > .9f && !s->taken) {
        v3 d = sub(l->prop[s->chest].p, G.p); d.y = 0;
        if (len(d) < 1.9f && dot(f, norm(d)) > .5f) return A_CHEST;
    }
    return A_NONE;
}

// ---------------------------------------------------------------- all of it

void things_new(void) {
    const Level *l = G.l;
    G.awayof = -1;
    for (int i = 0; i < l->nbug; i++) {
        v3 p = centre(l->bug[i].x, l->bug[i].z);
        G.bug[G.nbug++] = (Bug){.p = p, .goal = p, .yaw = rndr(&R, -3, 3), .dir = rndi(&R, 4), .rest = rndr(&R, 0, 2)};
    }
}

void things_step(float dt) {
    const Level *l = G.l;
    int c = at(l, cellof(G.p.x), cellof(G.p.z)), open = 0;
    for (int i = 0; i < l->ngate; i++) open += !shut(at(l, l->gate[i].x, l->gate[i].z));
    open += l->secret.x && !shut(at(l, l->secret.x, l->secret.z));
    if (c != G.awayof || open != G.awayn) { G.awayof = c; G.awayn = open; steps(c, G.away); }
    jars(dt);
    coins(dt);
    bugs(dt);
    guardians(dt);
    int a = look_for_act();
    if (a != G.act) { G.act = a; G.actt = 0; }
    G.actt += dt;
}

static void box_out(v3 *p, float r, v3 c, float hx, float hz) {
    float dx = p->x - c.x, dz = p->z - c.z, ex = hx + r - fabsf(dx), ez = hz + r - fabsf(dz);
    if (ex <= 0 || ez <= 0) return;
    if (ex < ez) p->x += dx > 0 ? ex : -ex; else p->z += dz > 0 ? ez : -ez;
}
void things_collide(v3 *p, float r, float feet) {
    const Level *l = G.l;
    for (int i = 0; i < l->ngate; i++) {
        const Gate *g = &l->gate[i];
        if (g->open < 1) box_out(p, r, gate_pos(g), 1.15f, .86f);
        else if (fabsf(p->z - (g->z + .5f) * S) < S * .5f && fabsf(p->x - (g->x + .5f) * S) < S) {      // his niche is full of him
            float e = (g->x + .5f) * S + g->side * (S * .5f - r);
            p->x = g->side > 0 ? minf(p->x, e) : maxf(p->x, e);
        }
    }
    const Secret *s = &l->secret;
    if (s->x && HC * (1 - s->open) > feet + .1f) {
        v3 c = mad(slab_pos(), V(DX[s->dir], 0, DZ[s->dir]), -SLAB * .5f);
        box_out(p, r, c, DX[s->dir] ? SLAB * .5f : 1.3f, DZ[s->dir] ? SLAB * .5f : 1.3f);
    }
}

// ---------------------------------------------------------------- the picture

// a block of stone: its sides lit and papered like walls
static int block(const char *name, v3 lo, v3 hi, float u, int set) {
    Vtx v[20];
    uint32_t ix[30];
    int n = 0, m = 0;
    v3 N[5] = {{0, 0, 1}, {0, 0, -1}, {1, 0, 0}, {-1, 0, 0}, {0, 1, 0}}, U[5] = {{1, 0, 0}, {-1, 0, 0}, {0, 0, -1}, {0, 0, 1}, {1, 0, 0}};
    for (int f = 0; f < 5; f++) {
        v3 up = cross(N[f], U[f]), c = mul(add(lo, hi), .5f), h = mul(sub(hi, lo), .5f);
        float hn = fabsf(N[f].x) * h.x + fabsf(N[f].y) * h.y + fabsf(N[f].z) * h.z, hu = fabsf(U[f].x) * h.x + fabsf(U[f].z) * h.z, hv = fabsf(up.y) * h.y + fabsf(up.z) * h.z + fabsf(up.x) * h.x;
        for (int k = 0; k < 4; k++) {
            float a = k == 1 || k == 2 ? 1 : -1, b = k >= 2 ? 1 : -1;
            v3 p = add(mad(mad(c, N[f], hn), U[f], a * hu), mul(up, b * hv));
            v[n + k] = (Vtx){.p = {p.x, p.y, p.z}, .n = {(int8_t)(N[f].x * 127), (int8_t)(N[f].y * 127), (int8_t)(N[f].z * 127)}, .t = {(int8_t)(U[f].x * 127), (int8_t)(U[f].y * 127), (int8_t)(U[f].z * 127)},
                             .uv = {(a * hu + hu) * u, -(b * hv + hv) * u}, .lm = {1, 0}, .c = {255, 255, 255, 255}};
        }
        uint32_t e[6] = {n, n + 1, n + 2, n, n + 2, n + 3};
        memcpy(ix + m, e, 24);
        n += 4; m += 6;
    }
    return mesh_new(name, v, n, ix, m, set);
}

void things_load(void) {
    m_coin = mesh_id("coin"); m_scarab = mesh_id("scarab"); m_jackal = mesh_id("anubis"); m_jackal_far = mesh_id("anubis_far"); m_shard = mesh_id("shard");
}

// the slab wears what the walls about it wear, or a picture
static void slab_make(void) {
    static uint32_t made;
    static int set[2] = {-1, -1};
    const Level *l = G.l;
    const Secret *s = &l->secret;
    if (!s->x || made == l->seed + 1) return;
    static const int PIC[5] = {M_GODS1, M_MURAL1, M_GRAN0, M_REL0, M_ASHLAR}, PLAIN[5] = {M_ASHLAR, M_LIME, M_RED, M_OLD, M_ROCK};
    int st = l->c[at(l, s->x + DX[s->dir], s->z + DZ[s->dir])].style, mat[2] = {PIC[st], PLAIN[st]};
    made = l->seed + 1;
    r_finish();
    for (int i = 0; i < 2; i++) {
        char a[32], b[32];
        snprintf(a, 32, "%s_c", mat_names[mat[i]]); snprintf(b, 32, "%s_n", mat_names[mat[i]]);
        r_set_free(set[i]);
        set[i] = r_set(r_tex(a), r_tex(b), r_tex("env"), -1);
    }
    if (m_slab < 0) {
        m_slab = block("slab", V(-S / 2, 0, -SLAB), V(S / 2, HP, 0), 1 / S, set[0]);
        block("slab_up", V(-S / 2, HP, -SLAB), V(S / 2, HC, 0), 1 / S, set[1]);
        m_plinth = block("plinth", V(-1.17f, 0, -.88f), V(1.17f, PLINTH, .88f), .5f, r_set(r_tex("stone_c"), r_tex("stone_n"), r_tex("env"), -1));
    } else { mesh_set(m_slab, set[0]); mesh_set(m_slab + 1, set[1]); }
}

void things_draw(void) {
    const Level *l = G.l;
    static const float dark[3] = {0, 0, 0};
    slab_make();
    // shadows first
    for (int i = 0; i < G.nbug; i++) if (!G.bug[i].got && cell_seen(at(l, cellof(G.bug[i].p.x), cellof(G.bug[i].p.z)))) ground(V(G.bug[i].p.x, .014f, G.bug[i].p.z), G.bug[i].yaw, .55f, .55f, 10, dark, 1, .6f, 1);
    if (cell_seen(at(l, cellof(G.cat.p.x), cellof(G.cat.p.z)))) {
        float k = clampf(1 - G.cat.p.y * .4f, .3f, 1), y = G.cat.state == CAT_WAIT ? G.cat.p.y : 0;
        ground(V(G.cat.p.x, y + .016f, G.cat.p.z), -G.cat.yaw + 3.1416f, .52f * k, lerpf(.95f, .62f, G.cat.pose.sit) * k, 10, dark, 1, .62f * k, 1);
    }
    sprites_flush();
    for (int i = 0; i < l->ncoin; i++) {
        const Coin *c = &l->coin[i];
        if (c->got || !cell_seen(c->cell) || r_tris > TRI_FULL) continue;
        v3 p = add(c->p, V(0, c->loose == 1 ? 0 : .04f * sinf(G.time * 2.4f + i), 0)), d = sub(p, g_cam.p);
        float dist = len(d);
        if (dist > 22 || dot(d, g_fwd) < 0) continue;
        m4 m = m4mul(m4trans(p), m4roty(G.time * (c->loose == 1 ? 9 : 2.1f) + i * .7f));
        draw_mesh(m_coin, &m, p, one, 1, 1, .10f, P_PROP);
        float tw = powf(maxf(sinf(G.time * 2.7f + i * 1.3f), 0), 14);
        if (tw > .05f) sprite(mad(p, norm(d), -.14f), .34f * tw, .34f * tw, 9, one, 2.5f, tw, 0, .3f);
    }
    for (int i = 0; i < 24; i++) if (G.fly[i].t > 0) {
        float t = G.fly[i].t;
        v3 p = add(lerp3(G.fly[i].a, G.fly[i].b, t), V(0, .55f * 4 * t * (1 - t) * .5f, 0));
        m4 m = m4mul(m4trans(p), m4mul(m4roty(t * 9 + i), m4scale(.62f)));
        draw_mesh(m_coin, &m, p, one, 1, 1, .15f, P_PROP);
    }
    for (int i = 0; i < G.nbug; i++) {
        const Bug *b = &G.bug[i];
        if (b->got || !cell_seen(at(l, cellof(b->p.x), cellof(b->p.z)))) continue;
        static const float au[4] = {1.5f, 1.05f, .42f, 0};
        float j = b->speed > .3f ? sinf(G.time * 42 + i) : 0;
        m4 m = m4mul(m4trans(add(b->p, V(0, .006f + .006f * fabsf(j), 0))), m4mul(m4roty(b->yaw + .05f * j), m4mul(m4rotz(.07f * j), m4scale(4.6f))));
        v3 q = add(b->p, V(0, .22f, 0));
        draw_mesh(m_scarab, &m, q, au, .55f, .95f, .16f, P_PROP);
        sprite(q, .95f, .95f, 1, GOLD, 1, .22f, 0, 0);
        float tw = powf(maxf(sinf(G.time * 3.1f + i * 2), 0), 10);
        sprite(mad(q, norm(sub(g_cam.p, q)), .2f), .4f * tw, .4f * tw, 9, one, 2.5f, tw, 0, .4f);
    }
    for (int k = 0; k < 48; k++) if (G.shard[k].life > 0) {
        v3 p = G.shard[k].p, y = G.shard[k].n, x = norm(cross(y, V(cosf(G.shard[k].a), .3f, sinf(G.shard[k].a))));
        if (!cell_seen(at(l, cellof(p.x), cellof(p.z)))) continue;
        float s = (1.1f + .9f * (k % 5) / 5) * minf(G.shard[k].life, 1);
        m4 m = m4basis(mul(x, s), mul(y, s), mul(cross(x, y), s), p);
        draw_mesh(m_shard, &m, add(p, V(0, .2f, 0)), one, 1, 1, 0, P_PROP);
    }
    // the guardians, each on his stone
    for (int i = 0; i < l->ngate; i++) {
        const Gate *g = &l->gate[i];
        if (!cell_seen(at(l, g->x, g->z)) && !cell_seen(at(l, g->x, g->z + 1))) continue;
        v3 p = gate_pos(g), la = add(centre(g->x, g->z + (g_cam.p.z > (g->z + .5f) * S ? 1 : -1)), V(0, 1.2f, 0));
        m4 a = m4trans(p), b = m4trans(add(p, V(0, PLINTH, 0)));
        draw_mesh(m_plinth, &a, la, one, 1, -1, 0, P_PROP);
        draw_mesh(len(sub(p, g_cam.p)) > 6 ? m_jackal_far : m_jackal, &b, la, one, 1, 1, 0, P_PROP);
        v3 bo = add(g->bowl, V(0, .80f, 0));
        int n = mini(9, (g->paid * 9 + g->price - 1) / g->price);
        for (int k = 0; k < n; k++) {
            float w = k * 2.4f, q = k ? .10f : 0;
            m4 m = m4mul(m4trans(add(bo, V(cosf(w) * q, .018f * k, sinf(w) * q))), m4mul(m4roty(w), m4mul(m4rotx(1.35f), m4scale(.75f))));
            draw_mesh(m_coin, &m, add(bo, V(0, .2f, 0)), one, 1, 1, .08f, P_PROP);
        }
        if (g->open > 0) sprite(add(bo, V(0, .15f, 0)), 1.4f, 1.4f, 1, GOLD, 1.5f, .5f * (1 - g->open), 0, 0);
    }
    const Secret *s = &l->secret;
    if (s->x && s->open < 1 && (cell_seen(at(l, s->x, s->z)) || cell_seen(at(l, s->x + DX[s->dir], s->z + DZ[s->dir])))) {
        v3 p = slab_pos(), o = V(DX[s->dir], 0, DZ[s->dir]), t = V(o.z, 0, -o.x);
        m4 m = m4mul(m4trans(add(p, V(0, -HC * smooth(0, 1, s->open), 0))), m4roty(atan2f(o.x, o.z)));
        v3 la = add(mad(p, o, .5f), V(0, 1.5f, 0));
        draw_mesh(m_slab, &m, la, one, 1, -1, 0, P_PROP);
        draw_mesh(m_slab + 1, &m, add(la, V(0, 1.4f, 0)), one, 1, -1, 0, P_PROP);
        // daylight in the cracks, once you know
        float k = (s->known ? .75f : .16f) * (.8f + .2f * sinf(G.time * 2.3f));
        static const float day[3] = {1, .88f, .62f};
        float uv[4] = {.115f, .01f, .135f, .24f};
        for (int e = -1; e <= 1; e += 2) {
            v3 q = add(mad(mad(p, t, e * (S / 2 - .012f)), o, .012f), V(0, 0, 0)), w = mul(t, .022f), h = V(0, HC * (1 - s->open), 0);
            v3 c[4] = {sub(q, w), add(q, w), add(add(q, w), h), add(sub(q, w), h)};
            sprite_quad(c, uv, set_sprites, day, 1.6f, k, 0);
        }
    }
    if (s->x && !s->taken && s->open > 0) sprite(add(l->prop[s->chest].p, V(0, .7f, 0)), 2.2f, 2.0f, 1, GOLD, 1.2f, .35f, 0, 0);
    // the way out: nothing but light
    if (cell_seen(at(l, cellof(l->door.x), cellof(l->door.z + .2f)))) {
        static const float day[3] = {1, .96f, .86f};
        float uv[4] = {.120f, .115f, .130f, .135f};
        for (int k = 0; k < 2; k++) {
            float w = k ? 1.02f : .92f, h = k ? 2.95f : 2.80f;
            v3 d = add(l->door, V(0, 0, k ? .004f : .008f)), c[4] = {add(d, V(-w, 0, 0)), add(d, V(w, 0, 0)), add(d, V(w, h, 0)), add(d, V(-w, h, 0))};
            sprite_quad(c, uv, set_sprites, day, k ? .8f : 3.2f, k ? .5f : 1, 1);
        }
        sprite(add(l->door, V(0, 1.5f, .25f)), 6.2f, 6.4f, 1, day, 1.6f, .55f, 0, 0);
        v3 f = add(l->door, V(0, .02f, 1.5f));
        ground(f, 0, 2.6f, 3.4f, 0, day, 1.1f, .40f, 0);
    }
    if (cell_seen(at(l, cellof(G.cat.p.x), cellof(G.cat.p.z))) || len(sub(G.cat.p, g_cam.p)) < 2) r_keep = 0, cat_draw(&G.cat.pose, G.cat.p, G.cat.yaw, CATS);
}
