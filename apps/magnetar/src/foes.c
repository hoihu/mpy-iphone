// The machines: what they see and hear, how they move, shoot and break.
#include "game.h"

Foe foe[NFOE];
static int m_wasp, m_body, m_up, m_low, m_plate, m_warden, m_shield, m_boss, m_eye, m_bplate, m_bgun;

void foes_load(void) {
    m_wasp = mesh_id("wasp"); m_body = mesh_id("strider_body"); m_up = mesh_id("strider_upper"); m_low = mesh_id("strider_lower"); m_plate = mesh_id("plate_side");
    m_warden = mesh_id("warden"); m_shield = mesh_id("shield"); m_boss = mesh_id("boss_body"); m_eye = mesh_id("boss_eye"); m_bplate = mesh_id("boss_plate"); m_bgun = mesh_id("boss_gun");
}
void foes_clear(void) { memset(foe, 0, sizeof foe); }

static const float SIZE[F_KINDS] = {.36f, .56f, .60f, 1.30f}, HP[F_KINDS] = {54, 180, 220, 2700};
static v3 fwd(const Foe *f) { return V(sinf(f->yaw), 0, cosf(f->yaw)); }          // models face +z
static v3 rgt(const Foe *f) { return V(cosf(f->yaw), 0, -sinf(f->yaw)); }
v3 foe_mid(const Foe *f) { return f->kind == F_WARDEN ? add(f->p, V(0, .38f, 0)) : f->p; }
float foe_size(const Foe *f) { return SIZE[f->kind]; }

Foe *foe_new(int kind, v3 p) {
    for (int i = 0; i < NFOE; i++) if (!foe[i].used) {
        Foe *f = &foe[i];
        memset(f, 0, sizeof *f);
        f->used = 1; f->kind = kind; f->p = p; f->zone = G.zone; f->seed = gr(0, 100);
        f->max = f->hp = HP[kind] * (1 + .22f * G.loop); f->cool = gr(.9f, 2.2f); f->born = 0; f->goal = p; f->last = G.p;
        f->yaw = atan2f(G.p.x - p.x, G.p.z - p.z); f->shield = kind == F_WARDEN; f->plates = kind == F_STRIDER ? 3 : 0;
        for (int k = 0; k < 6; k++) f->plate[k] = kind == F_BOSS ? 1 : 0;
        for (int k = 0; k < 4; k++) { f->foot[k] = f->ff[k] = V(p.x, 0, p.z); f->ft[k] = 1; }
        f->lost = 9;
        // they arrive on a bolt of the field
        fx_arc(V(p.x + gr(-.6f, .6f), Z[G.zone].h, p.z + gr(-.6f, .6f)), p, .20f, C_BLUE, .45f); fx_arc(V(p.x, 0, p.z), p, .14f, C_BLUE, .35f);
        fx_light(p, 2, 5, 9, 8, .45f); fx_glint(p, 2.4f, C_BLUE, .4f); fx_sparks(p, V(0, 0, 0), 18, 5, C_BLUE);
        fx_at("arrive", p, .8f, kind == F_WASP ? 3 : kind == F_BOSS ? -8 : -2);
        return f;
    }
    return NULL;
}

static float sphere(v3 o, v3 d, v3 c, float r) {
    v3 q = sub(c, o); float b = dot(q, d), h = r * r - (dot(q, q) - b * b);
    if (h < 0) return 1e9f;
    float t = b - sqrtf(h);
    return t > 0 ? t : b + sqrtf(h) > 0 ? 0 : 1e9f;
}
static v3 shield_at(const Foe *f) { return add(mad(f->p, fwd(f), .72f), V(0, .36f, 0)); }
static v3 eye_at(const Foe *f) { return mad(add(f->p, V(0, -.05f, 0)), fwd(f), 1.12f); }

float foe_ray(Foe *f, v3 o, v3 d, float max, float grow, int *part) {
    float t = 1e9f; int pt = 0;
    if (f->kind == F_WASP) {
        t = sphere(o, d, f->p, .27f + grow);
        for (int s = -1; s <= 1; s += 2) t = minf(t, sphere(o, d, mad(f->p, rgt(f), s * .46f), .17f + grow));
    } else if (f->kind == F_STRIDER) {
        t = sphere(o, d, f->p, .50f + grow);
        float side = dot(sub(mad(o, d, t), f->p), rgt(f));
        if (t < 1e8f && fabsf(side) > .22f && (f->plates & (side > 0 ? 1 : 2))) pt = 1;
        float e = sphere(o, d, mad(f->p, fwd(f), .55f), .16f + grow);
        if (e < t + .05f) { t = e; pt = 2; }
        for (int k = 0; k < 4; k++) { float q = sphere(o, d, add(mul(add(f->p, f->foot[k]), .5f), V(0, .25f, 0)), .16f + grow); if (q < t) { t = q; pt = 0; } }
    } else if (f->kind == F_WARDEN) {
        t = sphere(o, d, add(f->p, V(0, .36f, 0)), .52f + grow);
        float h = sphere(o, d, add(f->p, V(0, .92f, 0)), .19f + grow), l = sphere(o, d, add(f->p, V(0, -.40f, 0)), .28f + grow);
        if (l < t) t = l;
        if (h < t) { t = h; pt = 2; }
        if (f->shield) {                                     // a plate between it and you
            v3 n = fwd(f), c = shield_at(f); float dn = dot(d, n);
            if (dn < -.15f) { float q = dot(sub(c, o), n) / dn; v3 e = sub(mad(o, d, q), c); if (q > 0 && q < t + .6f && fabsf(dot(e, rgt(f))) < .62f + grow * .5f && fabsf(e.y) < .76f + grow * .5f) { t = q; pt = 1; } }
        }
    } else {
        t = sphere(o, d, f->p, 1.24f + grow);
        if (t < 1e8f) {
            v3 h = sub(mad(o, d, t), f->p); float a = atan2f(h.x, h.z) - f->yaw - f->spin;
            int s = (int)floorf((a / 6.2832f + 100) * 6 + .5f) % 6;
            pt = f->plate[s] > 0 ? 1 : 0;
            float e = sphere(o, d, eye_at(f), .40f + grow);
            if (!pt && e < 1e8f) { pt = 2; t = minf(t, e); }
        }
    }
    if (part) *part = pt;
    return t <= max ? t : 1e9f;
}

