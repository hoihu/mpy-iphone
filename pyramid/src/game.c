#include "game.h"

Game G;
static Rng R;
static const v3 UP = {0, 1, 0};

#define RAD 0.30f
#define RUN 4.4f
#define JUMPV 5.1f
#define GRAV 11.0f
#define H_STAND 1.66f
#define H_DUCK 0.95f

// The loudness of something at p: near is loud, and what is behind walls is dull.
static float near_(v3 p, float range) {
    float d = len(sub(p, add(G.p, V(0, 1, 0))));
    float k = 1 - d / range;
    if (k <= 0) return 0;
    if (!sees(G.l, G.p.x, G.p.z, p.x, p.z)) k *= .35f;
    return k * k;
}
static void fxat(const char *n, v3 p, float range, float loud, float pitch) {
    float k = near_(p, range) * loud;
    if (k > .02f) plat_fx(n, k, pitch);
}

static void puff(v3 p, v3 v, float size, float life, int kind, float r, float g, float b) {
    for (int i = 0; i < 260; i++) if (G.part[i].life <= 0) {
        G.part[i].p = p; G.part[i].v = v; G.part[i].size = size; G.part[i].life = G.part[i].max = life; G.part[i].kind = kind;
        G.part[i].rgb[0] = r; G.part[i].rgb[1] = g; G.part[i].rgb[2] = b;
        return;
    }
}
static void burst(v3 p, int n, float sp, float size, float life, int kind, float r, float g, float b) {
    for (int i = 0; i < n; i++) {
        v3 d = norm(V(rndr(&R, -1, 1), rndr(&R, -.3f, 1), rndr(&R, -1, 1)));
        puff(p, mul(d, sp * rndr(&R, .4f, 1)), size * rndr(&R, .6f, 1.3f), life * rndr(&R, .6f, 1.2f), kind, r, g, b);
    }
}

void game_say(const char *s, int kind, float secs) {
    snprintf(G.msg, sizeof G.msg, "%s", s);
    G.msgk = kind; G.msgt = secs;
}

static void hint(int kind, const char *s, int arrow) {
    if (G.hints[kind]++ < 3) game_say(s, arrow, .8f);
}

static float floor_at(float x, float z) {
    const Level *l = G.l;
    int cx = cellof(x), cz = cellof(z);
    if (!open_(l, cx, cz)) return 0;
    const Cell *c = &l->c[at(l, cx, cz)];
    float u = x - cx * S, w = z - cz * S;
    if (c->dark == 1) {
        float a = open_(l, cx, cz + 1) ? w : u;
        if (a > PIT0 + .02f && a < S - PIT0 - .02f) return -PITD;
    }
    if (c->dark == 3) return -CHD;
    if (c->dark == 4) {
        const Room *r = &l->room[c->room - 1];
        return fabsf((r->w >= r->d ? w : u) - S / 2) > BRIDGE + .05f ? -CHD : 0;
    }
    if (c->dark == 2) {
        float e = minf(minf(u, S - u), minf(w, S - w));
        if (e > .24f) return -.34f;
        return .13f;
    }
    if (c->room && l->room[c->room - 1].type == R_KING) {
        const Room *r = &l->room[c->room - 1];
        if (fabsf(x - (r->x + r->w * .5f) * S) < 1.47f && fabsf(z - (r->z + r->d * .5f) * S) < 1.47f) return .24f;
    }
    return 0;
}

// Push a circle out of the walls and the things that stand about.
static void collide(v3 *p, float r, float feet, int props) {
    const Level *l = G.l;
    for (int pass = 0; pass < 2; pass++) {
        int cx = cellof(p->x), cz = cellof(p->z);
        for (int b = -1; b <= 1; b++) for (int a = -1; a <= 1; a++) {
            if (open_(l, cx + a, cz + b)) continue;
            float x0 = (cx + a) * S, z0 = (cz + b) * S, qx = clampf(p->x, x0, x0 + S), qz = clampf(p->z, z0, z0 + S);
            float dx = p->x - qx, dz = p->z - qz, d2 = dx * dx + dz * dz;
            if (d2 >= r * r) continue;
            if (d2 > 1e-8f) { float d = sqrtf(d2), k = (r - d) / d; p->x += dx * k; p->z += dz * k; }
            else if (a) p->x = a > 0 ? x0 - r : x0 + S + r;
            else p->z = b > 0 ? z0 - r : z0 + S + r;
        }
        if (feet < -.25f) for (int b = -1; b <= 1; b++) for (int a = -1; a <= 1; a++) {                      // inside the abyss: the ground about it
            if (!open_(l, cx + a, cz + b) || l->c[at(l, cx + a, cz + b)].dark >= 3 || l->c[at(l, cx, cz)].dark < 3) continue;
            float bx = (cx + a) * S, bz = (cz + b) * S, qx = clampf(p->x, bx, bx + S), qz = clampf(p->z, bz, bz + S), dx = p->x - qx, dz = p->z - qz, d2 = dx * dx + dz * dz;
            if (d2 < r * r && d2 > 1e-8f) { float d = sqrtf(d2), k = (r - d) / d; p->x += dx * k; p->z += dz * k; }
        }
        if (cellof(p->x) >= 0 && l->c[at(l, cellof(p->x), cellof(p->z))].dark == 1 && feet < -.25f) {      // inside a pit
            cx = cellof(p->x); cz = cellof(p->z);
            float *q = open_(l, cx, cz + 1) ? &p->z : &p->x, o = open_(l, cx, cz + 1) ? cz * S : cx * S;
            *q = clampf(*q, o + PIT0 + r, o + S - PIT0 - r);
        }
        if (props) for (int i = 0; i < l->nprop; i++) {
            const Prop *o = &l->prop[i];
            if (o->r <= 0 || feet > o->p.y + o->h) continue;
            float dx = p->x - o->p.x, dz = p->z - o->p.z, q = r + o->r, d2 = dx * dx + dz * dz;
            if (o->kind == PK_SARCO) {                       // long: a box, turned by quarters
                int al = fabsf(sinf(o->yaw)) > .7f;
                float hx = al ? 1.34f : .68f, hz = al ? .68f : 1.34f, ex = hx + r - fabsf(dx), ez = hz + r - fabsf(dz);
                if (ex > 0 && ez > 0) { if (ex < ez) p->x += dx > 0 ? ex : -ex; else p->z += dz > 0 ? ez : -ez; }
                continue;
            }
            if (d2 < q * q && d2 > 1e-6f) { float d = sqrtf(d2); p->x += dx * (q - d) / d; p->z += dz * (q - d) / d; }
        }
    }
}

