// The cat's body: its bones, how they lie when it sits, walks or leaps, and
// the skin that is bent over them. What it has in mind is in cat.c.
#include "game.h"
#include "scene.h"
#include "cat_bones.h"

static const Vtx *kv;
static const uint32_t *ki;
static const uint8_t (*ks)[2];                               // the second bone, and the first one's share
static int kn, kni, ib, set_coat, set_plain, skin_v, skin_i;    // the skin comes first, then eyes, collar, whiskers

void cat_load(void) {
    kv = pak_find("kitty", &kn, &kni, NULL, NULL);
    ki = (const uint32_t *)(kv + kn);
    ks = pak_find("kitty_skin", NULL, NULL, NULL, NULL);
    ib = r_vbuf(ki, (size_t)kni * 4);
    const uint32_t *pt = pak_find("kitty_parts", NULL, NULL, NULL, NULL);
    skin_v = pt[0]; skin_i = pt[1];
    uint8_t w[4 * 4 * 4], f[4 * 4 * 4];
    for (int i = 0; i < 16; i++) { memset(w + i * 4, 255, 4); f[i * 4] = f[i * 4 + 1] = 128; f[i * 4 + 2] = 255; f[i * 4 + 3] = 0; }
    set_coat = r_set(r_tex("kitty_c"), -1, -1, -1);
    set_plain = r_set(r_tex_new(4, 4, 1, w, 1), r_tex_new(4, 4, 1, f, 1), r_tex("env"), -1);
}

static v3 B3(const float f[3]) { return V(f[0], f[1], f[2]); }
static m4 frame(v3 a, v3 b, v3 up) {                         // z from a to b
    v3 z = norm(sub(b, a)), x = norm(cross(up, z));
    return m4basis(x, cross(z, x), z, a);
}
static m4 limb(v3 a, v3 b) {                                 // the same for a leg, which swings about the line from side to side
    v3 z = norm(sub(b, a)), x = norm(sub(V(1, 0, 0), mul(z, z.x)));
    return m4basis(x, cross(z, x), z, a);
}
static m4 unframe(const m4 *f) {                             // the way back, for a frame without scale
    const float *m = f->m;
    v3 t = V(m[12], m[13], m[14]), x = V(m[0], m[1], m[2]), y = V(m[4], m[5], m[6]), z = V(m[8], m[9], m[10]);
    return m4basis(V(x.x, y.x, z.x), V(x.y, y.y, z.y), V(x.z, y.z, z.z), V(-dot(t, x), -dot(t, y), -dot(t, z)));
}
// two links from a to c: where the joint is, bent towards the pole
static v3 joint(v3 a, v3 c, float l1, float l2, v3 pole) {
    v3 d = sub(c, a);
    float D = clampf(len(d), fabsf(l1 - l2) + .001f, l1 + l2 - .0005f);
    v3 x = norm(d), y = norm(sub(pole, mul(x, dot(pole, x))));
    float u = (l1 * l1 - l2 * l2 + D * D) / (2 * D), h = sqrtf(maxf(l1 * l1 - u * u, 0));
    return add(a, add(mul(x, u), mul(y, h)));
}

// how a step is timed: the share of it a paw is on the ground, and how far it goes meanwhile
static void step_of(float mv, float *duty, float *A) {
    float tr = smooth(.30f, .55f, mv), gal = smooth(.75f, 1.1f, mv);
    *duty = lerpf(lerpf(.64f, .52f, tr), .36f, gal);
    *A = lerpf(lerpf(.160f, .215f, tr), .30f, gal);
}
float cat_rate(float mv, float speed, float scale) {
    float duty, A;
    step_of(mv, &duty, &A);
    return minf(speed * duty / (A * scale), 2.9f);           // (faster her legs would only flicker)
}