int foe_rippable(const Foe *f, v3 from, v3 *at) {
    v3 d = sub(from, f->p); d.y = 0; d = norm(d);
    if (f->kind == F_WARDEN && f->shield && dot(d, fwd(f)) > .1f) { *at = shield_at(f); return 1; }
    if (f->kind == F_STRIDER && f->plates) {
        float s = dot(d, rgt(f)); int bit = s > 0 ? 1 : 2;
        if (!(f->plates & bit)) { bit ^= 3; if (fabsf(s) > .35f) return 0; s = -s; }
        *at = mad(f->p, rgt(f), s > 0 ? .5f : -.5f); return 1;
    }
    if (f->kind == F_BOSS && f->dying <= 0) {
        float a = atan2f(d.x, d.z) - f->yaw - f->spin; int s = (int)floorf((a / 6.2832f + 100) * 6 + .5f) % 6;
        if (f->plate[s] > 0) { float b = f->yaw + f->spin + s * 1.0472f; *at = add(f->p, V(sinf(b) * 1.45f, 0, cosf(b) * 1.45f)); return 1; }
    }
    return 0;
}
void foe_rip(Foe *f, v3 from) {
    v3 at;
    if (!foe_rippable(f, from, &at)) return;
    int k = f->kind == F_WARDEN ? O_SHIELD : f->kind == F_BOSS ? O_BPLATE : O_PLATE;
    v3 to = norm(sub(from, at));
    Obj *o = obj_new(k, at, mul(to, 5));
    if (o) { o->st = OS_PULL; o->heat = .5f; }
    if (f->kind == F_WARDEN) f->shield = 0;
    else if (f->kind == F_STRIDER) f->plates &= dot(sub(at, f->p), rgt(f)) > 0 ? 2 : 1;
    else { v3 d = sub(at, f->p); float a = atan2f(d.x, d.z) - f->yaw - f->spin; f->plate[(int)floorf((a / 6.2832f + 100) * 6 + .5f) % 6] = 0; }
    f->stun = maxf(f->stun, f->kind == F_BOSS ? 1.2f : 1.8f); f->flash = 1;
    fx_sparks(at, to, 36, 8, C_WARM); fx_light(at, 5, 3, 1.4f, 6, .25f); fx_at("rip", at, 1, f->kind == F_BOSS ? -4 : 0); plat_buzz(90, .8f);
    G.shake = maxf(G.shake, .3f);
    score(f->kind == F_BOSS ? 150 : 80, "RIPPED OFF", at);
}

static void die(Foe *f, int how) {
    f->dying = .001f; f->hp = 0;
    static const int S[F_KINDS] = {100, 200, 300, 3000};
    G.kills++;
    const char *w = f->kind == F_BOSS ? "ATLAS HAS FALLEN" : how == 1 ? "RETURNED TO SENDER" : how == 2 ? "BLOWN APART" : !f->aware ? "NEVER SAW YOU" : "DESTROYED";
    score((int)(S[f->kind] * (how == 1 ? 1.5f : !f->aware && G.dark > .5f ? 2 : 1)), w, foe_mid(f));
    if (how == 1 && G.slow < .3f && rndf(&G.r) < .4f) G.slowt = maxf(G.slowt, .35f);
}

void foe_hit(Foe *f, float dmg, v3 at, v3 dir, int how) {
    if (f->dying > 0) return;
    int hidden = !f->aware && G.dark > .5f;
    if (how == 0) dmg *= hidden ? 2 : 1;
    if (how == 2 && f->kind == F_WARDEN && f->shield) dmg *= .5f;
    if (f->kind == F_BOSS) {
        // thrown things and blasts break its plates
        v3 h = sub(at, f->p); float a = atan2f(h.x, h.z) - f->yaw - f->spin; int s = (int)floorf((a / 6.2832f + 100) * 6 + .5f) % 6;
        if (how && f->plate[s] > 0) {
            f->plate[s] -= dmg / 150;
            if (f->plate[s] <= 0) { f->plate[s] = 0; Obj *o = obj_new(O_BPLATE, mad(f->p, norm(h), 1.6f), add(mul(norm(h), 4), V(0, 3, 0))); if (o) o->heat = 1; fx_boom(mad(f->p, norm(h), 1.4f), .8f, 1); fx_at("rip", at, 1, -4); }
            dmg *= .3f;
        }
    }
    f->hp -= dmg; f->flash = 1;
    f->aware = 1; f->lost = 0; f->last = G.p;
    if (f->kind != F_BOSS) f->v = mad(f->v, dir, clampf(dmg * .05f, 0, 4));
    if (how && dmg > 25) f->stun = maxf(f->stun, f->kind == F_BOSS ? .15f : .5f);
    if (f->hp <= 0) die(f, how);
}