void hurt(int n, v3 from) {
    if (G.hurtt > 0 || G.state != ST_PLAY) return;
    G.hearts -= n;
    G.hurtt = 1.5f; G.hurt = 1; G.shake = maxf(G.shake, .7f);
    v3 d = sub(G.p, from); d.y = 0;
    G.v = add(G.v, mul(norm(d), 2.4f));
    plat_fx("ouch", .9f, 0);
    plat_buzz(160, 1);
    if (G.hearts <= 0) { G.hearts = 0; G.state = ST_DEAD; G.st = 0; G.map = 0; plat_fx("dead", .9f, 0); }
}

static float tall(void) { return lerpf(H_STAND, H_DUCK, G.ducked); }

// ---------------------------------------------------------------- your hands

enum { RO_NONE, RO_STICK, RO_LOOK, RO_NEW, RO_GEST, RO_UI, RO_MAP };

static void jump(void) { G.jumpq = .16f; }
static void duck_on(float t) {
    if (!G.duck) {
        float sp = hypotf(G.v.x, G.v.z);
        if (sp > 3.2f && G.ground) { G.slide = .55f; plat_fx("slide", .5f, 0); }
        else plat_fx("cloth", .25f, 0);
    }
    G.duck = 1; G.duckt = t;
}

static void look(float dx, float dy, float dt) {
    float sp = hypotf(dx, dy) / maxf(dt, .001f), k = 1 + clampf(sp / 2600, 0, 1) * .75f;
    G.yaw = wrapa(G.yaw + dx * .0040f * k);
    G.pitch = clampf(G.pitch - dy * .0024f, -.75f, .75f);
    G.lookidle = 0;
}

