#include "crew.h"

#include <string.h>

const char *const CREW_MESH[CREW_MESHES] = {"him", "her", "him_head", "her_head", "him_upper", "him_fore", "her_upper", "her_fore", "her_point", "wheel_s"};

#define PI 3.14159265f
#define BIG 1.20f                          // a little larger than life: they are to be seen from behind the car
#define HEAD 1.40f
#define UPPER (0.285f * BIG)
#define FORE (0.310f * BIG)                // elbow to the middle of the hand

static const V3 HIP[2] = {{-0.38f, -0.03f, 0.47f}, {0.38f, -0.03f, 0.48f}};
static const V3 WHEEL = {-0.38f, 0.40f, 0.86f};
static const V3 SKULL = {0, -0.012f, 0.165f};

static float hash(int i, int k) { float x = sinf(i * 127.1f + k * 311.7f) * 43758.547f; return x - floorf(x); }

static void spring(Spring *s, float to, float k, float damp, float dt) {
    s->d += ((to - s->v) * k - s->d * damp) * dt;
    s->v += s->d * dt;
}

static V3 mix3(V3 a, V3 b, float t) { return add(a, mul(sub(b, a), t)); }

static Turn sized(Turn m, float k) { return (Turn){mul(m.x, k), mul(m.y, k), mul(m.z, k)}; }

// An arm from the shoulder to where the hand is to be: the elbow goes towards
// `pole`; `palm` is where the back of the hand looks.
static void arm(CrewPart *u, CrewPart *f, int upper, int fore, V3 from, V3 hand, V3 pole, V3 palm, int left) {
    V3 d = sub(hand, from);
    float l = sqrtf(dot(d, d)), most = (UPPER + FORE) * 0.985f;
    if (l > most) hand = add(from, mul(d, most / l)), d = sub(hand, from), l = most;
    if (l < 0.12f) l = 0.12f;
    V3 n = mul(d, 1 / l);
    float a = (l * l + UPPER * UPPER - FORE * FORE) / (2 * l), h = sqrtf(fmaxf(UPPER * UPPER - a * a, 0));
    V3 p = norm(sub(pole, mul(n, dot(pole, n)))), elbow = add(from, add(mul(n, a), mul(p, h)));
    V3 y = norm(sub(elbow, from)), z = norm(sub(p, mul(y, dot(p, y))));
    *u = (CrewPart){upper, sized((Turn){cross(y, z), y, z}, BIG), from};
    y = norm(sub(hand, elbow));
    z = norm(sub(palm, mul(y, dot(palm, y))));
    V3 x = cross(y, z);
    if (left) x = mul(x, -1);
    *f = (CrewPart){fore, sized((Turn){x, y, z}, BIG), elbow};
}

// ---------------------------------------------------------------- hair

static void roots(Crew *w) {
    int n = 0;
    for (int i = 0; n < LOCKS_HER; i++) {
        // evenly over a ball; those before the hairline are left out
        float z = 1 - 2 * fmodf((i + 0.5f) * 0.6180340f, 1), a = i * 2.3999632f, r = sqrtf(1 - z * z);
        V3 d = v3(r * cosf(a), r * sinf(a), z), at = v3(d.x * 0.086f, -0.014f + d.y * 0.104f, 0.178f + d.z * 0.095f);
        if (z < -0.55f || -(at.y * 0.92f - (at.z - 0.172f) * 0.62f) + 0.030f < 0) continue;
        Lock *k = &w->lock[n++];
        k->root = mul(at, HEAD);
        k->dir = norm(v3(d.x * 0.75f, d.y - 0.75f, d.z * 0.30f + (z > 0.3f ? 0.10f : -0.45f)));
        k->link = (0.34f + 0.12f * hash(i, 1) + 0.09f * z) * HEAD / 1.1f / LINKS;
        k->wide = 0.016f + 0.012f * hash(i, 2);
        k->shade = 0.66f + 0.34f * hash(i, 3); k->phase = at.x * 16 + at.z * 9 + hash(i, 4) * 1.3f; k->stiff = 0.055f;
    }
    for (int i = 0; n < LOCKS; i++) {
        // his: a tuft on top and at the back that ruffles
        float a = i * 2.3999632f, r = sqrtf((i + 0.5f) / LOCKS_HIM), x = r * cosf(a), y = r * sinf(a);
        V3 at = v3(x * 0.066f, -0.006f + y * 0.092f, 0.180f + 0.094f * sqrtf(fmaxf(0, 1 - 0.80f * r * r)));
        Lock *k = &w->lock[n++];
        k->root = mul(at, HEAD);
        k->dir = norm(v3(x * 0.35f, -0.85f + y * 0.15f, 0.30f));
        k->link = (0.070f + 0.035f * hash(i, 5)) * HEAD / LINKS;
        k->wide = 0.017f + 0.009f * hash(i, 6);
        k->shade = 0.65f + 0.35f * hash(i, 7); k->phase = x * 3 + hash(i, 8) * 1.5f; k->stiff = 0.30f;
    }
}

