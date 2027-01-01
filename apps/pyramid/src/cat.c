// The cat: what she has in mind. She waits behind the first guardian, then
// comes along, a little ahead and to the side. She smells what is hidden, and
// miaows, the more the nearer you are. Called, she leads to where one could go
// next. She is never far: when you fall behind she waits where you see her, and
// when you go another way she comes along. She can be petted at any time.
#include "game.h"
#define R g_rng
#define C G.cat

static int cellp(v3 p) { return at(G.l, cellof(p.x), cellof(p.z)); }
static v3 flat_(v3 a) { a.y = 0; return a; }

static void miaow(float loud, float pitch) { fxat("meow", C.p, 16, loud, pitch); C.pose.nod = .30f; }

void cat_new(void) {
    memset(&C, 0, sizeof C);
    C.p = G.l->cat;
    C.yaw = 0;
    C.pose.sit = 1;
    C.meow = 2;
}

static int clear_(v3 a, v3 b);

// where she leads to. Gold: one piece after the other, the nearest to her first,
// and none twice; she does not turn round for what you pick up meanwhile.
static uint8_t past[MAXCOIN + 256];
static int goal_ = -1;
static int there_(int k) { return k >= 0 && (k < MAXCOIN ? k < G.l->ncoin && !G.l->coin[k].got : !G.l->jar[k - MAXCOIN].broken); }
static void pass_(void) { if (goal_ >= 0) past[goal_] = 1; goal_ = -1; }
static void aim_(void) {
    const Level *l = G.l;
    v3 to;
    C.go = go_next(&to);
    if (C.go != GO_GOLD) { C.to = to; goal_ = -1; return; }
    if (there_(goal_) && !past[goal_]) return;
    static int16_t far_[CELLS];
    steps(cellp(C.p), far_);
    for (int again = 0; again < 2; again++) {
        float best = 1e9f;
        goal_ = -1;
        for (int k = 0; k < MAXCOIN + l->njar; k++) {
            if (!there_(k) || past[k]) continue;
            const Prop *j = k < MAXCOIN ? NULL : &l->prop[l->jar[k - MAXCOIN].prop];
            int c = j ? j->cell : l->coin[k].cell;
            v3 p = flat_(j ? j->p : l->coin[k].p);
            if (far_[c] < 0) continue;
            float q = far_[c] * S + .2f * len(sub(p, flat_(C.p)));
            if (q < best) { best = q; goal_ = k; C.to = p; }
        }
        if (goal_ >= 0) return;
        memset(past, 0, sizeof past);                        // all shown: once more
    }
    C.to = to;
}

// do you see her, or would you, if you looked down?
static int in_view(v3 p) {
    v3 d = flat_(sub(p, G.p));
    return dot(d, yawdir(G.yaw)) > .45f * len(d) && sees(G.l, G.p.x, G.p.z, p.x, p.z);
}

// out of sight she takes a short cut: she comes from behind you
static void come_near(void) {
    v3 you = V(G.p.x, 0, G.p.z), f = yawdir(G.yaw), rt = V(-f.z, 0, f.x);
    static const float AT[5][2] = {{-1.5f, .6f}, {-1.5f, -.6f}, {-1.3f, 0}, {-.6f, .5f}, {-.6f, -.5f}};
    for (int i = 0; i < 5; i++) {
        v3 q = mad(mad(you, f, AT[i][0]), rt, AT[i][1]);
        if (clear_(you, q)) { C.p = q; C.yaw = atan2f(f.x, f.z); C.speed = 0; C.gone = C.stuck = 0; return; }
    }
    C.p = mad(you, f, -.3f); C.speed = 0; C.gone = C.stuck = 0;
}