// ---------------------------------------------------------------- thinking

static void turn(Foe *f, v3 to, float speed, float dt) { float d = wrapa(atan2f(to.x, to.z) - f->yaw); f->yaw = wrapa(f->yaw + clampf(d, -speed * dt, speed * dt)); }

static void shoot(Foe *f, v3 from, v3 dir, float speed, float dmg) {
    Obj *o = obj_new(O_SLUG, from, mul(dir, speed));
    if (!o) return;
    o->st = OS_SHOT; o->from = (int)(f - foe); o->t = 0; o->dmg = dmg;
    fx_light(from, 2.4f, 1.0f, .3f, 4, .10f); fx_glint(from, .55f, C_FIRE, .07f);
    fx_at("shell", from, .55f, gr(-1.5f, 1.5f) - (f->kind == F_WASP ? 0 : 4));
}
static v3 lead(v3 from, float speed, float err) {
    v3 t = V(G.p.x, G.p.y + G.eye * .78f, G.p.z); float l = len(sub(t, from));
    t = mad(t, G.v, clampf(l / speed, 0, 1.2f) * .45f);
    return norm(add(norm(sub(t, from)), mul(gdir(), err)));
}

static void wasp(Foe *f, float dt, float dist, int see) {
    f->t -= dt;
    if (f->t <= 0) {
        f->t = gr(1.1f, 2.6f);
        v3 c = f->aware || G.dark < .5f ? G.p : f->last;
        for (int k = 0; k < 8; k++) {
            float a = gr(0, 6.28f), r = f->aware ? gr(4.5f, 8.5f) : gr(2, 7);
            f->goal = V(c.x + cosf(a) * r, gr(1.7f, minf(3.7f, Z[G.zone].h - 1.6f)), c.z + sinf(a) * r);
            if (!inside(f->goal) && zone_at(f->goal.x, f->goal.z) == G.zone && clear_(f->p, f->goal)) break;
            if (k == 7) f->goal = add(f->p, mul(gdir(), 1.2f));
        }
    }
    v3 d = sub(f->goal, f->p); float l = len(d);
    v3 want = mul(norm(d), minf(l * 1.8f, f->aware ? 5.2f : 2.6f));
    f->v = lerp3(f->v, want, 1 - expf(-dt * 2.6f));
    f->p.y += sinf(G.time * 2.3f + f->seed) * dt * .22f;
    turn(f, f->aware ? sub(G.p, f->p) : f->v, 4.5f, dt);
    float side = dot(f->v, rgt(f)), along = dot(f->v, fwd(f));
    f->bank += (clampf(-side * .11f, -.6f, .6f) - f->bank) * minf(1, dt * 5);
    v3 q = sub(V(G.p.x, G.p.y + 1.2f, G.p.z), f->p);
    float pw = f->aware ? atan2f(-q.y, sqrtf(q.x * q.x + q.z * q.z)) * .7f : .12f;
    f->pitch += (pw + clampf(along * .06f, -.3f, .4f) - f->pitch) * minf(1, dt * 5);
    if (f->aware && see && dist < 16) f->cool -= dt;
    if (f->cool <= 0 && f->windup <= 0) { f->windup = .55f; f->burst = 2 + (G.loop > 0) + (G.room > 1); fx_at("charge", f->p, .35f, 2); }
    if (f->windup > 0) {
        f->windup -= dt;
        if (f->windup <= 0) {
            v3 g = add(mad(f->p, fwd(f), .45f), V(0, -.18f, 0));
            shoot(f, g, lead(g, 11, .035f), 10.5f + G.loop * 1.2f, 8);
            if (--f->burst > 0) f->windup = .17f; else f->cool = gr(1.7f, 3.2f) / (1 + .15f * G.loop);
        }
    }
}

static void walk(Foe *f, float dt, float speed, float keep, int see) {
    float dist = len(sub(G.p, f->p));
    v3 w = {0};
    if (f->aware || G.dark < .5f) {
        if (!see || dist > keep) w = flow_dir(G.zone, f->p);
        else { f->t -= dt; if (f->t <= 0) { f->t = gr(1, 2.5f); f->ripside = gr(-1, 1); } w = add(mul(rgt(f), f->ripside), mul(fwd(f), dist < keep * .6f ? -.8f : 0)); }
    } else {
        f->t -= dt;
        if (f->t <= 0 || len(sub(f->goal, f->p)) < .6f) { f->t = gr(2, 4); float a = gr(0, 6.28f); f->goal = add(f->p, V(cosf(a) * 3, 0, sinf(a) * 3)); }
        w = norm(V(f->goal.x - f->p.x, 0, f->goal.z - f->p.z)); speed *= .5f;
    }
    for (int i = 0; i < NFOE; i++) if (&foe[i] != f && foe[i].used && foe[i].kind != F_WASP) { v3 d = sub(f->p, foe[i].p); d.y = 0; float l = len(d); if (l < 1.7f && l > .01f) w = mad(w, d, 1.2f * (1.7f - l) / l); }
    f->v.x += (w.x * speed - f->v.x) * minf(1, dt * 4); f->v.z += (w.z * speed - f->v.z) * minf(1, dt * 4);
}