static void ball(V3 *p, V3 c, float r) {
    V3 d = sub(*p, c);
    float q = dot(d, d);
    if (q < r * r) *p = add(c, mul(d, r / sqrtf(q + 1e-9f)));
}

static void hair(Crew *w, const Car *c, const Turn *head, const V3 *neck, V3 down, float dt) {
    // the wind over the windscreen: slower than the car, upwards a little, never the same
    float v = c->vx, t = w->t;
    float gust = 1 + 0.22f * sinf(t * 2.3f) + 0.16f * sinf(t * 5.1f + 1), blow = 0.9f + fabsf(v) * 0.30f;
    V3 wind = v3(0.5f * sinf(t * 0.7f) - c->vy * -0.25f, (v >= 0 ? -1 : 1) * blow * gust, 0.07f * blow);
    if (c->fly > 0) wind = add(wind, v3(9 * sinf(t * 13), 0, 6 * cosf(t * 17)));
    // what the car's own movement does to it: the other way round
    V3 pull = add(mul(down, 9.8f), v3(clampf(c->ay, -22, 22) * 0.8f, -clampf(c->ax, -25, 18), clampf(-c->vz, -4, 4) * 2));
    int steps = dt > 0.014f ? 2 : 1;
    float h = dt / steps, drag = 2.4f + 0.10f * blow, keep = expf(-drag * h);
    for (int s = 0; s < steps; s++)
        for (int i = 0; i < LOCKS; i++) {
            Lock *k = &w->lock[i];
            int him = i >= LOCKS_HER, seat = him == w->she;
            const Turn *m = &head[seat];
            V3 base = neck[seat], root = add(base, turn(m, k->root)), dir = turn(m, k->dir), skull = add(base, turn(m, mul(SKULL, HEAD)));
            float side = k->root.x * 9;
            k->p[0] = root;
            for (int q = 1; q <= LINKS; q++) {
                float f = (float)q / LINKS, a = t * (9 + blow * 0.25f) + k->phase - f * 5;
                V3 air = add(wind, mul(v3(0.75f * sinf(a) + side * 0.75f, 0.35f * sinf(a * 0.7f + 2), cosf(a * 1.31f) * 0.75f), blow * 0.24f));
                V3 vel = add(air, mul(sub(k->v[q], air), keep));
                vel = add(vel, mul(pull, h));
                V3 old = k->p[q], p = add(old, mul(vel, h));
                // stiffer at the root
                float st = k->stiff * (him ? 1 : (1 - f) * (1 - f) * 2.2f);
                p = mix3(p, add(root, mul(dir, k->link * q)), 1 - powf(1 - fminf(st, 0.9f), h * 60));
                ball(&p, skull, 0.101f * HEAD);
                if (!him) {
                    ball(&p, add(base, v3(0, 0, -0.02f)), 0.075f);
                    ball(&p, add(base, v3(0.10f, 0.02f, -0.075f)), 0.085f);
                    ball(&p, add(base, v3(-0.10f, 0.02f, -0.075f)), 0.085f);
                    if (p.z < 1.02f && p.y < -0.28f) p.z = 1.02f;          // the seat, and the deck behind it
                }
                p = add(k->p[q - 1], mul(norm(sub(p, k->p[q - 1])), k->link));
                k->p[q] = p;
                k->v[q] = mul(sub(p, old), 1 / h);
                float fast = dot(k->v[q], k->v[q]);
                if (fast > 900) k->v[q] = mul(k->v[q], 30 / sqrtf(fast));
            }
        }
}