static void hands(float dt, const Input *in) {
    int live[8] = {0};
    for (int i = 0; i < in->n; i++) {
        const Finger *f = &in->f[i];
        int k = -1;
        for (int j = 0; j < 8; j++) if (G.touch[j].role && G.touch[j].id == f->id) k = j;
        if (k < 0) {                                         // a new finger
            for (k = 0; k < 8 && G.touch[k].role; k++) {}
            if (k == 8) continue;
            memset(&G.touch[k], 0, sizeof G.touch[k]);
            G.touch[k].id = f->id; G.touch[k].x0 = G.touch[k].x = f->x; G.touch[k].y0 = G.touch[k].y = f->y;
            float mu, mv;
            int role = RO_NEW;
            if (f->x < 150 && f->y < 130) { role = RO_UI; G.map = !G.map; plat_fx("paper", .5f, G.map ? 0 : -3); }
            else if (f->x > SW - 120 && f->y < 120) { role = RO_UI; G.state = ST_PAUSE; G.st = 0; return; }
            else if (G.map && ui_map_hit(f->x, f->y, &mu, &mv)) role = G.stick ? RO_MAP : RO_STICK;
            else if (f->x < SW * .44f && !G.stick) role = RO_STICK;
            if (role == RO_STICK) { G.stick = 1; G.walkt = 0; G.sx0 = f->x; G.sy0 = f->y; }
            G.touch[k].role = role;
        }
        live[k] = 1;
        float dx = f->x - G.touch[k].x, dy = f->y - G.touch[k].y;
        G.touch[k].x = f->x; G.touch[k].y = f->y; G.touch[k].t += dt;
        int *nh = &G.touch[k].nh;                            // its way in the last tenth of a second
        if (!*nh || G.time - G.touch[k].h[*nh - 1].t > .012f) {
            if (*nh == 12) { memmove(G.touch[k].h, G.touch[k].h + 1, sizeof G.touch[k].h - sizeof G.touch[k].h[0]); --*nh; }
            G.touch[k].h[*nh].x = f->x; G.touch[k].h[*nh].y = f->y; G.touch[k].h[(*nh)++].t = G.time;
        }
        G.touch[k].mvx = maxf(G.touch[k].mvx, fabsf(f->x - G.touch[k].x0)); G.touch[k].mvy = maxf(G.touch[k].mvy, fabsf(f->y - G.touch[k].y0));
        if (G.touch[k].role == RO_STICK) {
            // a thumb on the left, that is all: you walk on, and after a moment run
            G.sx0 = f->x; G.sy0 = f->y;
            G.walkt += dt;
            G.stickx = 0; G.sticky = -lerpf(.58f, 1, smooth(.25f, .9f, G.walkt));
        } else if (G.touch[k].role == RO_NEW || G.touch[k].role == RO_LOOK) {
            // a flick up or down, seen while it happens
            int first = 0;
            while (first < *nh - 1 && G.time - G.touch[k].h[first].t > .12f) first++;
            float gx = f->x - G.touch[k].h[first].x, gy = f->y - G.touch[k].h[first].y;
            if (G.gestt <= 0 && fabsf(gy) > 44 && fabsf(gy) > 1.6f * fabsf(gx)) {
                G.touch[k].role = RO_GEST;
                G.gestt = .22f;
                if (gy < 0) { jump(); G.touch[k].mvx = -1; } else { duck_on(9); G.touch[k].mvx = -2; }
            } else if (G.touch[k].role == RO_NEW) {
                if (fabsf(f->x - G.touch[k].x0) > 9 || G.touch[k].t > .14f) {
                    G.touch[k].role = RO_LOOK;
                    look(f->x - G.touch[k].x0, G.touch[k].t > .14f ? f->y - G.touch[k].y0 : 0, dt);
                }
            } else if (dx || dy) look(dx, dy, dt);
        } else if (G.touch[k].role == RO_GEST) {
            // the finger that ducked or jumped may go on: up again to stand, sideways to look
            if (G.touch[k].mvx == -2 && f->y < G.touch[k].h[0].y - 60) { G.duckt = 0; G.touch[k].role = RO_LOOK; }
            if (dx) look(dx, 0, dt);
        }
    }
    for (int k = 0; k < 8; k++) if (G.touch[k].role && !live[k]) {       // lifted
        int role = G.touch[k].role;
        float mv = hypotf(G.touch[k].x - G.touch[k].x0, G.touch[k].y - G.touch[k].y0), mu, mz;
        if (role == RO_STICK || role == RO_MAP) {
            if (G.map && G.touch[k].t < .28f && mv < 16 && ui_map_hit(G.touch[k].x, G.touch[k].y, &mu, &mz)) {
                int hit = -1;                                // a pin: put one, or take the one there away
                for (int i = 0; i < G.npin; i++) if (hypotf(G.pin[i].x - mu, G.pin[i].y - mz) < 1.1f) hit = i;
                if (hit >= 0) G.pin[hit] = G.pin[--G.npin];
                else if (G.npin < 24) { G.pin[G.npin].x = mu; G.pin[G.npin++].y = mz; }
                plat_fx("tick", .5f, hit >= 0 ? -4 : 2);
            }
            if (role == RO_STICK) { G.stick = 0; G.stickx = G.sticky = 0; }
        }
        if (role == RO_NEW && G.touch[k].t < .2f && mv < 16) jump();     // a tap
        if (role == RO_GEST && G.duck && G.duckt > 5) G.duckt = maxf(.62f - G.touch[k].t, .18f);
        G.touch[k].role = RO_NONE;
    }
    if (in->kx || in->ky) { G.stickx = in->kx; G.sticky = in->ky; } else if (!G.stick) G.stickx = G.sticky = 0;
    if (in->mx || in->my) look(in->mx, in->my, dt);
    if (in->jump) jump();
    if (in->duck) duck_on(.12f);
    if (in->map) { G.map = !G.map; plat_fx("paper", .5f, 0); }
    if (in->esc) { G.state = ST_PAUSE; G.st = 0; }
}

// ---------------------------------------------------------------- you