static float pitch0;
void cat_pet(void) {
    if (!C.with || C.state == CAT_PET || G.state != ST_PLAY) return;
    v3 you = V(G.p.x, 0, G.p.z), f = yawdir(G.yaw);
    float d = len(flat_(sub(you, C.p)));
    if ((d > 3.5f || !clear_(C.p, you)) && !in_view(C.p)) come_near();
    // where she comes to: before you, or as nearly as there is room
    static const float TO[9] = {0, .5f, -.5f, 1, -1, 1.7f, -1.7f, 2.5f, 3.14f};
    C.to = mad(you, f, .6f);
    for (int i = 8; i >= 0; i--) { v3 q = mad(you, yawdir(G.yaw + TO[i]), 1.15f); if (clear_(you, q)) C.to = q; }
    v3 h = flat_(sub(C.p, you));
    d = len(h);
    if (d > .85f && d < 1.6f && dot(h, f) > .8f * d && clear_(C.p, you)) C.to = C.p;
    C.state = CAT_PET; C.t = -2.6f; C.still = 0;
    pitch0 = G.pitch;
    plat_buzz(25, .4f);
}

void cat_call(void) {
    if (!C.with || G.state != ST_PLAY) return;
    v3 you = V(G.p.x, 0, G.p.z);
    if (len(sub(you, flat_(C.p))) > 5 || !sees(G.l, you.x, you.z, C.p.x, C.p.z)) {       // first of all she comes
        if (!in_view(C.p)) come_near();
        C.state = CAT_FOLLOW; C.t = 0; C.still = 0; C.to = you;
        miaow(.8f, 2);
        plat_buzz(25, .4f);
        return;
    }
    C.state = CAT_LEAD; C.t = 0; C.still = 0; C.stuck = 0; C.wait = 0;
    memset(past, 0, sizeof past); goal_ = -1;
    C.task = 3; C.lost = 0;
    aim_();
    G.callt = 0;
    plat_fx("meow", .55f, 2);
    plat_buzz(25, .4f);
}

// free to walk straight there?
static int clear_(v3 a, v3 b) {
    const Level *l = G.l;
    v3 d = flat_(sub(b, a));
    float L = len(d);
    if (L < .05f) return 1;
    v3 n = mul(d, 1 / L), s = V(-n.z * .22f, 0, n.x * .22f);
    for (int k = -1; k <= 1; k++) if (!sees(l, a.x + s.x * k, a.z + s.z * k, b.x + s.x * k, b.z + s.z * k)) return 0;
    for (float t = 0; t < L; t += .6f) if (shut(cellp(mad(a, n, t)))) return 0;
    return !shut(cellp(b));
}

// she turns like a body with weight, not like a pointer
static void turn_(float a, float most, float dt) {
    C.yawv += (clampf(a * 6.5f, -most, most) - C.yawv) * (1 - expf(-dt * 11));
    C.yaw = wrapa(C.yaw + C.yawv * dt);
}

// one step of the way to q, as fast as vmax at most; returns how far it still is, straight
static float walk_to(v3 q, float vmax, float near_, float dt) {
    const Level *l = G.l;
    v3 aim = q, d = flat_(sub(q, C.p));
    float dist = len(d), left = dist;
    if (!clear_(C.p, q)) {
        int w = way(cellp(C.p), cellp(q));
        if (w < 0) { C.speed *= expf(-dt * 8); return dist; }
        aim = centre(w % l->n, w / l->n);
        int w2 = way(w, cellp(q));                           // look one further ahead: she cuts the corners
        if (w2 >= 0 && clear_(C.p, centre(w2 % l->n, w2 / l->n))) aim = centre(w2 % l->n, w2 / l->n);
        d = flat_(sub(aim, C.p));
        left = 9;
    }
    // round what stands in the way
    v3 n = norm(d);
    for (int i = 0; i < l->nprop; i++) {
        const Prop *o = &l->prop[i];
        if (o->r <= 0 || o->p.y > .5f) continue;
        v3 e = flat_(sub(o->p, C.p));
        float k = len(e), rr = (o->kind == PK_SARCO ? 1.4f : o->r) + .22f;
        if (k > rr + .7f || dot(e, n) < 0 || k < .01f) continue;
        v3 s = V(-e.z / k, 0, e.x / k);
        if (dot(s, n) < 0) s = mul(s, -1);
        if (fabsf(dot(e, V(-n.z, 0, n.x))) < rr) n = norm(add(mul(n, .35f), s));
    }
    float want = clampf((left - near_) * 3.2f, 0, vmax);
    C.speed += (want - C.speed) * (1 - expf(-dt * (want > C.speed ? 3.2f : 8)));
    if (C.speed > .12f) {
        float a = wrapa(atan2f(n.x, n.z) - C.yaw);
        turn_(a, 5.5f, dt);
        C.p = add(C.p, mul(V(sinf(C.yaw), 0, cosf(C.yaw)), C.speed * dt * clampf(1.25f - fabsf(a) * .7f, .15f, 1)));
        collide(&C.p, .17f, 0, 1);
    }
    return dist;
}