int crew_hair(const Crew *w, V3 eye, HairV *out, int from, int to) {
    HairV *o = out;
    for (int i = from; i < to; i++) {
        const Lock *k = &w->lock[i];
        const CrewPart *h = &w->part[2 + ((i >= LOCKS_HER) == w->she)];
        V3 mid = add(h->p, turn(&h->m, SKULL)), at[2], na[2], a2[2], n2[2];
        for (int q = 0; q <= LINKS; q++) {
            float f = (float)q / LINKS;
            V3 p = k->p[q], along = norm(sub(k->p[q < LINKS ? q + 1 : q], k->p[q ? q - 1 : 0])), look = norm(sub(eye, p));
            V3 s = norm(cross(along, look)), front = norm(cross(s, along)), away = norm(sub(p, mid));
            float r = k->wide * (0.85f + 0.4f * f - 1.10f * f * f);
            for (int e = 0; e < 2; e++) {
                a2[e] = add(p, mul(s, e ? r : -r));
                n2[e] = norm(add(add(mul(front, 0.45f), mul(s, e ? 0.42f : -0.42f)), mul(away, 0.9f)));
            }
            if (q) {
                float dark = k->shade * (0.80f + 0.20f * f);
                V3 P[4] = {at[0], at[1], a2[1], a2[0]}, N[4] = {na[0], na[1], n2[1], n2[0]};
                for (int e = 0; e < 4; e++, o++) {
                    *o = (HairV){{P[e].x, P[e].y, P[e].z}, {(signed char)(N[e].x * 127), (signed char)(N[e].y * 127), (signed char)(N[e].z * 127), 0}, {0}};
                    o->c[0] = (unsigned char)(255 * clampf(dark, 0, 1));
                }
            }
            memcpy(at, a2, sizeof at); memcpy(na, n2, sizeof na);
        }
    }
    return o - out;
}

// ---------------------------------------------------------------- what they do

#define HOP_S 0.95f
static void change(Crew *w) {               // each takes along how it sits and where its hands are
#define SWAP(a, b) do { __typeof__(a) x_ = a; a = b; b = x_; } while (0)
    SWAP(w->side[0], w->side[1]); SWAP(w->back[0], w->back[1]); SWAP(w->yaw[0], w->yaw[1]);
    SWAP(w->nod[0], w->nod[1]); SWAP(w->tip[0], w->tip[1]);
    for (int k = 0; k < 2; k++) { SWAP(w->hand[k], w->hand[2 + k]); SWAP(w->palm[k], w->palm[2 + k]); }
    w->hop = 1; w->yell = w->sulk = w->cheer = 0;
}