static void you(float dt) {
    float fx = sinf(G.yaw), fz = -cosf(G.yaw), rx = cosf(G.yaw), rz = sinf(G.yaw);
    float amt = clampf(hypotf(G.stickx, G.sticky), 0, 1);
    float sp = RUN * (G.ducked > .5f ? .42f : 1);
    if (G.sticky > .2f) sp *= .7f;                           // backwards slower
    v3 want = V((fx * -G.sticky + rx * G.stickx * .8f) * sp, 0, (fz * -G.sticky + rz * G.stickx * .8f) * sp);
    int cell = at(G.l, cellof(G.p.x), cellof(G.p.z));
    float fl = floor_at(G.p.x, G.p.z);
    if (fl < -.2f && fl > -1) want = mul(want, .6f);         // wading
    if (G.slide > 0) { G.slide -= dt; want = mul(norm(G.v), 3.9f * G.slide / .55f + 1.2f); }
    float k = 1 - expf(-dt * (G.ground ? 13 : 3.2f));
    G.v.x += (want.x - G.v.x) * k; G.v.z += (want.z - G.v.z) * k;
    // a hand on the shoulder: walking down a passage, the view settles along it
    G.lookidle += dt;
    if (-G.sticky > .35f && G.lookidle > .18f) {
        float ax = roundf(G.yaw / 1.5707963f) * 1.5707963f, d = wrapa(ax - G.yaw);
        int cx = cellof(G.p.x), cz = cellof(G.p.z), ways = 0;
        for (int i = 0; i < 4; i++) ways += open_(G.l, cx + DX[i], cz + DZ[i]);
        if (fabsf(d) < .55f && G.l->c[cell].kind == HALL) G.yaw = wrapa(G.yaw + d * minf(1, dt * 3.0f * amt));
        // where the passage only bends, the feet know the way
        int dir = ((int)roundf(G.yaw / 1.5707963f) + 8) & 3;                  // DN DE DS DW as yaw grows
        if (G.l->c[cell].kind == HALL && ways == 2 && !open_(G.l, cx + DX[dir], cz + DZ[dir]) && G.lookidle > .3f) {
            float in = (G.p.x - (cx + .5f) * S) * DX[dir] + (G.p.z - (cz + .5f) * S) * DZ[dir];
            for (int i = 1; i < 4; i += 2) {
                int o = (dir + i) & 3;
                if (in > -.75f && open_(G.l, cx + DX[o], cz + DZ[o])) G.yaw = wrapa(G.yaw + (i == 1 ? 1 : -1) * 2.9f * amt * dt);
            }
        }
        G.pitch *= expf(-dt * 1.6f * amt);
    }
    v3 o = G.p;
    int steps = 1 + (int)(hypotf(G.v.x, G.v.z) * dt / .12f);
    for (int i = 0; i < steps; i++) {
        G.p.x += G.v.x * dt / steps; G.p.z += G.v.z * dt / steps;
        collide(&G.p, RAD, G.p.y, 1);
    }
    (void)o; (void)cell;
    // up and down
    fl = floor_at(G.p.x, G.p.z);
    G.jumpq -= dt; G.coyote -= dt;
    if (G.ground) G.coyote = .12f;
    if (G.jumpq > 0 && G.coyote > 0) {
        G.vy = JUMPV; G.ground = 0; G.coyote = 0; G.jumpq = 0; G.slide = 0; G.duckt = 0;
        plat_fx("hop", .45f, 0);
    }
    if (!G.ground || fl < G.p.y - .28f) {
        G.ground = 0;
        G.vy -= GRAV * dt;
        G.p.y += G.vy * dt;
        if (G.p.y <= fl) {
            float hit = -G.vy;
            G.p.y = fl; G.vy = 0; G.ground = 1;
            G.dip = maxf(G.dip, clampf(hit * .035f, 0, .2f));
            plat_fx("land", clampf(hit * .09f, .1f, .8f), 0);
            for (int i = 0; i < 7; i++) puff(add(G.p, V(rndr(&R, -.3f, .3f), .05f, rndr(&R, -.3f, .3f))), V(rndr(&R, -.7f, .7f), .25f, rndr(&R, -.7f, .7f)), .32f, .7f, 0, .62f, .47f, .30f);
            if (fl < -1 && fl > -PITD - .1f) {               // into the pit
                hurt(1, G.p);
                if (G.state == ST_PLAY) { G.state = ST_FALL; G.st = 0; }
            }
        }
        if (fl < -PITD - .1f && G.p.y < -3.0f && G.state == ST_PLAY) {               // over the edge of the abyss
            plat_fx("splash", .8f, -7);
            hurt(1, G.p);
            if (G.state == ST_PLAY) { G.state = ST_FALL; G.st = 0; }
        }
    } else G.p.y += (fl - G.p.y) * minf(1, dt * 14);
    if (G.ground && fl > -.2f && G.l->c[at(G.l, cellof(G.p.x), cellof(G.p.z))].dark == 0 && G.ground) G.safe = G.p;
    // ducking
    G.duckt -= dt;
    if (G.duckt <= 0) G.duck = 0;
    G.ducked += ((G.duck ? 1.f : 0.f) - G.ducked) * (1 - expf(-dt * 15));
    // steps
    float v = hypotf(G.v.x, G.v.z);
    if (G.ground && v > .5f && G.slide <= 0) {
        G.bobph += dt * v * (v > 3 ? 1.75f : 2.1f);
        G.step += v * dt;
        float stride = v > 3 ? .95f : .68f;
        if (G.step > stride) {
            G.step = 0;
            int foot = G.printn & 1;
            float w = clampf(v / RUN, .3f, 1);
            if (fl < -.2f) { plat_fx("splash", .35f * w, rndr(&R, -2, 2)); }
            else {
                plat_fx("step", (.22f + .30f * w) * (G.ducked > .5f ? .4f : 1), rndr(&R, -1.5f, 1.5f));
                int i = G.nprint < 700 ? G.nprint++ : G.printn % 700;
                G.print[i].p = add(G.p, V(rx * (foot ? .10f : -.10f), 0, rz * (foot ? .10f : -.10f)));
                G.print[i].yaw = atan2f(G.v.x, -G.v.z); G.print[i].foot = foot;
            }
            G.printn++;
        }
    }
    float eye = lerpf(1.62f, .82f, G.ducked);
    G.dip *= expf(-dt * 9);
    G.eye = eye - G.dip;
}

// ---------------------------------------------------------------- traps

static void shoot(v3 p, v3 d, float speed, int trap) {
    if (G.nar == 24) memmove(G.ar, G.ar + 1, sizeof G.ar - sizeof G.ar[0]), G.nar--;
    G.ar[G.nar++] = (Arrow){p, mul(d, speed), 6, trap, 0};
    fxat("bow", p, 14, .8f, rndr(&R, -1, 1));
}

v3 boulder_pos(const Trap *t) {
    v3 q = mad(mad(t->a, t->b, 1.15f), t->b, t->shots ? t->phase : 0);
    q.y = (t->t < .7f && t->state == 1 ? maxf(3.0f - 7.4f * t->t * t->t, 0) : 0) + 1.0f;
    return q;
}

float drop_y(float t) {
    const float up = HC - .25f;
    return t < 0 ? HC - .02f : t < .5f ? up - (up - 1.38f) * smooth(0, .5f, t) : t < 3.4f ? 1.38f + .05f * sinf(t * 5) : 1.38f + (up - 1.38f) * smooth(3.4f, 5.6f, t);
}