static void strider(Foe *f, float dt, float dist, int see) {
    walk(f, dt, 2.1f + .2f * G.loop, 7.5f, see);
    turn(f, f->aware ? sub(G.p, f->p) : f->v, 2.3f, dt);
    v3 q = sub(V(G.p.x, G.p.y + 1.1f, G.p.z), f->p);
    f->pitch += ((f->aware ? clampf(atan2f(-q.y, sqrtf(q.x * q.x + q.z * q.z)), -.3f, .3f) : 0) - f->pitch) * minf(1, dt * 4);
    if (f->aware && see && dist < 18 && fabsf(wrapa(atan2f(q.x, q.z) - f->yaw)) < .35f) f->cool -= dt;
    if (f->cool <= 0 && f->windup <= 0) { f->windup = .7f; f->burst = 4 + G.loop; fx_at("charge", f->p, .8f, -4); }
    if (f->windup > 0) {
        f->windup -= dt;
        if (f->windup <= 0) {
            v3 g = add(mad(f->p, fwd(f), 1.02f), add(mul(rgt(f), f->burst & 1 ? .10f : -.10f), V(0, -.07f, 0)));
            shoot(f, g, lead(g, 13, .03f), 12.5f + G.loop, 10); f->v = mad(f->v, fwd(f), -.5f);
            if (--f->burst > 0) f->windup = .15f; else f->cool = gr(2.2f, 3.6f) / (1 + .15f * G.loop);
        }
    }
}

static void warden(Foe *f, float dt, float dist, int see) {
    walk(f, dt, 1.7f, 4.5f, see);
    turn(f, f->aware ? sub(G.p, f->p) : f->v, f->shield ? 1.35f : 2.4f, dt);
    if (f->aware && see && dist < 13) f->cool -= dt;
    if (f->cool <= 0 && f->windup <= 0) { f->windup = .8f; fx_at("charge", f->p, .8f, -7); }
    if (f->windup > 0) {
        f->windup -= dt;
        if (f->windup <= 0) {
            for (int k = 0; k < 6; k++) { v3 g = add(mad(f->p, fwd(f), .85f), add(mul(rgt(f), k & 1 ? .6f : -.6f), V(0, .10f, 0))); shoot(f, g, lead(g, 10, .085f), 9.5f + G.loop, 9); }
            f->v = mad(f->v, fwd(f), -2.2f); f->cool = gr(2.6f, 3.8f);
        }
    }
}

