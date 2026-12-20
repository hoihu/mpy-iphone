// Racer helpers for fbdev (included by fbdev.c): the two jobs of NEON DRIVE
// (app/game_neon.py) that are too slow as Python loops on the phone.
//
//   fb.road(curve, ys, zones, pal, flags, proj, pos, cam_x, cam_y, fogk, k)
//       projects and paints the road, front to back, with hidden-surface
//       clipping by hills; writes (scale, centre x, y, clip y) of every
//       segment drawn into proj for the sprites. Returns the top row of the
//       ground it painted: above it, up to the horizon, is open sky or haze.
//   fb.precip(state, kind, dt, speed, wind, cx, cy, count, color, alpha)
//       moves and draws rain (kind 0) or snow (kind 1).

#define FOG 16
#define PAL_N 144
#define TRACKS 0x100

// k: segment length, road half width, camera depth, pixels per unit at
// depth 1, horizon y, segments per rumble stripe, segments drawn, lane mark
// and rumble widths (of the half width)
enum { K_SEG, K_RW, K_DEPTH, K_PS, K_HY, K_RUMBLE, K_DRAW, K_LANE, K_RUMW, K_N };

static float *float_array(mp_obj_t o, size_t *n, int writable) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(o, &b, writable ? MP_BUFFER_RW : MP_BUFFER_READ);
    if (b.typecode != 'f') {
        mp_raise_TypeError(MP_ERROR_TEXT("expected array('f')"));
    }
    *n = b.len / sizeof(float);
    return (float *)b.buf;
}

static inline void fill_quad(fbdev_obj_t *s, float ax, float ay, float bx, float by,
    float cx, float cy, float dx, float dy, mp_int_t rgb) {
    uint32_t px = pack(s, rgb);
    fill_tri(s, ax, ay, bx, by, cx, cy, px, rgb, 255);
    fill_tri(s, ax, ay, cx, cy, dx, dy, px, rgb, 255);
}