static void trap_step(int i, float dt) {
    Trap *t = &G.l->trap[i];
    v3 c = centre(t->x, t->z), run = t->axis ? V(0, 0, 1) : V(1, 0, 0), side = t->axis ? V(1, 0, 0) : V(0, 0, 1);
    float a = dot(sub(G.p, c), run), b = dot(sub(G.p, c), side), dist = hypotf(a, b);
    float hard = clampf((G.l->number - 1) / 6.f, 0, 1);
    int on = fabsf(a) < .60f && fabsf(b) < .75f && G.p.y < .12f && G.state == ST_PLAY;
    switch (t->kind) {
    case T_ARROW_HI: case T_ARROW_LO:
        if (t->t < 0) {
            if (on) {
                t->t = 0; t->shots = 0;
                fxat("click", c, 9, 1, 0); plat_buzz(25, .6f);
                if (t->kind == T_ARROW_HI) hint(T_ARROW_HI, "DUCK!", 1); else hint(T_ARROW_LO, "JUMP!", 2);
            }
            break;
        }
        t->t += dt;
        if (t->shots < 3 && t->t > lerpf(.56f, .33f, hard) + t->shots * .24f) {
            // from the mouth nearest to where you are going to be
            float va = dot(G.v, run), q = roundf(clampf((a + va * .12f) / .72f, -1, 1));
            shoot(mad(mad(t->a, run, q * .72f), t->b, .12f), t->b, 15, i);
            t->shots++;
        }
        if (t->t > 3 && !on) { t->t = -1; fxat("click", c, 9, .5f, -3); }
        break;
    case T_ARROW_FAR:
        if (t->t < 0) {
            if (on) { t->t = 0; t->shots = 0; fxat("click", c, 9, 1, 0); plat_buzz(25, .6f); hint(T_ARROW_FAR, "LOOK OUT!", 0); }
            break;
        }
        t->t += dt;
        if (t->shots < 3 && t->t > .35f + t->shots * .75f) {
            v3 q = mad(t->a, side, clampf(b, -.8f, .8f) - 0);
            q.y = t->shots == 1 ? .40f : 1.38f;
            shoot(q, t->b, lerpf(9.5f, 12.5f, hard), i);
            t->shots++;
        }
        if (t->t > 5 && !on) t->t = -1;
        break;
    case T_SPIKES: {
        float ph = fmodf(G.time + t->phase, t->period) / t->period, o = t->state / 1000.f;
        // down, a tremble, then up
        float w = ph < .50f ? 0 : ph < .60f ? .06f + .02f * sinf(G.time * 70) : ph < .635f ? (ph - .60f) / .035f : ph < .92f ? 1 : (1 - ph) / .08f;
        if (w > .5f && o <= .5f) fxat("spikes", c, 11, .8f, 0);
        if (w > .02f && o <= .02f) fxat("click", c, 8, .5f, 3);
        t->state = (int)(w * 1000);
        if (w > .5f && fabsf(a) < .98f && fabsf(b) < 1.1f && G.p.y < .84f * w - .1f) hurt(1, c);
        break;
    }
    case T_BLADE: {
        float ph = G.time * 6.2831853f / t->period + t->phase, an = BL_AMP * sinf(ph), x = sinf(an) * (BL_LEN - .3f);
        if (fabsf(an) < .16f && (t->state != (cosf(ph) > 0))) { t->state = cosf(ph) > 0; fxat("swing", c, 11, .7f, rndr(&R, -1, 1)); }
        float y = BL_TOP - cosf(an) * BL_LEN;                 // its lowest edge
        if (fabsf(a) < .26f && fabsf(b - x) < .62f && G.p.y + tall() > y && G.p.y < y + .9f) { if (G.hurtt <= 0) fxat("chop", c, 9, .9f, 0); hurt(1, mad(c, side, x)); }
        break;
    }
    case T_FLAME: {
        float ph = fmodf(G.time + t->phase, t->period), on_ = ph < 1.35f;
        if (on_ && !t->state) fxat("flame", c, 11, .8f, 0);
        t->state = on_ ? 1 + (int)(ph * 100) : 0;
        if (dist < 3.5f && !t->seen) { t->seen = 1; hint(T_FLAME, "DUCK UNDER!", 1); }
        if (on_ && ph > .12f && fabsf(a) < .34f && G.p.y + tall() > 1.20f && G.p.y < 1.5f) hurt(1, mad(c, run, a > 0 ? -.5f : .5f));
        break;
    }
    case T_PIT:
        if (dist < 3.4f && !t->seen && sees(G.l, G.p.x, G.p.z, c.x, c.z)) { t->seen = 1; hint(T_PIT, "JUMP!", 2); }
        break;
    case T_SWARM: {
        // beetles run across from wall to wall for a while, then the way is free
        float ph = fmodf(G.time + t->phase, t->period) / t->period;
        t->state = ph < .62f;
        t->t = ph;
        if (dist < 4 && !t->seen) { t->seen = 1; hint(T_SWARM, "JUMP OVER!", 2); }
        float front = (ph / .62f) * 1.9f - .2f, back = front - 1.0f, u = (b + 1.2f) / 2.4f;     // which part of the way is full of them
        if (t->state && fabsf(a) < .52f && u < front && u > back && G.p.y < .10f) hurt(1, mad(c, run, a > 0 ? -.5f : .5f));
        break;
    }
    case T_DROP:
        if (t->t < 0) {
            float ahead = dot(V(sinf(G.yaw), 0, -cosf(G.yaw)), norm(sub(c, G.p)));
            if (dist < 3.0f && ahead > .3f && G.p.y < .4f && sees(G.l, G.p.x, G.p.z, c.x, c.z)) { t->t = 0; fxat("hiss", V(c.x, 2, c.z), 9, .9f, 0); hint(T_DROP, "DUCK!", 1); }
            break;
        }
        t->t += dt;
        if (t->t > 9) t->t = -1;
        break;
    case T_BOULDER:
        if (t->t < 0) {
            if (t->state == 0 && on) { t->t = 0; t->state = 1; plat_fx("rumble", 1, 0); plat_buzz(300, .7f); G.shake = .8f; game_say("RUN!", 0, 1.4f); }
            break;
        }
        t->t += dt;
        if (t->state == 1) {                                 // falls out of the wall, then rolls
            float s = t->t < .7f ? 0 : t->t - .7f, v = minf(1.2f + s * 2.3f, 3.75f);
            if (t->shots == 0) { t->phase = 0; t->shots = 1; }
            if (s > 0) t->phase += v * dt;
            v3 q = boulder_pos(t);
            int cx = cellof(q.x + t->b.x * 1.02f), cz = cellof(q.z + t->b.z * 1.02f);
            float d = hypotf(q.x - G.p.x, q.z - G.p.z);
            plat_loop(2, "roll", near_(q, 26) * .9f + .05f, (v - 3) * 2);
            G.shake = maxf(G.shake, .55f * clampf(1 - d / 9, 0, 1));
            if (d < 1.15f && G.hurtt <= 0) { hurt(2, q); G.p = mad(G.p, t->b, -.0f); }
            if (!open_(G.l, cx, cz)) {
                t->state = 2; t->t = 0; t->period = 0;
                fxat("crash", q, 24, 1, -4); G.shake = maxf(G.shake, clampf(1 - d / 12, 0, 1));
                for (int k = 0; k < 40; k++) puff(add(q, V(rndr(&R, -.8f, .8f), rndr(&R, -.9f, .8f), rndr(&R, -.8f, .8f))), V(rndr(&R, -1.5f, 1.5f), rndr(&R, 0, 1.4f), rndr(&R, -1.5f, 1.5f)), 1.1f, 2.2f, 0, .62f, .47f, .30f);
            }
        }
        break;
    }
}