static void boss(Foe *f, float dt, float dist, int see) {
    (void)dist;
    float life = f->hp / f->max;
    int ph = life > .66f ? 0 : life > .33f ? 1 : 2;
    if (ph > f->phase) {
        f->phase = ph; f->cool = 1.6f; f->beamt = 0;
        game_say(ph == 1 ? "ATLAS: YOU WERE NOT INVITED. BURN." : "ATLAS: THEN WE ALL GO INTO THE STAR.", 1, 4);
        fx_at("alarm", f->p, .45f, 0);
        fx_boom(mad(f->p, V(0, 1, 0), 1.2f), 1.2f, 1);
        for (int k = 0; k < 6; k++) if (f->plate[k] > 0 && ph == 2) f->plate[k] = minf(f->plate[k], .5f);
        if (ph == 2) for (int k = 0; k < Z[G.zone].nlamp; k++) if (k & 1) { Z[G.zone].lamp[k].hp = 0; Z[G.zone].lamp[k].flick = 1.5f; fx_sparks(Z[G.zone].lamp[k].p, V(0, -1, 0), 24, 5, C_WARM); }
    }
    // it circles the heart, always on your side of it
    v3 d = sub(G.p, CORE); float a = atan2f(d.x, d.z) + .75f * sinf(G.time * .23f + f->seed);
    f->goal = V(CORE.x + sinf(a) * 6.6f, 3.3f + .5f * sinf(G.time * .9f), CORE.z + cosf(a) * 6.6f);
    v3 c = sub(f->p, CORE); float ca = atan2f(c.x, c.z), da = wrapa(a - ca);
    v3 tan_ = V(cosf(ca), 0, -sinf(ca)), want = add(mul(tan_, clampf(da * 5, -3.4f, 3.4f)), mul(norm(V(c.x, 0, c.z)), (6.6f - sqrtf(c.x * c.x + c.z * c.z)) * 1.5f));
    f->v.x += (want.x - f->v.x) * minf(1, dt * 1.6f); f->v.z += (want.z - f->v.z) * minf(1, dt * 1.6f); f->v.y = (f->goal.y - f->p.y) * 1.5f;
    turn(f, sub(G.p, f->p), ph == 2 ? 1.7f : 1.3f, dt);
    f->spin = wrapa(f->spin + dt * (.35f + .25f * ph) * (f->stun > 0 ? .2f : 1));
    v3 e = eye_at(f), t = V(G.p.x, G.p.y + 1, G.p.z);
    f->pitch += (clampf(atan2f(-(t.y - f->p.y), len(V(t.x - f->p.x, 0, t.z - f->p.z))), -.4f, .5f) * .6f - f->pitch) * minf(1, dt * 2);
    if (f->beamt > 0) {                                      // the ray: it sweeps after you, slower than you run
        f->beamt -= dt;
        if (f->beamt > 2.6f) { f->beamp = lerp3(f->beamp, V(G.p.x, 0, G.p.z), minf(1, dt * 3)); fx_arc(e, f->beamp, .04f, C_RED, .05f); f->windup = 1; }
        else {
            v3 w = sub(V(G.p.x, 0, G.p.z), f->beamp); f->beamp = mad(f->beamp, norm(w), minf(len(w), dt * (3.0f + .35f * G.loop)));
            v3 dir = norm(sub(f->beamp, e)), n; float l = ray(e, dir, 40, &n); v3 hit = mad(e, dir, l);
            f->beam = 1; f->last = hit;
            fx_light(mad(hit, n, .3f), 6, 1.4f, .4f, 6, .08f);
            if (rndf(&G.r) < dt * 40) { fx_sparks(hit, n, 4, 6, C_FIRE); fx_smoke(hit, .3f, .4f, 1); }
            if (rndf(&G.r) < dt * 14) fx_decal(hit, n, .5f, S_SCORCH, .7f);
            v3 pd = sub(V(G.p.x, G.p.y + .9f, G.p.z), e); float along = dot(pd, dir); v3 off = sub(pd, mul(dir, along));
            if (along > 0 && along < l + .6f && len(off) < .62f) hurt(52 * dt, e);
            plat_loop(2, "ray", clampf(1.4f - len(sub(hit, G.p)) * .06f, .3f, 1), -G.slow * 7);
            if (f->beamt <= 0) { f->beam = 0; f->cool = 1.6f; plat_loop(2, "ray", 0, 0); }
        }
        return;
    }
    f->cool -= dt * (1 + .12f * G.loop);
    if (f->cool <= 0 && see) {
        if (f->burst <= 0) { f->beamp.y = 0; int k = rndi(&G.r, ph ? 4 : 3); f->phase = ph; f->burst = k == 0 ? 200 + 3 + ph : k == 3 ? 300 : 100 + 3 + ph; if (k == 3) { f->beamt = 3.7f; f->beamp = V(G.p.x + gr(-4, 4), 0, G.p.z + gr(-4, 4)); f->burst = 0; fx_at("charge", f->p, 1, -9); return; } }
        int kind = f->burst / 100;
        if (kind == 1) {                                     // a fan of shells from both arms: food for the magnet
            for (int s = -1; s <= 1; s += 2) {
                v3 g = add(mad(f->p, rgt(f), s * 1.75f), mul(fwd(f), 1.3f)), dir = lead(g, 11, 0);
                for (int k = -1; k <= 1; k++) shoot(f, g, norm(mad(dir, rgt(f), k * .14f + s * .04f)), 11 + G.loop, 9);
            }
            f->cool = .42f;
        } else {
            int n = 0; for (int i = 0; i < NOBJ; i++) n += ob[i].used && ob[i].kind == O_MINE;
            if (n < 7) { Obj *o = obj_new(O_MINE, add(f->p, V(0, -1.6f, 0)), add(mul(gdir(), 2), V(0, -1, 0))); if (o) { o->from = 0; o->smoke = .5f; fx_at("arrive", o->p, .7f, 8); fx_sparks(o->p, V(0, -1, 0), 10, 4, C_BLUE); } }
            f->cool = .5f;
        }
        f->burst--;
        if (f->burst % 100 == 0) { f->burst = 0; f->cool = gr(1.8f, 2.8f) - .4f * ph; }
    }
}

static void end_of_boss(Foe *f, float dt) {
    f->dying += dt; f->beam = 0;
    f->p.y -= dt * .28f; f->yaw += dt * 1.1f; f->pitch += dt * .10f;
    f->t -= dt;
    if (f->dying < 4.2f && f->t <= 0) { f->t = gr(.12f, .42f); v3 q = add(f->p, mul(gdir(), 1.25f)); fx_boom(q, gr(.7f, 1.3f), 1); for (int k = 0; k < 6; k++) if (f->plate[k] > 0 && rndf(&G.r) < .4f) { f->plate[k] = 0; Obj *o = obj_new(O_BPLATE, q, add(mul(norm(sub(q, f->p)), 6), V(0, 4, 0))); if (o) o->heat = 1; break; } }
    fx_arc(add(f->p, mul(gdir(), 1.2f)), add(CORE, mul(gdir(), 1)), .22f, C_BLUE, .06f);
    if (f->dying > 4.4f) {
        f->used = 0;
        for (int k = 0; k < 5; k++) fx_boom(add(f->p, mul(gdir(), k * .5f)), k ? 2.6f : 4.6f, 1);
        fx_light(f->p, 60, 40, 26, 30, 1.2f); G.flash = 1; G.shake = 2; G.slowt = 1.6f; G.surge = maxf(G.surge, 5); plat_buzz(700, 1);
    }
}