// pal: array('I'), 144 colours per zone: ground stripes 0 and 1, road
// stripes 0 and 1, rumble stripes 0 and 1, lane marks, grid, tyre tracks;
// each 16 steps of fog. flags: bit z set when zone z has grid lines beside
// the road; TRACKS set: two tyre tracks down every lane (snow, rain).
static mp_obj_t fbdev_road(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    size_t n_seg, n_ys, n_proj, n_k;
    const float *curve = float_array(args[1], &n_seg, 0);
    const float *ys = float_array(args[2], &n_ys, 0);
    mp_buffer_info_t zb, pb;
    mp_get_buffer_raise(args[3], &zb, MP_BUFFER_READ);
    mp_get_buffer_raise(args[4], &pb, MP_BUFFER_READ);
    if (pb.typecode != 'I' && pb.typecode != 'L') {
        mp_raise_TypeError(MP_ERROR_TEXT("pal: expected array('I')"));
    }
    const uint8_t *zones = zb.buf;
    const uint32_t *pal = pb.buf;
    size_t n_pal = pb.len / 4;
    int flags = mp_obj_get_int(args[5]);
    float *proj = float_array(args[6], &n_proj, 1);
    float pos = argf(args[7]), cam_x = argf(args[8]), cam_y = argf(args[9]);
    float fogk = argf(args[10]);
    const float *k = float_array(args[11], &n_k, 0);
    if (n_k < K_N || n_ys < n_seg + 1 || zb.len < n_seg || n_seg == 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("road: bad arrays"));
    }
    const float SEG = k[K_SEG], RW = k[K_RW], DEPTH = k[K_DEPTH], PS = k[K_PS], HY = k[K_HY];
    const int RUMBLE = (int)k[K_RUMBLE];
    int draw = (int)k[K_DRAW];
    if ((size_t)draw * 4 > n_proj) draw = (int)(n_proj / 4);
    const float lane_w = k[K_LANE], rum_w = k[K_RUMW];
    const float cx0 = s->width * 0.5f;

    int base = (int)floorf(pos / SEG);
    float pct = (pos - base * SEG) / SEG;
    float x = 0.0f, dx = -(curve[base % n_seg] * pct);
    float maxy = (float)s->height;
    int have_grid = 0;
    float pgx[4] = {0, 0, 0, 0}, pgy = 0;
    for (int n = 0; n < draw; n++) {
        int i = base + n;
        int si = i % (int)n_seg;
        float z1 = i * SEG - pos, z2 = z1 + SEG;
        if (z1 <= 1) z1 = 1;
        float s1 = DEPTH / z1, s2 = DEPTH / z2;
        float x1 = cx0 + s1 * (x - cam_x) * PS;
        float y1 = HY - s1 * (ys[si] - cam_y) * PS;
        float w1 = s1 * RW * PS;
        float x2 = cx0 + s2 * (x + dx - cam_x) * PS;
        float y2 = HY - s2 * (ys[si + 1] - cam_y) * PS;
        float w2 = s2 * RW * PS;
        x += dx;
        dx += curve[si];
        proj[n * 4] = s1;
        proj[n * 4 + 1] = x1;
        proj[n * 4 + 2] = y1;
        proj[n * 4 + 3] = maxy;
        if (y2 >= maxy || y1 <= y2) {
            have_grid = 0;           // hidden: grid lines must not bridge it
            continue;
        }
        // the part nearer than the hill in front is hidden: cut it back
        if (y1 > maxy) {
            float c = (maxy - y2) / (y1 - y2);
            x1 = x2 + (x1 - x2) * c;
            w1 = w2 + (w1 - w2) * c;
            y1 = maxy;
        }
        int f = (int)(n * FOG * fogk / draw);
        if (f > FOG - 1) f = FOG - 1;
        int alt = (i / RUMBLE) % 2;
        size_t zo = (size_t)zones[si] * PAL_N;
        if (zo + PAL_N > n_pal) zo = 0;
        const uint32_t *P = pal + zo;
        int yt = (int)ceilf(y2 - 0.5f), yb = (int)ceilf(y1 - 0.5f);
        int grid = (flags >> zones[si]) & 1;
        if (yb > yt) {
            fill_rect(s, 0, yt, s->width, yb - yt, pack(s, P[alt * 16 + f]));
            if (grid && alt && (i / RUMBLE) % 4 == 1) {
                fill_rect(s, 0, yt, s->width, yb - yt < 2 ? yb - yt : 2, pack(s, P[112 + f]));
            }
        }
        float r1 = w1 * rum_w, r2 = w2 * rum_w;
        mp_int_t rc = P[64 + alt * 16 + f];
        fill_quad(s, x1 - w1 - r1, y1, x1 - w1, y1, x2 - w2, y2, x2 - w2 - r2, y2, rc);
        fill_quad(s, x1 + w1, y1, x1 + w1 + r1, y1, x2 + w2 + r2, y2, x2 + w2, y2, rc);
        fill_quad(s, x1 - w1, y1, x1 + w1, y1, x2 + w2, y2, x2 - w2, y2, P[32 + alt * 16 + f]);
        if (flags & TRACKS) {
            // where the wheels of the traffic run: two tracks per lane
            static const float TX[6] = {-0.836f, -0.496f, -0.17f, 0.17f, 0.496f, 0.836f};
            float t1 = w1 * 0.05f, t2 = w2 * 0.05f;
            mp_int_t tc = P[128 + f];
            for (int m = 0; m < 6; m++) {
                float c1 = x1 + w1 * TX[m], c2 = x2 + w2 * TX[m];
                fill_quad(s, c1 - t1, y1, c1 + t1, y1, c2 + t2, y2, c2 - t2, y2, tc);
            }
        }
        if (alt) {
            float l1 = w1 * lane_w, l2 = w2 * lane_w;
            mp_int_t lc = P[96 + f];
            for (int m = -1; m <= 1; m += 2) {
                float c1 = x1 + w1 * 2 * 0.333f * m, c2 = x2 + w2 * 2 * 0.333f * m;
                fill_quad(s, c1 - l1, y1, c1 + l1, y1, c2 + l2, y2, c2 - l2, y2, lc);
            }
        }
        // neon grid lines beside the road (the city), every few segments
        if (grid && i % 4 == 0) {
            static const float GX[4] = {-5.0f, -2.8f, 2.8f, 5.0f};
            float gx[4];
            for (int m = 0; m < 4; m++) gx[m] = x1 + w1 * GX[m];
            if (have_grid) {
                mp_int_t gc = P[112 + f];
                float wd = 3.5f * s1 * 900;
                if (wd < 1.0f) wd = 1.0f;
                for (int m = 0; m < 4; m++) {
                    draw_line(s, pgx[m], pgy, gx[m], y1, pack(s, gc), gc, wd, 255);
                }
            }
            for (int m = 0; m < 4; m++) pgx[m] = gx[m];
            pgy = y1;
            have_grid = 1;
        } else if (!grid) {
            have_grid = 0;
        }
        maxy = y2;
    }
    return mp_obj_new_int((int)ceilf(maxy - 0.5f));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_road_obj, 12, 12, fbdev_road);