static void arrows(float dt) {
    for (int i = 0; i < G.nar; i++) {
        Arrow *a = &G.ar[i];
        a->life -= dt;
        if (a->life <= 0) { G.ar[i--] = G.ar[--G.nar]; continue; }
        if (a->stuck) continue;
        v3 d = norm(a->d);
        float sp = len(a->d) * dt;
        int n = 1 + (int)(sp / .1f);
        for (int k = 0; k < n && !a->stuck; k++) {
            a->p = mad(a->p, d, sp / n);
            v3 tip = mad(a->p, d, .42f);
            if (!open_(G.l, cellof(tip.x), cellof(tip.z))) {
                a->stuck = 1; a->life = 5;
                fxat("thunk", a->p, 10, .6f, rndr(&R, -2, 2));
                burst(tip, 5, .8f, .10f, .5f, 0, .62f, .47f, .30f);
                break;
            }
            float x = tip.x - G.p.x, z = tip.z - G.p.z;
            if (x * x + z * z < .30f * .30f && tip.y > G.p.y && tip.y < G.p.y + tall()) { hurt(1, sub(G.p, d)); a->life = 0; break; }
        }
    }
}

// ---------------------------------------------------------------- spiders

enum { SP_ROAM, SP_CHASE, SP_REAR, SP_LEAP, SP_REST };

static void squash(Spider *s) {
    s->alive = 0; s->squash = 1; s->t = 0;
    G.score += 50;
    fxat("squish", s->p, 9, .9f, 0);
    plat_buzz(60, .8f);
    burst(add(s->p, V(0, .1f, 0)), 16, 1.6f, .10f, .7f, 2, .35f, .45f, .10f);
    G.vy = 3.0f; G.ground = 0;
    game_say("+50", 0, .7f);
}