// The coat lags behind the body and swings after it: one spring for each bone.
// Out comes how far the hairs' ends are from where they would lie, in hair lengths.
static void swing(const m4 *M, float t, v3 *out) {
    static v3 was[CB_N], S_[CB_N], Sv[CB_N];
    static float last = -9;
    float dt = t - last;
    last = t;
    for (int i = 0; i < CB_N; i++) {
        v3 p = m4p(&M[i], mul(add(B3(CAT_BIND[i][0]), B3(CAT_BIND[i][1])), .5f));
        out[i] = V(0, 0, 0);
        if (dt <= 0 || dt > .2f || len(sub(p, was[i])) > .6f) { was[i] = S_[i] = p; Sv[i] = V(0, 0, 0); continue; }
        int n = 1 + (int)(dt / .012f);
        float h = dt / n;
        v3 v = mul(sub(p, was[i]), 1 / dt);
        for (int k = 1; k <= n; k++) {
            v3 at = lerp3(was[i], p, (float)k / n);
            Sv[i] = mad(Sv[i], add(mul(sub(at, S_[i]), 150), mul(sub(mul(v, .88f), Sv[i]), 7.5f)), h);
            S_[i] = mad(S_[i], Sv[i], h);
        }
        was[i] = p;
        v3 o = mul(sub(S_[i], p), 1 / .022f);
        out[i] = mul(o, 1 / (1 + len(o)));
    }
}