static uint32_t precip_seed = 0x9E3779B9u;

static float frand(void) {
    uint32_t x = precip_seed;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    precip_seed = x;
    return (x >> 8) * (1.0f / 16777216.0f);
}

// state: array('f'), four floats per particle (x, y, depth 0..1, phase);
// depth 0 marks one not yet placed. Rain falls in streaks along its motion,
// snow drifts and sways; both fly out from the vanishing point (cx, cy) the
// faster you drive (speed 0..1), and the wind (px/s) blows them sideways.
// Only the first `count` particles are moved and drawn.
static mp_obj_t fbdev_precip(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    size_t n;
    float *st = float_array(args[1], &n, 1);
    int kind = mp_obj_get_int(args[2]);
    float dt = argf(args[3]), sp = argf(args[4]), wind = argf(args[5]);
    float cx = argf(args[6]), cy = argf(args[7]);
    int count = mp_obj_get_int(args[8]);
    mp_int_t rgb = mp_obj_get_int(args[9]);
    int alpha = opt_alpha(n_args, args, 10);
    uint32_t px = pack(s, rgb);
    float W = (float)s->width, H = (float)s->height;
    if (count > (int)(n / 4)) count = (int)(n / 4);
    for (int i = 0; i < count; i++) {
        float *p = st + i * 4;
        if (p[2] <= 0.0f || p[0] < -80 || p[0] > W + 80 || p[1] > H + 40 || p[1] < -400) {
            // a new one: from the top, or (at speed) out of the distance
            p[2] = 0.15f + 0.85f * frand();
            p[3] = frand() * 6.2832f;
            if (frand() < sp * 0.7f) {
                p[0] = cx + (frand() - 0.5f) * W * 0.9f;
                p[1] = cy - 320 + frand() * 360;
                p[2] *= 0.5f;
            } else {
                p[0] = (frand() * 1.2f - 0.1f) * W;
                p[1] = kind ? -10 - frand() * 200 : -frand() * H * 0.7f;
            }
        }
        float z = p[2];
        float rx = p[0] - cx, ry = p[1] - cy;
        float vx, vy;
        if (kind == 0) {
            float out = sp * 2.4f * z;
            vx = rx * out + wind * (0.5f + z);
            vy = (900 + 1300 * z) + ry * out;
        } else {
            float out = sp * 1.7f * z;
            p[3] += dt * (1.2f + z);
            vx = rx * out + wind * (0.4f + z) + sinf(p[3]) * 45 * (0.4f + z);
            vy = (50 + 140 * z) + ry * out;
            p[2] = z + dt * sp * 0.9f > 1.0f ? 1.0f : z + dt * sp * 0.9f;   // flying closer
        }
        p[0] += vx * dt;
        p[1] += vy * dt;
        int a = (int)(alpha * (0.35f + 0.65f * z));
        if (kind == 0) {
            float k = 0.024f;
            float lx = vx * k, ly = vy * k;
            float len = sqrtf(lx * lx + ly * ly);
            if (len > 150) {
                lx *= 150 / len;
                ly *= 150 / len;
            }
            draw_line(s, p[0], p[1], p[0] - lx, p[1] - ly, px, rgb, z > 0.7f ? 2.0f : 1.0f, a);
        } else {
            float r = 1.0f + 4.5f * z * z;
            float v2 = vx * vx + vy * vy;
            if (v2 > 250000.0f) {
                // fast and close: a streak, not a dot
                draw_line(s, p[0], p[1], p[0] - vx * 0.02f, p[1] - vy * 0.02f, px, rgb, r * 1.6f, a);
            } else {
                fill_disc(s, p[0], p[1], r, px, rgb, a);
            }
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_precip_obj, 11, 11, fbdev_precip);