static void spiders(float dt) {
    const Level *l = G.l;
    float loud = 0;
    for (int i = 0; i < G.nsp; i++) {
        Spider *s = &G.sp[i];
        if (!s->alive) { s->t += dt; continue; }
        v3 d = sub(G.p, s->p);
        float h = d.y; d.y = 0;
        float dist = len(d);
        if (dist > 16) continue;
        int see = dist < 5.5f && G.p.y > -.5f && sees(l, s->p.x, s->p.z, G.p.x, G.p.z);
        float sp = 0, want = s->yaw;
        s->t += dt;
        switch (s->state) {
        case SP_ROAM: {
            v3 g = sub(s->goal, s->p);
            if (len(g) < .12f || s->t > 5) {                 // on to the next cell, seldom back
                int cx = cellof(s->p.x), cz = cellof(s->p.z), o[4], n = 0;
                for (int q = 0; q < 4; q++) if (open_(l, cx + DX[q], cz + DZ[q]) && l->c[at(l, cx + DX[q], cz + DZ[q])].dark == 0 && l->c[at(l, cx + DX[q], cz + DZ[q])].kind == HALL && q != ((s->dir + 2) & 3)) o[n++] = q;
                if (n) s->dir = o[rndi(&R, n)]; else s->dir = (s->dir + 2) & 3;
                int nx = cx + DX[s->dir], nz = cz + DZ[s->dir];
                if (open_(l, nx, nz) && l->c[at(l, nx, nz)].dark == 0) s->goal = add(centre(nx, nz), V(rndr(&R, -.6f, .6f), 0, rndr(&R, -.6f, .6f)));
                s->t = 0;
            }
            want = atan2f(g.x, g.z); sp = .75f;
            if (see) { s->state = SP_CHASE; s->t = 0; if (s->seen <= 0) fxat("hiss", s->p, 9, .8f, 2); s->seen = 4; hint(T_BOULDER, "JUMP OVER IT!", 2); }
            break;
        }
        case SP_CHASE:
            want = atan2f(d.x, d.z);
            sp = minf(1.7f + .14f * l->number, 2.7f);
            if (!see && s->t > 2.5f) { s->state = SP_ROAM; s->t = 9; s->goal = s->p; }
            if (see) s->t = 0;
            if (dist < 1.25f && see) { s->state = SP_REAR; s->t = 0; fxat("hiss", s->p, 7, .6f, 5); }
            break;
        case SP_REAR:                                        // the warning: it lifts its front legs
            want = atan2f(d.x, d.z);
            if (s->t > lerpf(.55f, .34f, clampf(l->number / 8.f, 0, 1))) { s->state = SP_LEAP; s->t = 0; s->v = mul(norm(d), 4.3f); }
            break;
        case SP_LEAP:
            s->p = add(s->p, mul(s->v, dt));
            s->p.y = maxf(0, .55f * sinf(clampf(s->t / .42f, 0, 1) * 3.14f));
            if (s->t > .42f) { s->state = SP_REST; s->t = 0; s->p.y = 0; }
            break;
        case SP_REST:
            if (s->t > 1.15f) { s->state = SP_CHASE; s->t = 0; }
            break;
        }
        s->seen -= dt;
        s->yaw = wrapa(s->yaw + clampf(wrapa(want - s->yaw), -dt * 6, dt * 6));
        if (sp > 0) {
            float al = cosf(wrapa(want - s->yaw));
            sp *= clampf(al, 0, 1);
            v3 q = add(s->p, mul(V(sinf(s->yaw), 0, cosf(s->yaw)), sp * dt));
            int cx = cellof(q.x), cz = cellof(q.z);
            if (!(open_(l, cx, cz) && l->c[at(l, cx, cz)].dark)) s->p = q; else if (s->state == SP_ROAM) { s->t = 9; }
            loud = maxf(loud, near_(s->p, 7) * minf(sp / 2, 1));
        }
        for (int j = 0; j < i; j++) if (G.sp[j].alive) {     // not into each other
            v3 e = sub(s->p, G.sp[j].p); e.y = 0;
            float q = len(e);
            if (q < .6f && q > .01f) s->p = mad(s->p, e, (.6f - q) / q * .5f);
        }
        collide(&s->p, .30f, s->p.y, 1);
        s->moving += (clampf(sp * 1.4f, 0, 1) - s->moving) * (1 - expf(-dt * 10));
        s->gait += dt * (sp * 3.4f + (s->state == SP_REAR ? 1.5f : 0));
        s->pitch += ((s->state == SP_REAR ? 1.f : 0.f) - s->pitch) * (1 - expf(-dt * 14));
        if (dist < .50f && G.state == ST_PLAY) {
            if (G.vy < -.5f && h > .10f + s->p.y) squash(s);
            else if (h < .38f + s->p.y && s->state != SP_REST) { fxat("bite", s->p, 9, .8f, 0); hurt(1, s->p); s->state = SP_REST; s->t = 0; s->p.y = 0; }
        }
    }
    // the ones that hang
    for (int i = 0; i < l->ntrap; i++) if (l->trap[i].kind == T_DROP && l->trap[i].t >= 0) {
        float y = drop_y(l->trap[i].t);
        v3 c = centre(l->trap[i].x, l->trap[i].z);
        if (hypotf(G.p.x - c.x, G.p.z - c.z) < .46f && G.p.y + tall() > y - .12f && G.p.y < y) { fxat("bite", c, 9, .8f, 0); hurt(1, c); }
    }
    plat_loop(1, "skitter", loud * .8f, 0);
}

// ---------------------------------------------------------------- the pyramid's own time

void game_new(int number, uint32_t seed, int hearts, int score) {
    Level *l = G.l; World *w = G.w;
    int keep[T_KINDS];
    memcpy(keep, G.hints, sizeof keep);
    memset(&G, 0, sizeof G);
    memcpy(G.hints, keep, sizeof keep);
    G.l = l; G.w = w;
    R.s = hash32(seed + number) | 1;
    G.hearts = hearts; G.score = G.base_score = score;
    G.p = G.safe = centre(l->sx, l->sz);
    G.yaw = atan2f(DX[l->sdir], -DZ[l->sdir]);
    G.eye = 1.62f; G.ground = 1;
    G.state = ST_PLAY;
    for (int i = 0; i < l->nspider; i++) {
        v3 p = centre(l->spider[i].x, l->spider[i].z);
        G.sp[G.nsp++] = (Spider){.p = p, .goal = p, .alive = 1, .scale = rndr(&R, .9f, 1.2f), .yaw = rndr(&R, -3, 3), .t = 9, .dir = rndi(&R, 4)};
    }
    G.time = 1;
    ui_volume(-1);
}