void cat_draw(const CatPose *q, v3 at_, float yaw, float scale) {
    static m4 inv[CB_N];
    static float L[CB_N];
    static int ready;
    if (!ready) {
        ready = 1;
        for (int i = 0; i < CB_N; i++) {
            v3 a = B3(CAT_BIND[i][0]), b = B3(CAT_BIND[i][1]);
            m4 f = i >= CB_FUR && i <= CB_HPL ? limb(a, b) : frame(a, b, V(0, 1, 0));
            inv[i] = unframe(&f);
            L[i] = len(sub(B3(CAT_BIND[i][1]), B3(CAT_BIND[i][0])));
        }
    }
    m4 po[CB_N];
    float s = q->sit, t = q->t, mv = q->move, br = sinf(t * 2.2f) * .0025f * (1 - .5f * mv);
    m4 base = m4mul(m4trans(at_), m4mul(m4roty(yaw), m4mul(m4rotx(-q->pitch), m4scale(scale))));
    static float last = -9;
    float dt = clampf(t - last, 0, .1f);
    int fresh = t < last || t - last > .2f;
    last = t;
    // where every paw is on its way: z from before to behind, up while it swings, off while the heel lifts
    static const float walk[4] = {.75f, .25f, .50f, .0f}, trot[4] = {.5f, .0f, .0f, .5f}, run[4] = {.52f, .42f, .0f, .09f};      // front right, left; hind right, left
    float ph = q->gait - floorf(q->gait), gal = smooth(.75f, 1.1f, mv), tr_ = smooth(.30f, .55f, mv), go = minf(mv * 4, 1), duty, A;
    struct { float z, up, off, fold; } leg[4];
    step_of(mv, &duty, &A);
    A *= go;
    for (int k = 0; k < 4; k++) {
        float p = q->gait + lerpf(lerpf(walk[k], trot[k], tr_), run[k], gal);
        p -= floorf(p);
        if (p < duty) {
            leg[k].z = .5f - p / duty; leg[k].up = leg[k].fold = 0;
            leg[k].off = smooth(.62f, 1, p / duty);
        } else {                                             // forward again, without a jerk at either end
            float u = (p - duty) / (1 - duty), m = maxf(-(1 - duty) / duty, -1.1f), u2 = u * u, u3 = u2 * u;
            leg[k].z = -.5f * (2 * u3 - 3 * u2 + 1) + .5f * (3 * u2 - 2 * u3) + m * (u3 - 2 * u2 + u) + m * (u3 - u2);
            float b = sinf(3.1416f * powf(u, .85f));
            leg[k].up = b * sqrtf(maxf(b, 0));
            b = sinf(3.1416f * powf(u, .62f));               // the paw hangs at first, and reaches out before it comes down
            leg[k].fold = b * b;
            leg[k].off = 1 - smooth(0, .40f, u);
        }
        leg[k].up *= go; leg[k].off *= go; leg[k].fold *= go;
    }
    // the trunk: lying level, or upright when it sits; it swings from side to side with the
    // steps, bends into a turn, and a run stretches and gathers it
    float w6 = 6.2832f, st = 1 - s, fl = cosf((ph - .45f) * w6) * gal, rear = cosf((ph - .86f) * w6) * gal;
    float bob = (.008f * sinf(ph * 2 * w6) * (1 - gal) + .024f * cosf((ph - .42f) * w6) * gal) * minf(mv * 2, 1);
    float hz = (leg[2].z - leg[3].z) * go * (1 - .5f * gal), cz = (leg[0].z - leg[1].z) * go * (1 - .5f * gal), hu = leg[2].up - leg[3].up, cu = leg[0].up - leg[1].up;
    float bd = q->bend, idle = (1 - go) * (sinf(t * .61f) + .6f * sinf(t * .37f + 1)) * .02f;
    float y0 = (-.13f * hz - .50f * bd) * st + idle * .5f, y1 = (-.13f * cz + .50f * bd) * st - idle;      // which way hips and chest point
    float r0 = (.10f * hu + .22f * bd) * st + idle, r1 = (.09f * cu + .22f * bd) * st - idle * .5f;        // ... and lean
    v3 h0 = lerp3(V((-.008f * hu + .5f * L[CB_HIPS] * .13f * hz) , .262f + bob - .030f * q->low - .10f * q->lean, -.150f), V(0, .077f, -.100f), s);
    float a0 = lerpf(.046f + .21f * fl + .09f * rear + q->lean + .30f * q->leap, .80f, s), a1 = lerpf(.121f - .27f * fl + .09f * rear + q->lean + .30f * q->leap - .12f * q->low, .86f, s) + br;
    v3 mid = add(h0, mul(V(sinf(y0) * cosf(a0), sinf(a0), cosf(y0) * cosf(a0)), L[CB_HIPS])), ch = add(mid, mul(V(sinf(y1) * cosf(a1), sinf(a1), cosf(y1) * cosf(a1)), L[CB_CHEST]));
    float na = lerpf(.745f - .25f * mv * (1 - gal) - .45f * gal - .35f * q->low, 1.10f, s) + q->nod * .25f + .05f * sinf(ph * 2 * w6 + 1.2f) * go * (1 - gal) - .10f * rear, ny = q->turn * .45f + .45f * bd + idle;
    v3 nk = add(ch, mul(V(sinf(ny) * cosf(na), sinf(na), cosf(ny) * cosf(na)), L[CB_NECK]));
    float hp = q->nod - .03f * sinf(ph * 2 * w6 + .5f) * go * (1 - gal), hy = q->turn + .75f * bd + idle * 1.5f;
    v3 hd = add(nk, mul(V(sinf(hy) * cosf(hp), sinf(hp) + .07f, cosf(hy) * cosf(hp)), L[CB_HEAD]));
    po[CB_HIPS] = frame(h0, mid, V(sinf(r0), cosf(r0), 0));
    po[CB_CHEST] = frame(mid, ch, V(sinf(r1), cosf(r1), 0));
    po[CB_NECK] = frame(ch, nk, V(sinf(r1 * .5f), 1, 0));
    po[CB_HEAD] = frame(nk, hd, norm(V(sinf(q->tilt) * cosf(hy), cosf(q->tilt), -sinf(q->tilt) * sinf(hy))));
    for (int k = 0; k < 2; k++) {                            // the lids, each on the line from corner to corner
        m4 h = m4mul(po[CB_HEAD], inv[CB_HEAD]);
        v3 c = m4p(&h, B3(CAT_BIND[CB_LIDR + k][0])), up = V(-sinf(k ? -CAT_SLANT : CAT_SLANT), cosf(CAT_SLANT), 0), z = V(0, 0, 1);
        float a = q->lids * 1.48f;
        v3 f = add(mul(z, cosf(a)), mul(up, -sinf(a))), u = add(mul(up, cosf(a)), mul(z, sinf(a))), x = cross(up, z);
        po[CB_LIDR + k] = frame(c, add(c, m4d(&h, f)), m4d(&h, add(mul(x, x.y), mul(u, up.y))));
    }
    // tail: up like a flag when it is content, round its feet when it sits. That is
    // where it would like to be; each piece has its weight, and swings after the one before.
    {
        static v3 X[6], W[6];                                // in the world
        v3 a = m4p(&po[CB_HIPS], V(0, .010f, -.035f)), want[5];
        for (int i = 0; i < 5; i++) {
            float sw = sinf(t * (1.5f + 1.6f * q->wag) - i * .75f) * (.08f + .20f * q->wag + .07f * i) * (1 - .5f * gal) - bd * (.25f + .12f * i) - .10f * hz;
            float el = lerpf(lerpf(.25f, 1.22f, q->tail) + i * lerpf(.10f, -.03f, q->tail), .05f + .05f * i, gal) + .16f * sinf(ph * (gal > .5f ? 1 : 2) * w6 - i * .8f) * go;
            v3 d = V(sinf(sw) * cosf(el), sinf(el), -cosf(el) * cosf(sw));
            static const float ca[5] = {.55f, 1.15f, 1.80f, 2.35f, 2.75f};
            float w = ca[i] + .05f * sinf(t * 1.1f);
            v3 e = V(sinf(w), i == 0 ? -.55f : i == 1 ? -.18f : i == 4 ? .10f * (1 + sinf(t * 1.9f)) * (1 + q->wag) : 0, -cosf(w));
            want[i] = norm(lerp3(d, e, s));
        }
        v3 root = m4p(&base, a);
        if (fresh || len(sub(root, X[0])) > .6f) {
            X[0] = root;
            for (int i = 0; i < 5; i++) { X[i + 1] = add(X[i], mul(m4d(&base, want[i]), L[CB_TAIL0 + i])); W[i + 1] = V(0, 0, 0); }
            W[0] = V(0, 0, 0);
        } else if (dt > 0) {
            int n = 1 + (int)(dt / .008f);
            float h = dt / n;
            v3 from = X[0], v = mul(sub(root, from), 1 / dt);
            W[0] = lerp3(W[0], v, 1 - expf(-dt * 25));
            for (int k = 1; k <= n; k++) {
                X[0] = lerp3(from, root, (float)k / n);
                for (int i = 0; i < 5; i++) {
                    static const float K[5] = {560, 340, 220, 155, 115}, D[5] = {24, 16, 11.5f, 9, 7.5f};
                    float l = L[CB_TAIL0 + i] * scale;
                    v3 to = add(X[i], mul(norm(m4d(&base, want[i])), l)), o = X[i + 1];
                    W[i + 1] = mad(W[i + 1], add(mul(sub(to, o), K[i]), mul(sub(lerp3(W[0], W[i], .6f), W[i + 1]), D[i])), h);
                    v3 x = mad(o, W[i + 1], h);
                    v3 dn = norm(sub(x, X[i])), dp = i ? norm(sub(X[i], X[i - 1])) : norm(m4d(&base, want[0]));
                    float c = dot(dn, dp), lim = lerpf(i ? .42f : .55f, .85f, s);      // it bends like a tail, it does not fold
                    if (c < cosf(lim)) dn = add(mul(dp, cosf(lim)), mul(norm(sub(dn, mul(dp, c))), sinf(lim)));
                    x = add(X[i], mul(dn, l));
                    if (x.y < at_.y + .017f * scale) x.y = at_.y + .017f * scale;
                    v3 rel = sub(mul(sub(x, o), 1 / h), W[0]);       // (no faster than a tail can whip)
                    float q_ = len(rel), most = .35f + .28f * i;
                    W[i + 1] = add(W[0], q_ > most ? mul(rel, most / q_) : rel);
                    X[i + 1] = x;
                }
            }
        }
        // back to where the bones are counted from
        m4 un = m4mul(m4rotx(q->pitch), m4roty(-yaw));
        v3 x = mul(m4d(&po[CB_HIPS], V(1, 0, 0)), -1);
        for (int i = 0; i < 5; i++) {
            v3 d = norm(m4d(&un, sub(X[i + 1], X[i]))), b = add(a, mul(d, L[CB_TAIL0 + i])), z = d;
            x = norm(sub(x, mul(z, dot(x, z))));             // carried along, so it never twists
            po[CB_TAIL0 + i] = m4basis(x, cross(z, x), z, a);
            a = b;
        }
    }
    // the legs
    for (int k = 0; k < 4; k++) {
        int hind = k >= 2, sd = k & 1 ? -1 : 1, b0 = (hind ? CB_HUR : CB_FUR) + (k & 1) * 3, tb = hind ? CB_HIPS : CB_CHEST;
        m4 im = inv[tb];
        v3 root = m4p(&im, B3(CAT_BIND[b0][0]));
        float z = leg[k].z * A, up = leg[k].up, off = leg[k].off, fo = leg[k].fold;
        if (!hind) root = add(root, V(0, (.007f * go - .012f * up) * st, .16f * z * st));     // the shoulder blade slides along
        root = m4p(&po[tb], root);
        v3 an = B3(CAT_BIND[b0 + 2][0]), toe = B3(CAT_BIND[b0 + 2][1]);
        float li = up * lerpf(.036f, .070f, gal), in = -sd * .012f * go * (1 - gal);          // (a cat sets its paws near one line)
        if (!hind) {
            v3 o = lerp3(V(in, li, z), V(-sd * .009f, 0, -.022f), s);
            an = add(an, o); toe = add(toe, o);
            an.y += .014f * off * st; an.z += .006f * off * st;
            toe.y -= fo * .034f * st; toe.z -= fo * .026f * st;
            if (q->paw > 0 && k == 0) { v3 l = V(.0f, .13f + .025f * sinf(t * 11), .075f + .02f * cosf(t * 11)); an = add(an, mul(l, q->paw)); toe = add(toe, mul(add(l, V(0, .02f, 0)), q->paw)); }
            if (q->leap > 0) { v3 l = V(0, .05f, .10f); an = add(an, mul(l, q->leap)); toe = add(toe, mul(l, q->leap)); }
        } else {
            v3 o = V(in, li, z);
            o.y += .020f * off; an = add(an, V(0, 0, .010f * off * st));
            an = lerp3(add(an, o), V(sd * .056f, .020f, -.062f), s); o.y -= .020f * off; toe = lerp3(add(toe, o), V(sd * .060f, .013f, .004f), s);
            toe.y -= fo * .032f * st; toe.z -= fo * .018f * st;
            if (q->leap > 0) { v3 l = V(0, .02f, -.12f); an = add(an, mul(l, q->leap)); toe = add(toe, mul(l, q->leap * 1.1f)); }
        }
        v3 j = joint(root, an, L[b0], L[b0 + 1], hind ? V(sd * .25f, .25f, 1) : V(sd * .1f, 0, -1));
        v3 e = add(j, mul(norm(sub(an, j)), L[b0 + 1]));
        po[b0] = limb(root, j); po[b0 + 1] = limb(j, e); po[b0 + 2] = limb(e, add(e, sub(toe, an)));
    }
    m4 M[CB_N];
    for (int i = 0; i < CB_N; i++) M[i] = m4mul(base, m4mul(po[i], inv[i]));
    v3 sw_[CB_N];
    swing(M, t, sw_);
    int v0;
    Vtx *to = r_dynv(kn, &v0);
    static Vtx *o;                                           // (bent here, where it can be read again quickly)
    if (!o) o = malloc((size_t)kn * sizeof *o);
    if (!to) return;
    for (int i = 0; i < kn; i++) {
        const Vtx *v = &kv[i];
        m4 m = M[(uint8_t)v->n[3]];
        float w = ks[i][1] / 255.f;
        if (w < .995f) { const float *b = M[ks[i][0]].m; for (int k = 0; k < 15; k++) m.m[k] = m.m[k] * w + b[k] * (1 - w); }
        vtx_put(&o[i], v, &m);
        if (i < skin_v) {                                    // (its colour is in the picture: here is room)
            v3 a = lerp3(sw_[ks[i][0]], sw_[(uint8_t)v->n[3]], w);
            int a0_ = (uint8_t)v->n[3], a1_ = ks[i][0];
            float so = ((a0_ == CB_HIPS || a0_ == CB_CHEST) * w + (a1_ == CB_HIPS || a1_ == CB_CHEST) * (1 - w)) * smooth(.235f, .175f, v->p[1]) * .016f * scale;
            o[i].p[0] += a.x * so; o[i].p[1] += a.y * so; o[i].p[2] += a.z * so;     // her belly is soft
            o[i].c[0] = (uint8_t)(128 + 127 * a.x); o[i].c[1] = (uint8_t)(128 + 127 * a.y); o[i].c[2] = (uint8_t)(128 + 127 * a.z);
        }
    }
    memcpy(to, o, (size_t)kn * sizeof *o);
    v3 c = add(at_, V(0, .35f, 0));
    draw_flat(set_plain, c, .05f, ib, skin_i, kni - skin_i, v0);
    Push pu = {.m = {0, scale, 1}, .tint = {1, 1, 1, 1}};
    float rp[8] = {at_.x, at_.y, at_.z, .55f * smooth(.05f, .5f, mv), sinf(yaw), 0, cosf(yaw), q->gait * 12.566f};    // with each step a wave runs through it
    memcpy(pu.m + 4, rp, sizeof rp);
    light_flat(c, &pu);
    r_pipe(P_COAT); r_bind(set_coat); r_push(&pu);
    r_draw(-1, ib, 0, skin_i, v0);
    // the coat: what looks at you (or shows at the edge), as many layers as it is near
    static uint32_t *near_; static int room;
    if (!near_) near_ = malloc((size_t)skin_i * 4), room = skin_i;
    float dist = len(sub(c, g_cam.p));
    int n = 0, layers = (int)clampf(9.5f - dist * 1.3f, 0, 6);
    if (layers < 2) return;
    for (int i = 0; i + 2 < room; i += 3) {
        int see = 0;
        for (int k = 0; k < 3 && !see; k++) { const Vtx *v = &o[ki[i + k]]; see = dot(V(v->n[0], v->n[1], v->n[2]), sub(g_cam.p, V(v->p[0], v->p[1], v->p[2]))) > -12 * dist && v->lm[0] > .0009f; }
        if (see) { near_[n] = ki[i]; near_[n + 1] = ki[i + 1]; near_[n + 2] = ki[i + 2]; n += 3; }
    }
    layers = mini(layers, (TRI_FULL + 2000 - r_tris) / maxi(n / 3, 1));
    uint32_t first, *ix = r_dyni(n, &first);
    if (!ix || layers < 2) return;
    memcpy(ix, near_, (size_t)n * 4);
    r_pipe(P_FUR); r_bind(set_coat);
    for (int k = 1; k <= layers; k++) {
        pu.m[0] = (float)k / layers; pu.m[2] = .5f / layers;
        r_push(&pu);
        r_draw(-1, -1, first, n, v0);
    }
}