static void face(v3 q, float dt) {
    v3 d = sub(q, C.p);
    float a = wrapa(atan2f(d.x, d.z) - C.yaw);
    if (fabsf(a) > .5f || C.still < .3f) turn_(a, 2.8f, dt);
}

static int look_at(v3 q, float dt) {                         // only her head; 0: she would have to turn round
    v3 d = sub(q, add(C.p, V(0, .5f, 0)));
    float a = wrapa(atan2f(d.x, d.z) - C.yaw), e = atan2f(d.y, hypotf(d.x, d.z));
    int ok = fabsf(a) < 1.5f;
    C.pose.turn += ((ok ? clampf(a, -1.15f, 1.15f) : 0) - C.pose.turn) * (1 - expf(-dt * 6));
    C.pose.nod += ((ok ? clampf(e, -.5f, .62f) : 0) - C.pose.nod) * (1 - expf(-dt * 5));
    return ok;
}

// steps from you to the secret door, if it lies near and is still shut
static int scent(void) {
    const Secret *s = &G.l->secret;
    if (!s->x || s->opening) return 99;
    int a = G.away[at(G.l, s->x + DX[s->dir], s->z + DZ[s->dir])];
    return a < 0 ? 99 : a;
}

void cat_step(float dt) {
    const Level *l = G.l;
    CatPose *o = &C.pose;
    v3 you = V(G.p.x, 0, G.p.z), eye = add(G.p, V(0, G.eye, 0)), f = yawdir(G.yaw), rt = V(-f.z, 0, f.x);
    float d = len(flat_(sub(you, C.p))), v = hypotf(G.v.x, G.v.z), sit = 0, tail = .2f, wag = .2f, paw = 0;
    int seen = sees(l, you.x, you.z, C.p.x, C.p.z);
    C.gone = d > 6 || (d > 1.5f && !seen) ? C.gone + dt : 0;
    C.t += dt; C.meow -= dt; G.callt -= dt;
    o->t = G.time;
    switch (C.state) {
    case CAT_WAIT: {
        sit = 1; C.speed = 0;
        int open = G.away[cellp(C.p)] >= 0;
        if (d < 11) { face(you, dt); look_at(eye, dt); }
        if (C.meow <= 0 && d < (open ? 14 : 9)) { miaow(.7f, rndr(&R, -1, 2)); C.meow = rndr(&R, 5, 8); }
        if (open && d < 2.9f) {
            v3 n = norm(flat_(sub(you, C.p)));
            C.state = CAT_JUMP; C.t = 0; C.from = C.p; C.to = mad(flat_(C.p), n, 1.35f);
            C.yaw = atan2f(n.x, n.z);
            miaow(.8f, 3);
        }
        break;
    }
    case CAT_JUMP: {                                         // down from the stone
        float t = clampf((C.t - .25f) / .5f, 0, 1);
        sit = 0;
        o->low = C.t < .25f ? smooth(0, .25f, C.t) : maxf(0, 1 - (C.t - .75f) * 4) * (t >= 1);
        if (C.t > .25f) {
            C.p = lerp3(C.from, C.to, t);
            C.p.y = lerpf(C.from.y, 0, t * t) + .28f * 4 * t * (1 - t) * (1 - t * .5f);
            o->leap = sinf(t * 3.1416f) * .8f; o->pitch = lerpf(.25f, -.55f, t) * sinf(t * 3.1416f);
        }
        if (C.t > 1.0f) {
            C.state = CAT_FOLLOW; C.t = 0; C.with = 1; C.p.y = 0; o->leap = o->low = o->pitch = 0;
            G.callt = 6;
            game_say("THE CAT COMES WITH YOU", 0, 3);
            plat_fx("purr", .6f, 0);
        }
        break;
    }
    case CAT_FOLLOW: {
        v3 to = C.to;
        if (v > 1.2f) {                                      // ahead and to the side, where you can see her
            float sd = dot(flat_(sub(C.p, you)), rt) < 0 ? -1 : 1;
            v3 p = mad(mad(you, f, 3.0f), rt, sd * .62f);
            to = clear_(you, p) ? p : mad(you, f, clear_(you, mad(you, f, 1.3f)) ? 1.3f : -.4f);
            C.to = to; C.still = 0;
        } else if (d > 3.6f || d < 1.4f || !clear_(C.p, you)) {       // she comes, and sits down before you, where you see all of her
            static const float AT[6][2] = {{2.6f, .55f}, {2.6f, -.55f}, {2.6f, 0}, {1.9f, .4f}, {1.9f, -.4f}, {1.5f, 0}};
            to = mad(you, norm(flat_(sub(C.p, you))), 1.5f);
            for (int i = 0; i < 6; i++) { v3 p = mad(mad(you, f, AT[i][0]), rt, AT[i][1]); if (clear_(you, p)) { to = p; break; } }
            C.to = to;
        }
        float e = walk_to(to, minf(maxf(d > 4 ? 2.3f : 1.5f, v * (dot(sub(C.p, you), f) < 1.5f ? 1.08f : 1.0f)), 4.6f), .12f, dt);
        C.still = C.speed < .25f ? C.still + dt : 0;
        if (C.still > .2f) { look_at(eye, dt); if (C.still > .8f && fabsf(o->turn) > 1.1f) face(you, dt); }
        sit = C.still > 1.1f;
        tail = .9f; wag = .35f;
        int sc = scent();
        if (sc <= 5) {                                       // she has smelt something
            v3 q = add(slab_pos(), V(0, 1, 0));
            if (C.still > .2f || sc < 2) look_at(q, dt);
            wag = 1;
            G.callt = maxf(G.callt, .3f);
            if (C.meow <= 0) { miaow(lerpf(.9f, .45f, sc / 5.f), rndr(&R, 1, 4)); C.meow = 1.5f + .55f * sc; }
        } else if (C.meow <= -14) { if (C.still > 2 && rndf(&R) < .5f) miaow(.35f, rndr(&R, -2, 2)); C.meow = rndr(&R, 0, 12); }
        // she was leading when you went another way, or petted her: on with it
        if (C.task > 0 && d < 4 && seen && C.t > 1.2f) { C.task--; C.state = CAT_LEAD; C.t = 0; C.still = 0; C.stuck = 0; C.wait = 0; C.lost = 0; break; }
        // lost on the way: she comes round the corner behind you
        C.stuck = d > 3.6f && e > 1 && C.speed < .4f ? C.stuck + dt : 0;
        if ((C.gone > .5f || C.stuck > 1.5f) && !in_view(C.p)) come_near();
        break;
    }
    case CAT_LEAD: {
        // She goes on as long as you come after her, at your pace and a little
        // ahead, round corners too. Only when you stand still or go another way
        // does she wait.
        aim_();
        float e = len(flat_(sub(C.to, C.p)));
        int here = cellp(C.p), mine = cellp(you), steps_ = G.away[here];
        int w = seen ? -1 : way(mine, here);
        v3 h = w >= 0 && w != mine ? flat_(sub(centre(w % l->n, w / l->n), you)) : flat_(sub(C.p, you));     // the way to her
        int come = v > .6f && (d < 3 || dot(V(G.v.x, 0, G.v.z), norm(h)) > .25f * v) && steps_ >= 0 && steps_ <= 4;
        static int16_t gd[CELLS];                            // or are you even before her on the way there?
        steps(cellp(C.to), gd);
        int ahead = gd[mine] >= 0 && (gd[mine] < gd[here] || (gd[mine] == gd[here] && len(flat_(sub(C.to, you))) < e));
        come |= ahead && d < 7;
        if (ahead && C.gone > .5f && !in_view(C.p)) { come_near(); break; }       // you run on before her: she catches up
        tail = 1; wag = .5f;
        C.lost = come || (seen && d < 6) ? 0 : C.lost + dt;
        if (C.lost > (v > 1.5f ? .8f : 3.0f)) { C.state = CAT_FOLLOW; C.t = 0; C.still = 0; C.to = C.p; C.gone = 0; break; }     // you go another way: so does she
        C.wait = come ? 0 : C.wait ? d > 2.2f : d > 4.2f || (!seen && d > 1.5f);
        if (C.wait && !seen) { C.still = 0; walk_to(you, 1.9f, .5f, dt); }      // a corner between you: back to where you see her
        else if (C.wait) {                                   // she looks round
            C.speed *= expf(-dt * 7);
            C.still += dt;
            face(you, dt); look_at(eye, dt);
            sit = C.still > 1.2f;
            if (C.meow <= 0) { miaow(.6f, rndr(&R, 0, 3)); C.meow = 4; }
        } else {
            C.still = 0;
            o->turn *= expf(-dt * 5); o->nod *= expf(-dt * 5);
            walk_to(C.to, come ? (ahead ? clampf(v * 1.1f, 2.2f, 4.7f) : clampf(v + (2.7f - d) * 1.3f, 1.1f, 4.6f)) : 1.7f, C.go == GO_GOLD ? -1.5f : .15f, dt);
            C.stuck = C.speed < .3f ? C.stuck + dt : 0;
            if (C.go == GO_GOLD) {                           // gold: past it, and on to the next
                if (e < .5f || C.stuck > 1.5f) { pass_(); C.stuck = 0; }
            } else if (e < .55f || (C.stuck > 1.5f && e < 1.6f)) { C.state = CAT_SHOW; C.t = 0; C.stuck = 0; C.lost = 0; if (C.go == GO_SECRET) G.l->secret.known = 1; }
        }
        break;
    }
    case CAT_SHOW: {                                         // here it is
        v3 q = C.go == GO_SECRET ? slab_pos() : C.go == GO_GATE && gate_next() >= 0 ? gate_pos(&l->gate[gate_next()]) : C.to, now;
        C.speed *= expf(-dt * 9);
        C.still += dt;
        int next = go_next(&now), same = next == C.go && len(sub(now, C.to)) < .3f;
        tail = .7f; wag = .8f;
        if (C.go == GO_SECRET) {                             // up against the wall with a paw
            face(q, dt);
            paw = fmodf(C.t, 2.6f) < 1.5f ? smooth(0, .25f, fmodf(C.t, 2.6f)) : 0;
            look_at(add(q, V(0, 1.1f, 0)), dt);
            if (paw > .5f && fmodf(C.t, .32f) < dt) fxat("scratch", C.p, 9, .35f, rndr(&R, -2, 2));
            if (C.meow <= 0) { miaow(.8f, rndr(&R, 1, 4)); C.meow = 2.6f; }
        } else { face(C.t > 1.2f ? you : q, dt); look_at(C.t > 1.2f ? eye : q, dt); if (C.meow <= 0 && d > 2) { miaow(.6f, 2); C.meow = 3; } }
        sit = C.go != GO_SECRET && C.still > .5f;
        C.lost = (seen && d < 5) || (v > .6f && dot(V(G.v.x, 0, G.v.z), flat_(sub(C.p, you))) > 0) ? 0 : C.lost + dt;
        int done = C.go != GO_SECRET && d < 1.8f && C.t > 1.5f;
        if (!same && C.go == GO_SECRET) { C.state = CAT_LEAD; C.t = C.still = C.stuck = C.lost = 0; C.wait = 0; }    // open: into it
        else if (!same || done || C.lost > .7f) { if (!same || done) C.task = 0; C.state = CAT_FOLLOW; C.t = 0; C.still = 0; C.to = C.p; }
        break;
    }
    case CAT_PET: {
        // you look down to her, and up again
        float down = C.t > 2.6f ? pitch0 : C.t < 0 && d > 2.2f ? G.pitch : -atan2f(G.eye - .58f, maxf(d, .8f));
        G.pitch += (down - G.pitch) * (1 - expf(-dt * 5));
        if (C.t < 0) {                                       // closer first
            float e = walk_to(C.to, d > 2.5f ? 2.3f : 1.6f, .1f, dt);
            look_at(eye, dt); tail = 1; wag = .2f;
            if (e < .25f || C.t + dt >= 0) { C.t = 0; plat_fx("purr", .7f, 0); plat_buzz(40, .3f); }
            break;
        }
        C.speed = 0; C.still = 1;
        if (C.t < 1.2f) {                                    // ... and turn to her, if she found no room before you
            v3 h = sub(C.p, you);
            float a = wrapa(atan2f(h.x, -h.z) - G.yaw);
            if (fabsf(a) > .15f) G.yaw = wrapa(G.yaw + a * (1 - expf(-dt * 5)));
        }
        face(you, dt); look_at(eye, dt);
        o->tilt = .32f * sinf(C.t * 3.2f) * smooth(0, .4f, C.t) * smooth(2.8f, 2.3f, C.t);
        o->nod += dt * 1.2f * (.55f - o->nod);
        sit = 1; tail = 1; wag = .1f;
        if (C.t > 3.3f || (C.t > 1 && v > 1.0f)) { C.state = CAT_FOLLOW; C.t = 0; C.still = 2; C.to = C.p; o->tilt = 0; C.purr = 6; }
        break;
    }
    }
    if (C.state == CAT_FOLLOW && C.still > 0 && C.still < .2f) o->turn *= expf(-dt * 5);
    if (C.speed > .6f && C.state != CAT_WAIT) { o->turn *= expf(-dt * 4); o->nod *= expf(-dt * 4); }
    if (C.speed > .3f) sit = 0;
    o->sit += (sit - o->sit) * (1 - expf(-dt * (sit ? 4.5f : 9)));
    o->move += (clampf(C.speed / 4.2f, 0, 1.15f) - o->move) * (1 - expf(-dt * 7));
    static float yaw0, sp0;                                  // bent into the turn; back on her haunches when she starts, forward when she stops
    float yv = dt > 0 ? clampf(wrapa(C.yaw - yaw0) / dt, -6, 6) : 0, ac = dt > 0 ? clampf((C.speed - sp0) / dt, -8, 8) : 0;
    yaw0 = C.yaw; sp0 = C.speed;
    if (C.state == CAT_WAIT || C.state == CAT_JUMP) yv = ac = 0;
    o->bend += (clampf(yv * .17f, -.50f, .50f) - o->bend) * (1 - expf(-dt * 7));
    o->lean += (clampf(ac * .016f, -.09f, .07f) - o->lean) * (1 - expf(-dt * 6));
    o->gait += dt * cat_rate(o->move, C.speed, CATS);
    o->tail += (tail - o->tail) * (1 - expf(-dt * 3));
    o->wag += (wag - o->wag) * (1 - expf(-dt * 3));
    o->paw += (paw - o->paw) * (1 - expf(-dt * 10));
    // her eyes: now and then a blink; slow, and half shut for a while, when she sits with you; shut when she is petted
    static float blink, slow;
    blink -= dt;
    if (blink < 0) { slow = C.state == CAT_FOLLOW && C.still > 3 && scent() > 5 && rndf(&R) < .6f; blink = slow ? rndr(&R, 4, 7) : rndr(&R, 2.5f, 6); C.lids = slow ? 1.9f : .22f; }
    C.lids = maxf(C.lids - dt, 0);
    float shut = C.state == CAT_PET ? 1.0f * smooth(.1f, .7f, C.t) * smooth(2.8f, 2.4f, C.t) : C.lids <= 0 || C.speed > 2 ? 0 : slow ? .9f : 1;
    o->lids += (shut - o->lids) * (1 - expf(-dt * (slow || C.state == CAT_PET ? 5 : 30)));
}