void game_step(float dt, const Input *in) {
    G.st += dt;
    G.time += dt;
    G.gestt -= dt; G.msgt -= dt; G.hurtt -= dt; G.revealt -= dt;
    G.hurt = maxf(0, G.hurt - dt * 1.1f);
    G.flash = maxf(0, G.flash - dt * 1.9f);
    G.shake = maxf(0, G.shake - dt * 1.5f);
    G.mapt += ((G.map ? 1.f : 0.f) - G.mapt) * (1 - expf(-dt * 14));
    if (G.state == ST_PLAY) {
        hands(dt, in);
        if (G.state != ST_PLAY) return;
        you(dt);
    } else if (G.state == ST_FALL) {
        if (G.st > .85f) {                                   // back on the edge
            G.p = G.safe; G.p.y = 0; G.v = V(0, 0, 0); G.vy = 0; G.ground = 1; G.state = ST_PLAY; G.st = 0; G.hurtt = 1.5f;
            G.stick = 0; memset(G.touch, 0, sizeof G.touch);
        }
    } else { G.v = mul(G.v, expf(-dt * 5)); if (G.state == ST_DEAD) G.eye += (.28f - G.eye) * (1 - expf(-dt * 4)); }
    for (int i = 0; i < G.l->ntrap; i++) {
        float d = hypotf((G.l->trap[i].x + .5f) * S - G.p.x, (G.l->trap[i].z + .5f) * S - G.p.z);
        if (d < 16 || (G.l->trap[i].kind == T_BOULDER && G.l->trap[i].t >= 0)) trap_step(i, dt);
    }
    arrows(dt);
    spiders(dt);
    // diamonds
    if (G.state == ST_PLAY) for (int i = 0; i < G.l->ngem; i++) {
        Gem *g = &G.l->gem[i];
        if (g->got || hypotf(g->p.x - G.p.x, g->p.z - G.p.z) > .85f) continue;
        g->got = 1; G.gems++;
        G.score += 100 * G.l->number;
        G.flash = .55f;
        int left = G.l->ngem - G.gems;
        if (G.hearts < 5) G.hearts++;
        plat_fx("gem", .9f, 0);
        plat_buzz(90, .7f);
        const float *c = GEMCOL[g->kind];
        for (int k = 0; k < 46; k++) {
            v3 d = norm(V(rndr(&R, -1, 1), rndr(&R, -.2f, 1.2f), rndr(&R, -1, 1)));
            puff(g->p, mul(d, rndr(&R, .5f, 2.4f)), rndr(&R, .04f, .13f), rndr(&R, .6f, 1.5f), 1, c[0], c[1], c[2]);
        }
        char b[48];
        if (left) { snprintf(b, sizeof b, left == 1 ? "ONE DIAMOND LEFT" : "%d DIAMONDS LEFT", left); game_say(b, 0, 2.2f); }
        else { G.state = ST_WON; G.st = 0; G.map = 0; plat_fx("won", 1, 0); }
    }
    // gold: the quicker one follows the other, the higher it rings
    G.streakt -= dt;
    if (G.streakt <= 0) G.streak = 0;
    if (G.state == ST_PLAY) for (int i = 0; i < G.l->ncoin; i++) {
        Coin *c = &G.l->coin[i];
        float dx = c->p.x - G.p.x, dz = c->p.z - G.p.z;
        if (c->got || dx * dx + dz * dz > .75f * .75f || G.p.y > 1.3f) continue;
        static const float up[8] = {0, 2, 4, 7, 9, 12, 14, 16};
        c->got = 1; G.coins++; G.score += 10;
        plat_fx("coin", .55f, up[mini(G.streak, 7)]);
        G.streak++; G.streakt = 4;
        for (int k = 0; k < 9; k++) puff(c->p, mul(norm(V(rndr(&R, -1, 1), rndr(&R, 0, 1.4f), rndr(&R, -1, 1))), rndr(&R, .4f, 1.3f)), rndr(&R, .03f, .07f), rndr(&R, .3f, .7f), 1, 1, .74f, .32f);
    }
    for (int i = 0; i < G.l->neye; i++) {
        Eye *e = &G.l->eye[i];
        if (e->got || hypotf(e->p.x - G.p.x, e->p.z - G.p.z) > .7f) continue;
        e->got = 1; G.revealt = 7; G.map = 1;
        plat_fx("eye", .9f, 0);
        game_say("THE EYE SHOWS YOU WHERE YOU ARE", 0, 3);
    }
    for (int i = 0; i < 260; i++) if (G.part[i].life > 0) {
        G.part[i].life -= dt;
        G.part[i].p = add(G.part[i].p, mul(G.part[i].v, dt));
        if (G.part[i].kind == 0) G.part[i].v = mul(G.part[i].v, expf(-dt * 2.2f));
        else if (G.part[i].kind == 1) { G.part[i].v = mul(G.part[i].v, expf(-dt * 1.8f)); G.part[i].v.y += dt * .3f; }
        else { G.part[i].v.y -= dt * 7; if (G.part[i].p.y < .02f) { G.part[i].p.y = .02f; G.part[i].v = V(0, 0, 0); } }
    }
    // the nearest fire crackles
    float best = 0;
    for (int i = 0; i < G.l->ntorch; i++) best = maxf(best, near_(G.l->torch[i].p, 6));
    plat_loop(3, "crackle", best * .5f, 0);
    (void)UP;
}

void game_draw(void) {
    // the eye: steps, breath, blows
    float v = hypotf(G.v.x, G.v.z), w = clampf(v / RUN, 0, 1) * (G.ground ? 1 : .2f) * (G.slide > 0 ? 0 : 1);
    Cam c = {.t = G.time, .hand = 1.25f, .fovy = 1.03f + .05f * w, .vel = G.v, .crouch = G.ducked};
    float ph = G.bobph * 3.1415927f;
    c.bob = fabsf(sinf(ph)) * w; c.bobside = sinf(ph) * w;
    c.p = add(G.p, V(0, G.eye + c.bob * .045f - .02f * w + .006f * sinf(G.time * 1.4f), 0));
    c.p = mad(c.p, V(cosf(G.yaw), 0, sinf(G.yaw)), c.bobside * .022f);
    float sh = G.shake * G.shake;
    c.yaw = G.yaw + sh * .035f * sinf(G.time * 47); c.pitch = G.pitch + sh * .03f * sinf(G.time * 53 + 1) + G.hurt * .03f;
    c.roll = c.bobside * .006f + G.hurt * .05f + (G.slide > 0 ? .035f : 0);
    if (G.state == ST_DEAD) { c.roll = .55f * smooth(0, .8f, G.st); c.pitch += .1f * smooth(0, .8f, G.st); }
    // never through the wall
    scene_begin(&c);
    scene_static();
    actors_draw();
    scene_lights();
    ui_hud();
}