void foes_step(float dt) {
    static float ft;
    ft -= dt;
    if (ft <= 0) { ft = .25f; flow_to(G.zone, G.dark > .5f ? G.p : G.p); }
    v3 pe = V(G.p.x, G.p.y + G.eye - .1f, G.p.z);
    int hum = 0;
    for (int i = 0; i < NFOE; i++) {
        Foe *f = &foe[i];
        if (!f->used) continue;
        f->born += dt; f->flash = maxf(0, f->flash - dt * 5);
        if (f->kind == F_BOSS && f->dying > 0) { end_of_boss(f, dt); continue; }
        if (f->dying > 0) {                                  // down it goes
            f->dying += dt;
            f->v.y -= 7 * dt; f->p = mad(f->p, f->v, dt); f->yaw += dt * (f->kind == F_WASP ? 11 : 1.5f); f->bank += dt * 2; f->pitch += dt * (f->kind == F_WASP ? 0 : .8f);
            if (rndf(&G.r) < dt * 22) { fx_smoke(f->p, .4f, .5f, 1.1f); fx_sparks(f->p, V(0, 1, 0), 3, 4, C_FIRE); }
            float lim = f->kind == F_WASP ? .55f : f->kind == F_STRIDER ? .45f : .7f;
            if (f->dying > lim || inside(V(f->p.x, f->p.y - .25f, f->p.z))) {
                v3 p = f->p; if (p.y < .4f) p.y = .4f;
                int k = f->kind; f->used = 0;
                fx_boom(p, k == F_WASP ? 1.15f : k == F_STRIDER ? 1.9f : 2.2f, 1);
                if (k == F_STRIDER) for (int b = 1; b <= 2; b++) if (f->plates & b) { Obj *o = obj_new(O_PLATE, p, add(mul(gdir(), 5), V(0, 5, 0))); if (o) o->heat = 1; }
                if (k == F_WARDEN && f->shield) { Obj *o = obj_new(O_SHIELD, p, add(mul(gdir(), 4), V(0, 5, 0))); if (o) o->heat = 1; }
            }
            continue;
        }
        v3 m = foe_mid(f); float dist = len(sub(pe, m));
        int los = clear_(m, pe), beam = 0;
        if (!f->aware && G.dark > .5f) {                     // its lamp finds you
            v3 d = norm(sub(pe, m)), l = V(sinf(f->yaw + f->gyaw) * cosf(f->gpitch), -sinf(f->gpitch), cosf(f->yaw + f->gyaw) * cosf(f->gpitch));
            beam = dist < 13 && dot(d, l) > .955f;
        }
        int see = los && (G.dark < .5f || dist < 2.8f || G.noise > .05f || beam || f->kind == F_BOSS);
        if (see) { if (!f->aware && G.dark > .5f) fx_at("found", m, .35f, 0); f->aware = 1; f->lost = 0; f->last = G.p; }
        else { f->lost += dt; if (f->lost > (G.dark > .5f ? 1.3f : 6)) f->aware = 0; }
        f->gyaw = .55f * sinf(G.time * .9f + f->seed); f->gpitch = .16f + .12f * sinf(G.time * 1.3f + f->seed * 2);
        int out = G.surge > 2.2f && f->kind != F_BOSS;       // the star's field stops them
        if (G.surge > 3.6f && f->kind == F_BOSS) out = 1;
        f->stun = maxf(0, f->stun - dt);
        if (out || f->stun > 0 || f->born < .45f) {
            f->windup = 0; f->v = mul(f->v, expf(-dt * 3));
            if (f->kind == F_WASP) { f->bank += sinf(G.time * 19 + f->seed) * dt * 3; f->v.y -= dt * .8f; }
            if (rndf(&G.r) < dt * 7) fx_arc(add(m, mul(gdir(), .3f)), add(m, mul(gdir(), .6f)), .07f, C_BLUE, .08f);
            if (f->kind == F_BOSS) f->spin += dt * .05f;
        } else if (G.state == ST_PLAY || G.state == ST_TITLE) {
            if (f->kind == F_WASP) wasp(f, dt, dist, see); else if (f->kind == F_STRIDER) strider(f, dt, dist, see); else if (f->kind == F_WARDEN) warden(f, dt, dist, see); else boss(f, dt, dist, los);
        }
        // a broken window takes the light ones along
        const Zone *z = &Z[G.zone];
        for (int k = 0; k < z->nwin; k++) if (z->win[k].breach > 0 && z->win[k].breach < 5) {
            v3 d = sub(z->win[k].mid, f->p); float l = len(d);
            if (f->kind == F_WASP) { f->v = add(f->v, mul(norm(d), dt * 70 / (l + 1.5f))); if (l < 1.6f) { f->used = 0; G.kills++; score(180, "INTO THE VOID", f->p); fx_at("arrive", G.p, .5f, 6); } }
            else if (f->kind != F_BOSS) f->v = add(f->v, mul(norm(V(d.x, 0, d.z)), dt * 16 / (l + 2)));
        }
        if (!f->used) continue;
        v3 was = f->p;
        f->p = mad(f->p, f->v, dt);
        if (f->kind == F_WASP) {
            push_out(&f->p, .45f, .3f);
            if (inside(f->p) || f->p.y > z->h - .5f || f->p.y < .5f) { f->p.y = clampf(f->p.y, .5f, z->h - .5f); if (inside(f->p)) f->p = was; f->v = mul(f->v, -.4f); f->t = 0; }
            hum = 1;
        } else if (f->kind == F_BOSS) f->p.y = clampf(f->p.y, 1.9f, 6);
        else {
            v3 q = V(f->p.x, 0, f->p.z); push_out(&q, .55f, .2f);
            if (zone_at(q.x, q.z) != f->zone) { q.x = was.x; q.z = was.z; f->v = V(0, 0, 0); }
            f->p.x = q.x; f->p.z = q.z;
            float h = f->kind == F_STRIDER ? 1.02f + .03f * sinf(G.time * 5 + f->seed) - (out || f->stun > 0 ? .30f : 0) : 1.12f + .07f * sinf(G.time * 1.9f + f->seed) - (f->stun > 0 ? .2f : 0);
            f->p.y += (h - f->p.y) * minf(1, dt * 5);
        }
        if (f->kind == F_STRIDER) for (int k = 0; k < 4; k++) {          // feet
            float sx = k & 1 ? 1 : -1, sz = k & 2 ? 1 : -1;
            v3 rest = add(f->p, add(mul(rgt(f), sx * .98f), mul(fwd(f), sz * .74f))); rest.y = 0; rest = mad(rest, f->v, .20f); rest.y = 0;
            if (f->ft[k] < 1) {
                f->ft[k] += dt * 5.2f;
                float a = clampf(f->ft[k], 0, 1); f->foot[k] = lerp3(f->ff[k], rest, a * a * (3 - 2 * a)); f->foot[k].y = sinf(a * 3.1416f) * .30f;
                if (a >= 1) { f->foot[k].y = 0; if (dist < 13) fx_at("tread", f->foot[k], .30f, gr(-2, 2)); }
            } else if (len(sub(rest, f->foot[k])) > .40f && f->ft[(k + 1) & 3] >= 1 && f->ft[k ^ 2] >= 1) { f->ff[k] = f->foot[k]; f->ft[k] = 0; }
        }
    }
    (void)hum;
}