void crew_step(Crew *w, const Car *c, float mood, float talk, float dt) {
    if (!w->ready) {
        int n = w->crashes;
        memset(w, 0, sizeof *w);
        w->crashes = n; w->she = c->she;
        roots(w);
        w->back[0].v = w->back[1].v = 0.20f;
    }
    dt = clampf(dt, 1e-4f, 0.05f);
    if (w->she != c->she) change(w), w->she = c->she;
    w->hop = fmaxf(0, w->hop - dt / HOP_S);
    w->t += dt;
    float t = w->t, v = fabsf(c->vx);
    int up = c->fly > 0;

    // --- what has happened
    if (c->crashed) {
        w->style = w->crashes++ % 4;
        w->yell = 3.4f; w->sulk = 5 + 1.5f * fminf(w->crashes, 5);
    } else if (c->hit > 2.5f && c->hit_what != HIT_BUSH && !up && w->yell < 0.4f) w->style = 1, w->yell = 1.1f, w->sulk = fmaxf(w->sulk, 1.5f);
    if (!up) w->yell = fmaxf(0, w->yell - dt);
    if (w->yell <= 0) w->sulk = fmaxf(0, w->sulk - dt * (0.6f + mood));
    int yell = w->yell > 0 && !up, fun = (c->air > 0.18f || (c->drift && c->charge > 0.7f) || c->turbo > 0.4f) && w->yell <= 0 && w->sulk <= 0;
    w->cheer += clampf(fun - w->cheer, -1.6f * dt, 5 * dt);
    w->shift = c->shifted ? 0.34f : fmaxf(0, w->shift - dt);
    w->talk += (talk - w->talk) * fminf(1, dt * 10);
    if (c->land > 1.5f) for (int i = 0; i < 2; i++) w->nod[i].d -= fminf(c->land, 6) * 1.1f, w->back[i].d -= fminf(c->land, 6) * 0.5f;

    // --- how they sit: thrown about by what the car does, and leaning into it
    float ay = clampf(c->ay, -34, 34), ax = clampf(c->ax, -26, 20), look = clampf(c->steer * 1.5f + (c->drift ? c->drift * 0.35f : 0), -0.6f, 0.6f);
    float s = w->yell > 0 ? sinf(t * 19) : 0, toss = up ? sinf(t * 21) : 0;
    spring(&w->side[0], ay * 0.0070f + toss * 0.25f, 110, 11, dt);
    spring(&w->side[1], ay * 0.0095f - toss * 0.3f, 80, 9, dt);
    spring(&w->back[0], 0.17f + ax * 0.007f + 0.25f * toss, 110, 12, dt);
    spring(&w->back[1], 0.17f + ax * 0.010f - 0.25f * toss - (yell ? 0.10f : 0) + 0.08f * (w->sulk > 0 && !yell), 80, 10, dt);
    int at_him = yell && w->style != 3;
    spring(&w->twist, at_him ? 0.62f : w->sulk > 0 && !yell && !up ? -0.22f : 0.04f * sinf(t * 0.5f), 90, 13, dt);

    // --- where they look
    float hit_him = yell && w->style == 2 ? fmaxf(0, sinf(t * 13)) : 0;
    spring(&w->duck, yell ? 0.45f + 0.5f * hit_him : 0, 160, 16, dt);
    spring(&w->yaw[0], look + 0.05f * sinf(t * 0.9f) - 0.25f * w->duck.v, 70, 13, dt);
    spring(&w->nod[0], 0.03f + 0.30f * w->duck.v + 0.4f * toss, 120, 14, dt);
    spring(&w->tip[0], ay * 0.006f - 0.28f * w->duck.v, 90, 12, dt);
    float gaze, nod = 0;
    if (up) gaze = toss * 0.5f, nod = -0.4f;
    else if (yell) gaze = w->style == 3 ? 0.35f * sinf(t * 7) : 0.62f + 0.05f * s, nod = w->style == 3 ? 0.55f : -0.05f + 0.13f * s;
    else if (w->sulk > 0) gaze = -0.85f + 0.10f * (sinf(t * 1.7f) > 0.9f) * sinf(t * 16), nod = -0.16f;
    else {
        float wander = sinf(t * 0.37f) + sinf(t * 0.61f + 2);           // the view, him, the road
        gaze = wander > 1.0f ? 0.85f : wander < -0.8f ? -0.8f : look * 0.8f;
        nod = -0.20f * w->cheer + 0.02f * sinf(t * 1.3f);
    }
    if (!yell && !up && w->talk > 0.05f) gaze += (0.7f - gaze) * 0.7f * w->talk, nod += 0.10f * w->talk * sinf(t * 15);
    spring(&w->yaw[1], gaze, 90, 14, dt);
    spring(&w->nod[1], nod, 130, 14, dt);
    spring(&w->tip[1], ay * 0.007f + (w->style == 1 && yell ? 0.12f * s : 0) + 0.10f * w->cheer * sinf(t * 6), 90, 12, dt);

    // --- bodies and heads
    Turn body[2], head[2];
    V3 neck[2], hips[2];
    for (int i = 0; i < 2; i++) {
        Turn a = about_z(i ? w->twist.v : 0), b = about_y(clampf(w->side[i].v, -0.5f, 0.5f)), l = about_x(clampf(w->back[i].v, -0.45f, 0.42f)), ab = turns(&a, &b);
        body[i] = turns(&ab, &l);
        V3 hip = add(HIP[i], v3(0, 0, -0.03f * (i ? 0 : w->duck.v)));
        if (w->hop > 0) {                    // the new driver goes over the top, the other one slides through below
            float u = smooth(0, 1, 1 - w->hop), over = sinf(PI * u);
            hip.x = mixf(HIP[!i].x, HIP[i].x, u); hip.y += (i ? -0.10f : 0.06f) * over; hip.z += (i ? 0.05f : 0.62f) * over;
        }
        hips[i] = hip;
        neck[i] = add(hip, mul(turn(&body[i], v3(0, -0.014f, 0.512f)), BIG));
        a = about_z(clampf(w->yaw[i].v, -1.25f, 1.25f) + (i ? w->twist.v * 0.8f : 0)); b = about_x(-clampf(w->nod[i].v, -0.7f, 0.8f)); l = about_y(clampf(w->tip[i].v + w->side[i].v * 0.3f, -0.5f, 0.5f));
        ab = turns(&a, &l);
        head[i] = turns(&ab, &b);
        w->part[i] = (CrewPart){i != w->she ? HER : HIM, sized(body[i], BIG), hip};
        w->part[2 + i] = (CrewPart){i != w->she ? HER_HEAD : HIM_HEAD, sized(head[i], HEAD), neck[i]};
    }

    // --- the driver's hands: at the wheel, one to the lever when the gear changes
    float rim = clampf(-c->steer * 3.0f, -1.5f, 1.5f);
    Turn tilt = about_x(-0.42f), spin = about_y(rim), wheel = turns(&tilt, &spin);
    w->part[12] = (CrewPart){WHEEL_S, wheel, WHEEL};
    V3 want[4], back[4];
    for (int k = 0; k < 2; k++) {
        float a = (k ? 1.05f : -1.05f) + rim * 0.75f;
        want[k] = add(WHEEL, turn(&tilt, v3(0.180f * sinf(a), -0.035f, 0.180f * cosf(a))));
        back[k] = turn(&tilt, v3(sinf(a), -0.6f, cosf(a)));
    }
    if (w->shift > 0.05f && !up) want[1] = v3(-0.02f, 0.46f, 0.74f), back[1] = v3(0, 0, 1);
    if (up) want[0] = add(want[0], v3(0, -0.1f, 0.1f * toss));

    // --- the passenger's
    float q = sinf(t * 7.3f), wave = w->cheer;
    int point = 0;
    V3 up_ = v3(0, 0.3f, 1), out = v3(0, 1, 0.15f);
    want[2] = v3(0.31f, 0.34f, 0.70f); back[2] = up_;                    // in the lap
    want[3] = v3(0.86f, 0.24f, 1.005f); back[3] = up_;                   // on the door
    if (up) {
        want[2] = v3(0.10f + 0.12f * toss, 0.15f + 0.2f * sinf(t * 17), 1.62f); want[3] = v3(0.72f + 0.12f * sinf(t * 23), 0.10f - 0.2f * toss, 1.60f);
        back[2] = back[3] = out;
    } else if (yell) {
        if (w->style == 0) {                                             // a finger under his nose
            point = 1;
            want[2] = v3(-0.06f, 0.20f + 0.03f * s, 1.20f + 0.055f * s); back[2] = v3(0.2f, 0.5f, 1);
            want[3] = v3(0.76f, 0.02f, 0.74f); back[3] = v3(1, 0, 0.3f);
        } else if (w->style == 1) {                                      // what are you doing?!
            want[2] = v3(0.00f, 0.36f, 1.22f + 0.07f * s); want[3] = v3(0.66f, 0.42f, 1.24f + 0.07f * s);
            back[2] = back[3] = v3(0, 0.5f, -1);
        } else if (w->style == 2) {                                      // slaps on the shoulder
            want[2] = v3(-0.13f - 0.09f * hit_him, -0.02f, 1.36f - 0.26f * hit_him); back[2] = v3(0.3f, 0, 1);
            want[3] = v3(0.62f, 0.34f, 1.10f); back[3] = v3(1, 0.3f, 0.2f);
        } else {                                                         // a hand over the eyes
            want[2] = add(neck[1], turn(&head[1], v3(-0.02f, 0.165f, 0.19f))); back[2] = turn(&head[1], v3(0, 1, 0.2f));
        }
    } else if (w->sulk > 0) {                                            // arms crossed
        want[2] = add(HIP[1], turn(&body[1], v3(0.13f, 0.215f, 0.30f))); want[3] = add(HIP[1], turn(&body[1], v3(-0.13f, 0.190f, 0.34f)));
        back[2] = back[3] = v3(0, 1, 0.4f);
    } else if (wave > 0.02f) {                                           // hands up!
        want[2] = mix3(want[2], v3(0.13f + 0.07f * q, 0.02f, 1.68f), wave); want[3] = mix3(want[3], v3(0.68f + 0.07f * q, 0.0f, 1.69f), wave);
        back[2] = back[3] = mix3(up_, out, wave);
    } else if (v > 25 && sinf(t * 0.23f) > 0.3f) {                       // a hand in the wind
        want[3] = v3(1.03f, 0.10f, 1.16f + 0.05f * sinf(t * 2.2f)); back[3] = v3(0.2f * sinf(t * 2.2f + 1), -0.3f * cosf(t * 2.2f), 1);
    }
    for (int k = 0; k < 4; k++) {
        float g = w->ready ? 1 - expf(-dt * (k < 2 ? 22 : yell || up ? 20 : 9)) : 1;
        w->hand[k] = mix3(w->hand[k], want[k], g); w->palm[k] = norm(mix3(w->palm[k], norm(back[k]), g));
    }
    for (int k = 0; k < 4; k++) {
        int seat = k > 1, her = seat != w->she, right = k & 1;
        V3 sh = add(hips[seat], mul(turn(&body[seat], v3((right ? 1 : -1) * (her ? 0.152f : 0.182f), -0.012f, 0.448f)), BIG));
        V3 pole = v3((right ? 0.55f : -0.55f), -0.25f, w->hand[k].z > 1.35f ? -0.2f : -1);
        arm(&w->part[4 + 2 * k], &w->part[5 + 2 * k], her ? HER_UPPER : HIM_UPPER, her ? (point && !right ? HER_POINT : HER_FORE) : HIM_FORE, sh, w->hand[k], pole, w->palm[k], !right);
    }

    // --- and their hair; down is not always down
    V3 down = v3(0, 0, -1);
    if (up) {
        Turn f = about_y(c->flip), n = about_x(-c->flop), m = turns(&f, &n);
        down = unturn(&m, down);
    }
    if (!w->ready)
        for (int i = 0; i < LOCKS; i++) {
            Lock *k = &w->lock[i];
            int h = (i >= LOCKS_HER) == w->she;
            for (int l = 0; l <= LINKS; l++) k->p[l] = add(add(neck[h], turn(&head[h], k->root)), mul(turn(&head[h], k->dir), k->link * l));
        }
    hair(w, c, head, neck, down, dt);
    w->ready = 1;
}