// ---------------------------------------------------------------- drawing

static void searchlight(const Foe *f, v3 from) {
    float yw = f->yaw + f->gyaw; v3 l = V(sinf(yw) * cosf(f->gpitch), -sinf(f->gpitch), cosf(yw) * cosf(f->gpitch)), n;
    float t = ray(from, l, 14, &n); v3 e = mad(from, l, t);
    static const float c[3] = {.92f, .96f, 1};
    for (int k = 0; k < 5; k++) { float a = .10f + .22f * k; if (a > 1) a = 1; v3 q = mad(from, l, t * a); sprite_line(from, q, .10f + .34f * t * a * .30f * 2, S_TRAIL, c, .55f, .13f, 0); }
    sprite_flat(e, n, .8f + t * .20f, S_GLOW, c, 1.6f, .75f, 0, 0);
    sprite(from, .7f, .7f, S_FLARE, c, 2.4f, .9f, 0, 0);
    scene_light(mad(e, l, -.7f), 2.0f, 2.1f, 2.3f, 5.5f);
}

void foes_draw(void) {
    for (int i = 0; i < NFOE; i++) {
        const Foe *f = &foe[i];
        if (!f->used) continue;
        int out = (G.surge > 2.2f && f->kind != F_BOSS) || f->stun > 0;
        Look l = PLAIN;
        l.heat = maxf(f->flash * (f->kind == F_BOSS ? .16f : .30f), f->dying > 0 ? .7f : 0);
        l.glow = out ? (sinf(G.time * 37 + f->seed) > .2f ? .7f : .1f) : f->windup > 0 ? 1.6f + 1.2f * sinf(G.time * 40) : 1;
        if (f->dying > 0) l.glow = .1f;
        float s = smooth(0, .3f, f->born);
        m4 b = m4mul(m4trans(f->p), m4mul(m4roty(f->yaw), m4mul(m4rotx(f->pitch), m4mul(m4rotz(f->bank), m4scale(s)))));
        v3 d = sub(f->p, g_cam.p); float dist = len(d); int see = dot(d, g_fwd) > -1.5f;
        float ec[3] = {1, .16f, .03f};
        if (!see) continue;
        // a shadow under each
        sprite_flat(V(f->p.x, 0, f->p.z), V(0, 1, 0), f->kind == F_WASP ? 1.5f : f->kind == F_BOSS ? 4.6f : 2.1f, S_SHADOW, C_WHITE, 0, clampf(.75f - (f->p.y - 1) * .13f, .15f, .7f), 1, 0);
        if (f->kind == F_WASP) {
            draw_mesh(m_wasp, &b, f->p, &l);
            v3 e = m4p(&b, V(0, -.012f, .38f));
            if (!out && dot(sub(g_cam.p, e), m4d(&b, V(0, 0, 1))) > 0) sprite(e, .55f + f->windup * 1.6f, .40f + f->windup * 1.1f, S_FLARE, ec, 1.7f * l.glow, .8f, 0, 0);
            if (!out) for (int k = -1; k <= 1; k += 2) sprite(m4p(&b, V(k * .47f, -.10f, -.03f)), .42f, .26f, S_GLOW, C_BLUE, .8f, .5f, 0, 0);
            if (!f->aware && G.dark > .5f && !out && f->dying <= 0) searchlight(f, e);
        } else if (f->kind == F_STRIDER) {
            draw_mesh(m_body, &b, f->p, &l);
            for (int k = 0; k < 2; k++) if (f->plates & (k ? 2 : 1)) {
                float q = f->rip > 0 ? gr(-.02f, .02f) : 0;
                m4 p = m4mul(b, m4mul(m4trans(V((k ? -.44f : .44f) + q, .07f + q, -.06f)), k ? m4roty(3.14159f) : m4id()));
                Look pl = l; pl.heat = maxf(l.heat, f->rip * .6f); draw_mesh(m_plate, &p, f->p, &pl);
            }
            for (int k = 0; k < 4; k++) {
                float sx = k & 1 ? 1 : -1, sz = k & 2 ? 1 : -1;
                v3 hip = m4p(&b, V(sx * .47f, -.16f, sz * .30f)), ft = f->dying > 0 ? add(f->foot[k], V(0, f->dying * .5f, 0)) : f->foot[k]; ft.y += .06f;
                v3 q = sub(ft, hip); float A = .62f * s + .001f, B = .78f * s + .001f, L = clampf(len(q), .20f, (A + B) * .995f);
                q = norm(q); float x = (A * A - B * B + L * L) / (2 * L), h = sqrtf(maxf(A * A - x * x, 0));
                v3 up = V(sx * rgt(f).x * .35f, 1, sx * rgt(f).z * .35f), pole = norm(mad(up, q, -dot(up, q)));
                v3 knee = add(mad(hip, q, x), mul(pole, h));
                m4 u = m4look(hip, sub(knee, hip), pole), w = m4look(knee, sub(mad(hip, q, L), knee), pole);
                if (s < 1) { u = m4mul(u, m4scale(maxf(s, .01f))); w = m4mul(w, m4scale(maxf(s, .01f))); }
                draw_mesh(m_up, &u, f->p, &l); draw_mesh(m_low, &w, f->p, &l);
            }
            v3 e = m4p(&b, V(0, .035f, .70f));
            if (!out && dot(sub(g_cam.p, e), m4d(&b, V(0, 0, 1))) > 0) sprite(e, .9f + f->windup * 1.5f, .5f + f->windup, S_FLARE, ec, 1.7f * l.glow, .8f, 0, 0);
            if (!f->aware && G.dark > .5f && !out && f->dying <= 0) searchlight(f, e);
        } else if (f->kind == F_WARDEN) {
            draw_mesh(m_warden, &b, f->p, &l);
            if (f->shield) { float q = f->rip > 0 ? gr(-.025f, .025f) * (1 + f->rip) : 0; m4 p = m4mul(b, m4trans(V(q, .36f + q, .78f + f->rip * .12f))); Look pl = l; pl.heat = maxf(l.heat * .5f, f->rip * .7f); draw_mesh(m_shield, &p, f->p, &pl); }
            sprite(m4p(&b, V(0, -.98f, 0)), .8f, .55f, S_GLOW, C_BLUE, 1.5f, .8f, 0, 0);
            sprite_flat(V(f->p.x, 0, f->p.z), V(0, 1, 0), 1.7f, S_GLOW, C_BLUE, .7f, .5f, 0, 0);
            v3 e = m4p(&b, V(0, .90f, .26f));
            if (!out && dot(sub(g_cam.p, e), m4d(&b, V(0, 0, 1))) > 0) sprite(e, .8f, .4f, S_FLARE, ec, 1.6f * l.glow, .8f, 0, 0);
            if (!f->aware && G.dark > .5f && !out && f->dying <= 0) searchlight(f, e);
        } else {
            draw_mesh(m_boss, &b, f->p, &l);
            Look el = l; el.glow = (f->windup > 0 || f->beam > 0 ? 1.8f : 1) * (.85f + .15f * sinf(G.time * 9));
            m4 e = m4mul(b, m4trans(V(0, -.05f, 1.16f))); draw_mesh(m_eye, &e, f->p, &el);
            for (int k = 0; k < 6; k++) if (f->plate[k] > 0) {
                float q = f->rip > 0 ? f->rip * .10f + gr(-.02f, .02f) : 0;
                m4 p = m4mul(m4trans(f->p), m4mul(m4roty(f->yaw + f->spin + k * 1.0472f), m4trans(V(0, sinf(G.time * 1.4f + k) * .04f, q))));
                Look pl = l; pl.heat = maxf(l.heat * .4f, maxf(f->rip * .5f, (1 - f->plate[k]) * .55f)); draw_mesh(m_bplate, &p, f->p, &pl);
            }
            v3 t = V(G.p.x, G.p.y + 1, G.p.z);
            for (int k = -1; k <= 1; k += 2) { v3 g = mad(f->p, rgt(f), k * 1.72f); m4 p = m4look(g, f->dying > 0 ? V(k, -1, .3f) : sub(t, g), V(0, 1, 0)); draw_mesh(m_bgun, &p, f->p, &l); }
            v3 ep = m4p(&b, V(0, -.05f, 1.34f));
            if (dot(sub(g_cam.p, ep), m4d(&b, V(0, 0, 1))) > 0) { sprite(ep, 3.4f, 2.0f, S_FLARE, ec, 2.2f, .9f, 0, 0); sprite(ep, 2.2f, 2.2f, S_GLOW, ec, 1.4f, .6f, 0, 0); }
            sprite(m4p(&b, V(0, -1.8f, 0)), 2.4f, 1.6f, S_GLOW, C_BLUE, 1.8f, .8f, 0, 0);
            scene_light(add(ep, mul(m4d(&b, V(0, 0, 1)), .4f)), 2.6f, .5f, .12f, 6);
            if (f->beam > 0) { sprite_line(ep, f->last, .75f, S_TRAIL, C_RED, 2.2f, .7f, 0); sprite_line(ep, f->last, .20f, S_TRAIL, C_WARM, 5, 1, 0); sprite(f->last, 2.2f, 2.2f, S_FLARE, C_FIRE, 3, 1, 0, G.time * 3); }
        }
        (void)dist;
    }
}
