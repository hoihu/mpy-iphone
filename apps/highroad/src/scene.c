#include "scene.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "crew.h"
#include "gpu.h"
#include "shaders.h"

#define NEAR 0.35f
#define PI 3.14159265f
#define MAX_PLANTS 5000
#define PLANT_FAR 90.0f                     // metres: from here on trees are drawn from one picture
#define MAX_SOFT 700
#define MAX_MARK 900
#define PLANT_V 8
#define PLANT_I 18
#define DYN_SIZE (3 << 20)
#define INTRO 3.4f                          // seconds the camera takes to come round at the start
#define ROAD_CHUNK 32                       // samples of the track in one piece of road

typedef struct { float p[3]; int8_t n[4]; uint8_t c[4]; } VThing;
typedef struct { float p[3], t[2]; } VRoad;
typedef struct { uint16_t q[4]; int8_t n[4]; } VLand;
typedef struct { float p[3]; int8_t n[4]; } VWide;
typedef struct { float p[3]; int8_t n[4]; float t[2]; } VVerge;
typedef struct { float p[3]; uint16_t t[4]; uint8_t c[4]; } VPlant;
typedef struct { float p[3], t[2]; uint8_t c[4]; } VSoft;

typedef struct { float vp[16], eye[4], sun[4], sunc[4], skyc[4], fog[4], fogs[4], car[4], lamp[4]; } Frame;
typedef struct { float r[3][4], base[4], surf[4], more[4]; } CarPush;

typedef struct { int first, count; float z0, z1; int base; } Piece;
typedef struct { V3 p, v; float size, grow, life, age, rgb[3], a, spin; int kind; } Soft;      // kind 0 puff, 1 spark, 2 drop
typedef struct { V3 a, b; float k; int on; } Mark;

typedef struct { Buf v, i; int32_t part[20][3]; int parts; } Mesh;
typedef struct { V3 p, right, fwd, up; } Pose;

struct Scene {
    Gpu g;
    World *w;
    int sw, sh, vw, vh;                     // the picture before the lens: its size, and the part in use
    float scale, gpu_ms, sunfree;
    double last_done;
    VkRenderPass pass_scene, pass_post, pass_out;
    Target scene, glow, out[FRAMES];
    Img depth;
    VkSubresourceLayout out_at[FRAMES];
    void *out_p[FRAMES];
    Buf read[FRAMES];
    int direct;                             // the picture can be drawn straight into memory we read
    Img t_sky, t_env, t_soft, t_macro, t_light, t_wide, t_detail, t_relief, t_asph, t_asphn, t_foliage, t_shadow, t_waves, t_puff;
    VkDescriptorSet d_land, d_wide, d_road, d_sky, d_sea, d_plant, d_thing, d_car, d_shadow, d_puff, d_glow, d_lens;
    VkPipeline p_land, p_landfar, p_plantfar, p_verge, p_wide, p_road, p_sky, p_sea, p_plant, p_thing, p_car, p_shadow, p_soft, p_mark, p_glow, p_lens;
    Buf ubo[FRAMES], dyn[FRAMES];
    VkDescriptorSet d_frame[FRAMES];
    VkCommandBuffer cmd[FRAMES];
    VkFence fence[FRAMES];
    int busy[FRAMES], frame;
    size_t dyn_at;
    // meshes that stay
    Buf land_v, land_i[5], wide_v, wide_i, road_v, road_i, road_far_i, verge_v, verge_i, sky_v, sky_i, sea_v, sea_i, side_v, side_i, quad_i, plant_i;
    int land_n[5], wide_n, sky_n, sea_n, road_n, verge_n;
    Piece land[5][1024];
    float land_z0[1024], land_z1[1024];
    Piece wide[64];
    int n_road, n_side;
    int32_t *side_first;
    Mesh body[KINDS][3], wheel_l, wheel_r, wheel_t, crewm[CREW_MESHES];     // each vehicle near, in the middle distance, far away
    float *span;                            // metres its shadow's picture shows
    float *species;
    float (*hull)[4][2];                    // per species: four heights and how wide it is there (shares of the picture)
    float *plant_sun, *plant_sky, *tuft_sun, *tuft_sky;
    // the camera
    V3 eye, at, f, r, u;
    float yaw, tan_x, tan_y, fov, shake, orbit, exposure, sx, sy, sunvis;
    float plane[4][3];
    float zoom, intro, close, grade[8];           // seconds of the opening left; 1: the camera comes nearer; how the film is dyed
    Crew crew;
    // what moves
    Soft soft[MAX_SOFT];
    int soft_n;
    Mark mark[MAX_MARK];
    int mark_at;
    V3 last[4];
    int last_on[4];
    unsigned seed;
    double t;
    int tris, draws, plants, rest;          // rest: triangles of the last frame that were not traffic
    double cpu_ms, wait_ms;
};

static float rnd(Scene *s) {
    s->seed ^= s->seed << 13; s->seed ^= s->seed >> 17; s->seed ^= s->seed << 5;
    return (s->seed >> 8) * (1.0f / 16777216);
}
static float spread(Scene *s, float a) { return (rnd(s) * 2 - 1) * a; }
static uint8_t u8(float x) { return (uint8_t)(clampf(x, 0, 1) * 255 + 0.5f); }
static uint16_t u16(float x) { return (uint16_t)(clampf(x, 0, 1) * 65535 + 0.5f); }
static double now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec * 1e-6;
}

// ---------------------------------------------------------------- meshes

#define VB VK_BUFFER_USAGE_VERTEX_BUFFER_BIT
#define IB VK_BUFFER_USAGE_INDEX_BUFFER_BIT

static void snorm(int8_t *n, V3 v) {
    n[0] = (int8_t)(v.x * 127); n[1] = (int8_t)(v.y * 127); n[2] = (int8_t)(v.z * 127); n[3] = 0;
}

// The land's mesh stays below the road, whose own mesh lies on top; a coarse
// mesh cuts corners, so it has to stay lower and keep further away.
static void sink_road(const World *w, float *h, int step) {
    int n = (w->hn - 1) / step + 1;
    float cell = w->cell * step, reach = step <= 2 ? 24.0f : 8.4f + 0.75f * cell;
    for (int k = 0; k < w->n; k++) {
        const Track *t = &w->t[k];
        float c = cosf(t->head), s = sinf(t->head);
        int i0 = (int)((t->y - reach) / cell), i1 = (int)((t->y + reach) / cell) + 1;
        int j0 = (int)((t->x - reach) / cell), j1 = (int)((t->x + reach) / cell) + 1;
        for (int i = i0 < 0 ? 0 : i0; i <= i1 && i < n; i++)
            for (int j = j0 < 0 ? 0 : j0; j <= j1 && j < n; j++) {
                float dx = j * cell - t->x, dy = i * cell - t->y, a = dx * c + dy * s, o = -dx * s + dy * c;
                if (fabsf(a) > w->ds * 1.5f || fabsf(o) > reach) continue;
                float top = t->z + o * sinf(t->bank) - (step == 1 ? 0.40f : 0.45f + 0.35f * step), b = fabsf(o);
                if (b > 8.4f) {                           // under the slope beside it, which has a mesh of its own
                    if (step > 2) continue;
                    const float *z = w->bank[k][o < 0];
                    int q = 0;
                    while (q < BANKS - 2 && b > BANK_AT[q + 1]) q++;
                    top = mixf(z[q], z[q + 1], (b - BANK_AT[q]) / (BANK_AT[q + 1] - BANK_AT[q])) - 0.35f * step;
                }
                if (h[i * n + j] > top) h[i * n + j] = top;
            }
    }
}

static void build_land(Scene *s) {
    World *w = s->w;
    int total = 0;
    for (int l = 0; l < 5; l++) { int n = (32 >> l) + 1; total += 1024 * (n * n + 4 * n); }
    VLand *v = malloc(total * sizeof *v), *p = v;
    for (int l = 0; l < 5; l++) {
        int step = 1 << l, q = 32 >> l, n = q + 1, hn = (w->hn - 1) / step + 1;
        float *h = malloc(sizeof(float) * hn * hn);
        for (int i = 0; i < hn; i++)
            for (int j = 0; j < hn; j++) h[i * hn + j] = w->h[i * step * w->hn + j * step];
        sink_road(w, h, step);
        // triangles: the same for every square
        uint16_t *ix = malloc(sizeof(uint16_t) * 6 * (q * q + 4 * q)), *x = ix;
        for (int i = 0; i < q; i++)
            for (int j = 0; j < q; j++) {
                int a = i * n + j;
                uint16_t t[6] = {a, a + 1, a + n + 1, a, a + n + 1, a + n};
                memcpy(x, t, sizeof t); x += 6;
            }
        for (int e = 0; e < 4; e++)                              // skirts hide the seams
            for (int k = 0; k < q; k++) {
                int a = e == 0 ? k : e == 1 ? q * n + k : e == 2 ? k * n : k * n + q, b = a + (e < 2 ? 1 : n);
                int c = n * n + e * n + k;
                uint16_t t[6] = {a, b, c + 1, a, c + 1, c};
                memcpy(x, t, sizeof t); x += 6;
            }
        s->land_n[l] = x - ix;
        s->land_i[l] = gpu_buffer(&s->g, (x - ix) * 2, IB, ix);
        free(ix);
        for (int c = 0; c < 1024; c++) {
            int ci = c / 32 * q, cj = c % 32 * q;
            s->land[l][c].base = p - v;
            float z0 = 1e9f, z1 = -1e9f;
            for (int k = 0; k < n * n + 4 * n; k++, p++) {
                int i, j, skirt = k >= n * n;
                if (!skirt) i = k / n, j = k % n;
                else {
                    int e = (k - n * n) / n, m = (k - n * n) % n;
                    i = e == 0 ? 0 : e == 1 ? q : m;
                    j = e < 2 ? m : e == 2 ? 0 : q;
                }
                float z = h[(ci + i) * hn + cj + j];
                z0 = fminf(z0, z); z1 = fmaxf(z1, z);
                if (skirt) z -= 1.5f + 2.5f * l;
                p->q[0] = (uint16_t)(j * 65535 / q); p->q[1] = (uint16_t)(i * 65535 / q);
                p->q[2] = u16((z + 60) / 700); p->q[3] = 0;
                int gi = (ci + i) * step, gj = (cj + j) * step;
                int a = gj ? gj - 1 : 0, b = gj < w->hn - 1 ? gj + 1 : gj, d = gi ? gi - 1 : 0, u = gi < w->hn - 1 ? gi + 1 : gi;
                float dx = (w->h[gi * w->hn + b] - w->h[gi * w->hn + a]) / ((b - a) * w->cell);
                float dy = (w->h[u * w->hn + gj] - w->h[d * w->hn + gj]) / ((u - d) * w->cell);
                snorm(p->n, norm(v3(-dx, -dy, 1)));
            }
            if (l == 0) s->land_z0[c] = z0 - 6, s->land_z1[c] = z1;
        }
        free(h);
    }
    s->land_v = gpu_buffer(&s->g, total * sizeof *v, VB, v);
    free(v);

    // the land beyond the map, twice as coarse as it was made
    int n = (w->wn - 1) / 2 + 1, q = n - 1;
    VWide *wv = malloc(n * n * sizeof *wv);
    for (int i = 0; i < n; i++)
        for (int j = 0; j < n; j++) {
            int gi = i * 2, gj = j * 2;
            VWide *o = &wv[i * n + j];
            o->p[0] = w->wo + gj * w->wcell; o->p[1] = w->wo + gi * w->wcell;
            o->p[2] = w->wide[gi * w->wn + gj];
            int a = gj ? gj - 1 : 0, b = gj < w->wn - 1 ? gj + 1 : gj, d = gi ? gi - 1 : 0, u = gi < w->wn - 1 ? gi + 1 : gi;
            float dx = (w->wide[gi * w->wn + b] - w->wide[gi * w->wn + a]) / ((b - a) * w->wcell);
            float dy = (w->wide[u * w->wn + gj] - w->wide[d * w->wn + gj]) / ((u - d) * w->wcell);
            snorm(o->n, norm(v3(-dx, -dy, 1)));
        }
    uint16_t *wi = malloc(q * q * 12), *x = wi;
    for (int c = 0; c < 64; c++) {
        Piece *pc = &s->wide[c];
        pc->first = x - wi; pc->z0 = 1e9f; pc->z1 = -1e9f;
        for (int i = c / 8 * q / 8; i < (c / 8 + 1) * q / 8; i++)
            for (int j = c % 8 * q / 8; j < (c % 8 + 1) * q / 8; j++) {
                VWide *a = &wv[i * n + j], *b = &wv[(i + 1) * n + j + 1];
                if (a->p[0] >= -1 && a->p[1] >= -1 && b->p[0] <= 3073 && b->p[1] <= 3073) continue;    // the map is there
                float lo = fminf(fminf(a->p[2], b->p[2]), fminf(a[1].p[2], b[-1].p[2])), hi = fmaxf(fmaxf(a->p[2], b->p[2]), fmaxf(a[1].p[2], b[-1].p[2]));
                if (hi < -8) continue;                                                                // under the sea
                pc->z0 = fminf(pc->z0, lo); pc->z1 = fmaxf(pc->z1, hi);
                int k = i * n + j;
                uint16_t t[6] = {k, k + 1, k + n + 1, k, k + n + 1, k + n};
                memcpy(x, t, sizeof t); x += 6;
            }
        pc->count = x - wi - pc->first;
    }
    s->wide_v = gpu_buffer(&s->g, n * n * sizeof *wv, VB, wv);
    s->wide_i = gpu_buffer(&s->g, (x - wi) * 2, IB, wi);
    free(wv); free(wi);
}

static void build_road(Scene *s) {
    World *w = s->w;
    static const float OFF[] = {-7.5f, -6.7f, -6.0f, -3.0f, 0, 3.0f, 6.0f, 6.7f, 7.5f};
    int m = 9, vm = BANKS + 1, n = w->n;
    VRoad *v = malloc((n + 1) * m * sizeof *v);
    VVerge *e = malloc((n + 1) * vm * 2 * sizeof *e);
    for (int i = 0; i <= n; i++) {
        const Track *t = &w->t[i % n];
        float c = cosf(t->head), sn = sinf(t->head);
        for (int k = 0; k < m; k++) {
            float x = t->x - sn * OFF[k], y = t->y + c * OFF[k];
            Ground g;
            ground_at(w, x, y, i % n, &g);
            v[i * m + k] = (VRoad){{x, y, g.z}, {OFF[k], i * w->ds}};
        }
        for (int side = 0; side < 2; side++) {
            float up = side * 60;
            for (int k = 0; k < vm; k++) {
                int b = k < BANKS ? k : BANKS - 1;
                float a = BANK_AT[b] + (k == BANKS ? 0.6f : 0), o = side ? -a : a, x = t->x - sn * o, y = t->y + c * o;
                const float *z = w->bank[i % n][side], *z1 = w->bank[(i + 1) % n][side], *z0 = w->bank[(i + n - 1) % n][side];
                int p = b ? b - 1 : 0, u = b < BANKS - 1 ? b + 1 : b;
                float across = (z[u] - z[p]) / (BANK_AT[u] - BANK_AT[p]) * (side ? -1 : 1), len = (z1[b] - z0[b]) / (2 * w->ds);
                VVerge *q = &e[(i * 2 + side) * vm + k];
                if (k && k < BANKS) up += hypotf(BANK_AT[k] - BANK_AT[k - 1], z[k] - z[k - 1]);
                *q = (VVerge){{x, y, z[b] + (k == 0 ? -0.03f : k == BANKS ? -1.2f : 0)}, {0}, {i * w->ds, up}};
                snorm(q->n, norm(v3(-(len * c - across * sn), -(len * sn + across * c), 1)));
            }
        }
    }
    uint32_t *ix = malloc(n * 2 * BANKS * 6 * 4), *x = ix;
    for (int i = 0; i < n; i++)
        for (int k = 0; k < m - 1; k++) {
            uint32_t a = i * m + k, t[6] = {a, a + 1, a + m + 1, a, a + m + 1, a + m};
            memcpy(x, t, sizeof t); x += 6;
        }
    s->road_n = (m - 1) * 6;
    s->road_v = gpu_buffer(&s->g, (n + 1) * m * sizeof *v, VB, v);
    s->road_i = gpu_buffer(&s->g, (x - ix) * 4, IB, ix);
    // the road far away: a quarter of the samples, half of the lines
    x = ix;
    for (int i = 0; i < n; i += 4)
        for (int k = 0; k < m - 1; k += 2) {
            uint32_t a = i * m + k, b = (i + 4 > n ? n : i + 4) * m + k, t[6] = {a, a + 2, b + 2, a, b + 2, b};
            memcpy(x, t, sizeof t); x += 6;
        }
    s->road_far_i = gpu_buffer(&s->g, (x - ix) * 4, IB, ix);
    x = ix;
    for (int i = 0; i < n; i++)
        for (int side = 0; side < 2; side++)
            for (int k = 0; k < vm - 1; k++) {
                uint32_t a = (i * 2 + side) * vm + k, b = a + 2 * vm, t[6] = {a, a + 1, b + 1, a, b + 1, b};
                memcpy(x, t, sizeof t); x += 6;
            }
    s->verge_n = 2 * (vm - 1) * 6;
    s->verge_v = gpu_buffer(&s->g, (n + 1) * vm * 2 * sizeof *e, VB, e);
    s->verge_i = gpu_buffer(&s->g, (x - ix) * 4, IB, ix);
    s->n_road = (n + ROAD_CHUNK - 1) / ROAD_CHUNK;
    free(v); free(e); free(ix);
}

static void build_sky_sea(Scene *s) {
    VRoad v[65 * 21];
    uint16_t ix[64 * 20 * 6], *x = ix;
    for (int i = 0; i <= 20; i++)
        for (int j = 0; j <= 64; j++) {
            float f = i / 20.0f, el = mixf(-5.625f, 90, f * f * 0.6f + f * 0.4f) * PI / 180, a = j / 64.0f * 2 * PI;
            float t = (90 - el * 180 / PI) / 95.625f;
            v[i * 65 + j] = (VRoad){{cosf(el) * cosf(a), cosf(el) * sinf(a), sinf(el)}, {j / 64.0f, clampf(t, 0.001f, 0.999f)}};
        }
    for (int i = 0; i < 20; i++)
        for (int j = 0; j < 64; j++) {
            int a = i * 65 + j;
            uint16_t t[6] = {a, a + 1, a + 66, a, a + 66, a + 65};
            memcpy(x, t, sizeof t); x += 6;
        }
    s->sky_n = x - ix;
    s->sky_v = gpu_buffer(&s->g, sizeof v, VB, v);
    s->sky_i = gpu_buffer(&s->g, (x - ix) * 2, IB, ix);
    float r[] = {0, 30, 90, 260, 700, 2000, 6000, 30000}, q[8 * 49 * 3];
    for (int i = 0; i < 8; i++)
        for (int j = 0; j <= 48; j++) {
            float a = j / 48.0f * 2 * PI;
            q[(i * 49 + j) * 3] = r[i] * cosf(a); q[(i * 49 + j) * 3 + 1] = r[i] * sinf(a); q[(i * 49 + j) * 3 + 2] = 0;
        }
    x = ix;
    for (int i = 0; i < 7; i++)
        for (int j = 0; j < 48; j++) {
            int a = i * 49 + j;
            uint16_t t[6] = {a, a + 1, a + 50, a, a + 50, a + 49};
            memcpy(x, t, sizeof t); x += 6;
        }
    s->sea_n = x - ix;
    s->sea_v = gpu_buffer(&s->g, sizeof q, VB, q);
    s->sea_i = gpu_buffer(&s->g, (x - ix) * 2, IB, ix);
}

static Mesh load_mesh(Scene *s, const char *name) {
    Mesh m;
    char n[24];
    Entry e;
    snprintf(n, sizeof n, "%s_v", name);
    void *p = world_entry(s->w, n, &e);
    m.v = gpu_buffer(&s->g, e.size, VB, p); free(p);
    snprintf(n, sizeof n, "%s_i", name);
    p = world_entry(s->w, n, &e);
    m.i = gpu_buffer(&s->g, e.size, IB, p); free(p);
    snprintf(n, sizeof n, "%s_p", name);
    p = world_entry(s->w, n, &e);
    m.parts = e.size / 12;
    memcpy(m.part, p, e.size); free(p);
    return m;
}

// ---------------------------------------------------------------- setting up

static VkRenderPass render_pass(Gpu *g, VkFormat f, int depth, VkImageLayout end) {
    VkAttachmentDescription a[2] = {
        {.format = f, .samples = 1, .loadOp = depth ? VK_ATTACHMENT_LOAD_OP_CLEAR : VK_ATTACHMENT_LOAD_OP_DONT_CARE, .storeOp = VK_ATTACHMENT_STORE_OP_STORE,
            .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE, .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE,
            .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED, .finalLayout = end},
        {.format = VK_FORMAT_D32_SFLOAT, .samples = 1, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR, .storeOp = VK_ATTACHMENT_STORE_OP_DONT_CARE,
            .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE, .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE,
            .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED, .finalLayout = VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL}};
    VkAttachmentReference c = {0, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL}, d = {1, VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL};
    VkSubpassDescription sp = {.colorAttachmentCount = 1, .pColorAttachments = &c, .pDepthStencilAttachment = depth ? &d : NULL};
    VkSubpassDependency dep[2] = {
        {VK_SUBPASS_EXTERNAL, 0, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT | VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT | VK_PIPELINE_STAGE_LATE_FRAGMENT_TESTS_BIT,
            VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT | VK_PIPELINE_STAGE_EARLY_FRAGMENT_TESTS_BIT | VK_PIPELINE_STAGE_LATE_FRAGMENT_TESTS_BIT,
            VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_WRITE_BIT, VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT | VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_WRITE_BIT, 0},
        {0, VK_SUBPASS_EXTERNAL, VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT | VK_PIPELINE_STAGE_TRANSFER_BIT | VK_PIPELINE_STAGE_HOST_BIT,
            VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_TRANSFER_READ_BIT | VK_ACCESS_HOST_READ_BIT, 0}};
    VkRenderPassCreateInfo ri = {.sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO, .attachmentCount = depth ? 2 : 1, .pAttachments = a,
        .subpassCount = 1, .pSubpasses = &sp, .dependencyCount = 2, .pDependencies = dep};
    VkRenderPass p;
    VK(vkCreateRenderPass(g->dev, &ri, NULL, &p));
    return p;
}

static VkFramebuffer framebuffer(Gpu *g, VkRenderPass p, const Img *c, const Img *d) {
    VkImageView v[2] = {c->v, d ? d->v : VK_NULL_HANDLE};
    VkFramebufferCreateInfo fi = {.sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, .renderPass = p, .attachmentCount = d ? 2 : 1, .pAttachments = v,
        .width = c->w, .height = c->h, .layers = 1};
    VkFramebuffer f;
    VK(vkCreateFramebuffer(g->dev, &fi, NULL, &f));
    return f;
}

static void sun_of_plants(Scene *s) {
    // the light map has every tree's own shadow in it: ask a little towards the sun
    World *w = s->w;
    s->plant_sun = malloc(4 * w->n_plants); s->plant_sky = malloc(4 * w->n_plants);
    float c = cosf(w->sun_az), n = sinf(w->sun_az);
    for (int i = 0; i < w->n_plants; i++) {
        const Plant *p = &w->plants[i];
        float a = 0, b = 0, h = s->species[(int)p->species * 36 + 1] * p->scale, r = 0.12f * h + 1.0f;
        for (int k = 0; k < 4; k++) {
            float u, v, d = r * (1 + k * 0.7f);
            light_at(w, p->x + c * d, p->y + n * d, &u, &v);
            a += u * 0.25f; b += v * 0.25f;
        }
        s->plant_sun[i] = fminf(1, a * 1.25f + 0.08f * (h > 6)); s->plant_sky[i] = fminf(1, b * 1.15f);
    }
    s->tuft_sun = malloc(4 * w->n_tufts); s->tuft_sky = malloc(4 * w->n_tufts);
    for (int i = 0; i < w->n_tufts; i++) light_at(w, w->tufts[i].x, w->tufts[i].y, &s->tuft_sun[i], &s->tuft_sky[i]);
}

#define SH(n) n, sizeof n
#define A(l, f, o) {l, 0, f, o}

Scene *scene_open(World *w, float scale) {
    Scene *s = calloc(1, sizeof *s);
    Gpu *g = &s->g;
    s->w = w; s->seed = 2463534242u; s->exposure = 2.0f; s->fov = 1.05f; s->scale = 1; s->gpu_ms = 25;
    double t0 = now_ms();
    gpu_open(g);
    s->sw = (int)(OUT_W * scale / 2) * 2; s->sh = (int)(OUT_H * scale / 2) * 2;
    VkFormat F8 = VK_FORMAT_R8G8B8A8_UNORM, OUT = VK_FORMAT_B8G8R8A8_UNORM;
    s->pass_scene = render_pass(g, F8, 1, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL);
    s->pass_post = render_pass(g, F8, 0, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL);
    VkFormatProperties fp;
    vkGetPhysicalDeviceFormatProperties(g->phy, OUT, &fp);
    s->direct = !!(fp.linearTilingFeatures & VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BIT) && !getenv("DRIVE_COPY");
    s->pass_out = render_pass(g, OUT, 0, s->direct ? VK_IMAGE_LAYOUT_GENERAL : VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL);
    VkImageUsageFlags RT = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;
    s->depth = gpu_image(g, s->sw, s->sh, 1, VK_FORMAT_D32_SFLOAT, VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT, VK_IMAGE_TILING_OPTIMAL);
    s->scene.img = gpu_image(g, s->sw, s->sh, 1, F8, RT, VK_IMAGE_TILING_OPTIMAL);
    s->scene.fb = framebuffer(g, s->pass_scene, &s->scene.img, &s->depth);
    s->glow.img = gpu_image(g, OUT_W / 8, OUT_H / 8, 1, F8, RT, VK_IMAGE_TILING_OPTIMAL);
    s->glow.fb = framebuffer(g, s->pass_post, &s->glow.img, NULL);
    for (int i = 0; i < FRAMES; i++) {
        s->out[i].img = gpu_image(g, OUT_W, OUT_H, 1, OUT, VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | (s->direct ? 0 : VK_IMAGE_USAGE_TRANSFER_SRC_BIT),
            s->direct ? VK_IMAGE_TILING_LINEAR : VK_IMAGE_TILING_OPTIMAL);
        s->out[i].fb = framebuffer(g, s->pass_out, &s->out[i].img, NULL);
        if (s->direct) {
            VkImageSubresource sr = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0};
            vkGetImageSubresourceLayout(g->dev, s->out[i].img.i, &sr, &s->out_at[i]);
            VK(vkMapMemory(g->dev, s->out[i].img.m, 0, VK_WHOLE_SIZE, 0, &s->out_p[i]));
        } else {
            s->read[i] = gpu_buffer(g, OUT_W * OUT_H * 4, VK_BUFFER_USAGE_TRANSFER_DST_BIT, NULL);
        }
        s->ubo[i] = gpu_buffer(g, sizeof(Frame), VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT, NULL);
        s->dyn[i] = gpu_buffer(g, DYN_SIZE, VB, NULL);
        VkDescriptorSetAllocateInfo ai = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO, .descriptorPool = g->dpool, .descriptorSetCount = 1, .pSetLayouts = &g->set_frame};
        VK(vkAllocateDescriptorSets(g->dev, &ai, &s->d_frame[i]));
        VkDescriptorBufferInfo bi = {s->ubo[i].b, 0, sizeof(Frame)};
        VkWriteDescriptorSet wr = {.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = s->d_frame[i], .descriptorCount = 1,
            .descriptorType = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, .pBufferInfo = &bi};
        vkUpdateDescriptorSets(g->dev, 1, &wr, 0, NULL);
        VkCommandBufferAllocateInfo ca = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, .commandPool = g->pool, .commandBufferCount = 1};
        VK(vkAllocateCommandBuffers(g->dev, &ca, &s->cmd[i]));
        VkFenceCreateInfo fi = {.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
        VK(vkCreateFence(g->dev, &fi, NULL, &s->fence[i]));
    }
    double t1 = now_ms();

    s->t_sky = gpu_texture(g, w, "sky"); s->t_env = gpu_texture(g, w, "env"); s->t_soft = gpu_texture(g, w, "soft");
    s->t_macro = gpu_texture(g, w, "macro"); s->t_light = gpu_texture(g, w, "light"); s->t_wide = gpu_texture(g, w, "wide");
    s->t_detail = gpu_texture(g, w, "detail"); s->t_relief = gpu_texture(g, w, "relief");
    s->t_asph = gpu_texture(g, w, "asphalt"); s->t_asphn = gpu_texture(g, w, "asphaltn");
    s->t_foliage = gpu_texture(g, w, "foliage"); s->t_shadow = gpu_texture(g, w, "carshadow");
    s->t_waves = gpu_texture(g, w, "waves"); s->t_puff = gpu_texture(g, w, "puff");
    VkSampler R = g->wrap, C = g->clamp;
#define TEX(d, n, ...) do { const Img *t_[] = {__VA_ARGS__}; d = gpu_textures(g, n, t_, s_); } while (0)
    { VkSampler s_[] = {C, C, R, R}; TEX(s->d_land, 4, &s->t_macro, &s->t_light, &s->t_detail, &s->t_relief); }
    { VkSampler s_[] = {C, R}; TEX(s->d_wide, 2, &s->t_wide, &s->t_detail); }
    { VkSampler s_[] = {R, R, C, C}; TEX(s->d_road, 4, &s->t_asph, &s->t_asphn, &s->t_light, &s->t_env); }
    { VkSampler s_[] = {R}; TEX(s->d_sky, 1, &s->t_sky); }
    { VkSampler s_[] = {R, C, C}; TEX(s->d_sea, 3, &s->t_waves, &s->t_env, &s->t_macro); }
    { VkSampler s_[] = {C}; TEX(s->d_plant, 1, &s->t_foliage); }
    { VkSampler s_[] = {C, C, R}; TEX(s->d_thing, 3, &s->t_light, &s->t_env, &s->t_detail); }
    { VkSampler s_[] = {C, C, C}; TEX(s->d_car, 3, &s->t_env, &s->t_soft, &s->t_light); }
    { VkSampler s_[] = {C, C}; TEX(s->d_shadow, 2, &s->t_shadow, &s->t_light); }
    { VkSampler s_[] = {C}; TEX(s->d_puff, 1, &s->t_puff); }
    { VkSampler s_[] = {C}; TEX(s->d_glow, 1, &s->scene.img); }
    { VkSampler s_[] = {C, C}; TEX(s->d_lens, 2, &s->scene.img, &s->glow.img); }
    double t2 = now_ms();

    const VkVertexInputAttributeDescription a_land[] = {A(0, VK_FORMAT_R16G16B16A16_UNORM, 0), A(1, VK_FORMAT_R8G8B8A8_SNORM, 8)};
    const VkVertexInputAttributeDescription a_wide[] = {A(0, VK_FORMAT_R32G32B32_SFLOAT, 0), A(1, VK_FORMAT_R8G8B8A8_SNORM, 12)};
    const VkVertexInputAttributeDescription a_verge[] = {A(0, VK_FORMAT_R32G32B32_SFLOAT, 0), A(1, VK_FORMAT_R8G8B8A8_SNORM, 12), A(2, VK_FORMAT_R32G32_SFLOAT, 16)};
    const VkVertexInputAttributeDescription a_road[] = {A(0, VK_FORMAT_R32G32B32_SFLOAT, 0), A(1, VK_FORMAT_R32G32_SFLOAT, 12)};
    const VkVertexInputAttributeDescription a_thing[] = {A(0, VK_FORMAT_R32G32B32_SFLOAT, 0), A(1, VK_FORMAT_R8G8B8A8_SNORM, 12), A(2, VK_FORMAT_R8G8B8A8_UNORM, 16)};
    const VkVertexInputAttributeDescription a_plant[] = {A(0, VK_FORMAT_R32G32B32_SFLOAT, 0), A(1, VK_FORMAT_R16G16B16A16_UNORM, 12), A(2, VK_FORMAT_R8G8B8A8_UNORM, 20)};
    const VkVertexInputAttributeDescription a_soft[] = {A(0, VK_FORMAT_R32G32B32_SFLOAT, 0), A(1, VK_FORMAT_R32G32_SFLOAT, 12), A(2, VK_FORMAT_R8G8B8A8_UNORM, 20)};
    VkRenderPass P = s->pass_scene;
    s->p_land = gpu_pipeline(g, P, SH(land_vert), SH(land_frag), 12, 2, a_land, DEPTH_WRITE, OPAQUE);
    s->p_landfar = gpu_pipeline(g, P, SH(land_vert), SH(landfar_frag), 12, 2, a_land, DEPTH_WRITE, OPAQUE);
    s->p_plantfar = gpu_pipeline(g, P, SH(plant_vert), SH(plantfar_frag), 24, 3, a_plant, DEPTH_WRITE, OPAQUE);
    s->p_verge = gpu_pipeline(g, P, SH(verge_vert), SH(land_frag), 24, 3, a_verge, DEPTH_WRITE, OPAQUE);
    s->p_wide = gpu_pipeline(g, P, SH(wide_vert), SH(wide_frag), 16, 2, a_wide, DEPTH_WRITE, OPAQUE);
    s->p_road = gpu_pipeline(g, P, SH(road_vert), SH(road_frag), 20, 2, a_road, DEPTH_WRITE, OPAQUE);
    s->p_sky = gpu_pipeline(g, P, SH(sky_vert), SH(sky_frag), 20, 2, a_road, DEPTH_TEST, OPAQUE);
    s->p_sea = gpu_pipeline(g, P, SH(sea_vert), SH(sea_frag), 12, 1, a_wide, DEPTH_WRITE, OPAQUE);
    s->p_plant = gpu_pipeline(g, P, SH(plant_vert), SH(plant_frag), 24, 3, a_plant, DEPTH_WRITE, OPAQUE);
    s->p_thing = gpu_pipeline(g, P, SH(thing_vert), SH(thing_frag), 20, 3, a_thing, DEPTH_WRITE, OPAQUE);
    s->p_car = gpu_pipeline(g, P, SH(car_vert), SH(car_frag), 20, 3, a_thing, DEPTH_WRITE, OPAQUE);
    s->p_shadow = gpu_pipeline(g, P, SH(shadow_vert), SH(shadow_frag), 24, 3, a_plant, DEPTH_TEST, MULTIPLY);
    s->p_soft = gpu_pipeline(g, P, SH(soft_vert), SH(soft_frag), 24, 3, a_soft, DEPTH_TEST, ALPHA);
    s->p_mark = gpu_pipeline(g, P, SH(soft_vert), SH(mark_frag), 24, 3, a_soft, DEPTH_TEST, ALPHA);
    s->p_glow = gpu_pipeline(g, s->pass_post, SH(full_vert), SH(glow_frag), 0, 0, NULL, DEPTH_NONE, OPAQUE);
    s->p_lens = gpu_pipeline(g, s->pass_out, SH(full_vert), SH(lens_frag), 0, 0, NULL, DEPTH_NONE, OPAQUE);
    double t3 = now_ms();

    build_land(s);
    build_road(s);
    build_sky_sea(s);
    Entry e;
    void *p = world_entry(w, "side_v", &e); s->side_v = gpu_buffer(g, e.size, VB, p); free(p);
    p = world_entry(w, "side_i", &e); s->side_i = gpu_buffer(g, e.size, IB, p); free(p);
    s->side_first = world_entry(w, "side_c", &e); s->n_side = e.size / 4 - 1;
    s->species = world_entry(w, "species", &e);
    s->hull = world_entry(w, "hulls", &e);
    for (int k = 0; k < KINDS; k++)
        for (int f = 0; f < (k == CABRIO ? 1 : 3); f++) {
            char n[24];
            snprintf(n, sizeof n, "%s%s", k ? KIND[k].name : "car", f == 0 ? "" : f == 1 ? "_mid" : "_far");
            s->body[k][f] = load_mesh(s, n);
        }
    s->span = world_entry(w, "spans", &e);
    for (int k = 0; k < CREW_MESHES; k++) s->crewm[k] = load_mesh(s, CREW_MESH[k]);
    s->wheel_t = load_mesh(s, "wheel_t"); s->wheel_l = load_mesh(s, "wheel_l"); s->wheel_r = load_mesh(s, "wheel_r");
    sun_of_plants(s);
    int quads = DYN_SIZE / 24 / 4;
    uint32_t *qi = malloc(quads * 24);
    for (int i = 0; i < quads; i++) {
        uint32_t t[6] = {i * 4, i * 4 + 1, i * 4 + 2, i * 4, i * 4 + 2, i * 4 + 3};
        memcpy(qi + i * 6, t, sizeof t);
    }
    s->quad_i = gpu_buffer(g, quads * 24, IB, qi);
    free(qi);
    uint32_t *pi = malloc(MAX_PLANTS * PLANT_I * 4), *px = pi;
    for (int i = 0; i < MAX_PLANTS; i++)
        for (int k = 0; k < 3; k++) {
            uint32_t a = i * PLANT_V + k * 2, t[6] = {a, a + 1, a + 3, a, a + 3, a + 2};
            memcpy(px, t, sizeof t); px += 6;
        }
    s->plant_i = gpu_buffer(g, MAX_PLANTS * PLANT_I * 4, IB, pi);
    free(pi);
    fprintf(stderr, "drive: %s, %dx%d%s; targets %.0f ms, textures %.0f ms, shaders %.0f ms, meshes %.0f ms\n", g->name, s->sw, s->sh,
        s->direct ? ", direct" : "", t1 - t0, t2 - t1, t3 - t2, now_ms() - t3);
    return s;
}

const char *scene_gpu(Scene *s) { return s->g.name; }

// ---------------------------------------------------------------- the camera and what flies about

void scene_reset(Scene *s, const Car *c) {
    s->yaw = c->head;
    s->shake = 0;
    s->soft_n = 0;
    for (int k = 0; k < 4; k++) s->last_on[k] = 0;
    s->eye = v3(c->x - cosf(c->head) * 5.6f, c->y - sinf(c->head) * 5.6f, c->z + 1.8f);
}

void scene_style(Scene *s, int n) { s->crew.crashes = n; s->crew.ready = 0; }
void scene_zoom(Scene *s, float m) { s->zoom = m; }
void scene_start(Scene *s) { s->intro = INTRO; s->crew.ready = 0; }

static void puff(Scene *s, int kind, V3 p, V3 v, float size, float grow, float life, const float *rgb, float a) {
    if (s->soft_n >= MAX_SOFT) return;
    s->soft[s->soft_n++] = (Soft){p, v, size, grow, life, 0, {rgb[0], rgb[1], rgb[2]}, a, spread(s, PI), kind};
}

static float wrap(float a) {
    while (a > PI) a -= 2 * PI;
    while (a < -PI) a += 2 * PI;
    return a;
}

static void effects(Scene *s, const Car *c, const Look *k, float dt) {
    float ch = cosf(c->head), sh = sinf(c->head), v = hypotf(c->vx, c->vy);
    V3 go = v3(c->vx * ch - c->vy * sh, c->vx * sh + c->vy * ch, 0);
    float sun, sky;
    light_at(s->w, c->x, c->y, &sun, &sky);
    sun *= 1 - k->overcast;
    float lit = 0.30f + 0.70f * sun;
    for (int q = 0; q < 4; q++) {
        const Wheel *w = &c->w[q];
        V3 at = v3(w->px, w->py, w->ground + 0.03f);
        int on = w->load > 300 && w->surface == ASPHALT && k->wet < 0.5f && k->snow < 0.4f && w->slip > 1.15f && v > 4;
        // rubber on the road
        if (on && s->last_on[q]) {
            V3 d = sub(at, s->last[q]);
            if (dot(d, d) > 0.16f) {
                s->mark[s->mark_at++ % MAX_MARK] = (Mark){s->last[q], at, clampf((w->slip - 1.1f) * 0.45f, 0.12f, 0.55f), 1};
                s->last[q] = at;
            }
        } else s->last[q] = at;
        s->last_on[q] = on;
        if (w->load < 300 || c->fly > 0) continue;
        if (c->drift && q > 1 && c->charge > 0.45f)                             // the turbo that waits: blue sparks, then orange, then pink
            for (int i = 0; i < 2; i++) {
                float rgb[3] = {1, c->charge > 2.2f ? 0.25f : c->charge > 1.3f ? 0.62f : 0.75f, c->charge > 2.2f ? 0.85f : c->charge > 1.3f ? 0.12f : 1};
                if (rnd(s) < dt * 55) puff(s, 1, at, add(mul(go, 0.45f), v3(spread(s, 3.0f), spread(s, 3.0f), 1 + rnd(s) * 3.2f)), 0.022f, 0, 0.25f + rnd(s) * 0.4f, rgb, 1);
            }
        if (on && w->slip > 1.5f && rnd(s) < dt * 50 * clampf(w->slip - 1.3f, 0, 1.5f)) {
            float g = 0.55f * lit, rgb[3] = {g, g, g * 1.04f};
            puff(s, 0, add(at, v3(spread(s, 0.1f), spread(s, 0.1f), 0.1f)), add(mul(go, 0.25f), v3(spread(s, 0.8f), spread(s, 0.8f), 0.5f + rnd(s) * 0.7f)),
                0.40f, 2.3f, 0.9f + rnd(s) * 0.9f, rgb, 0.36f);
        }
        if (w->surface != ASPHALT && v > 5 && k->snow < 0.4f && k->wet < 0.6f && rnd(s) < dt * (10 + v * 1.1f)) {
            float rgb[3] = {0.62f * lit, 0.52f * lit, 0.40f * lit};
            puff(s, 0, add(at, v3(spread(s, 0.2f), spread(s, 0.2f), 0.1f)), add(mul(go, 0.30f), v3(spread(s, 1.1f), spread(s, 1.1f), 0.6f + rnd(s) * 1.4f)),
                0.35f, 2.3f, 0.8f + rnd(s) * 1.2f, rgb, w->surface == GRASS ? 0.16f : 0.30f);
        }
        if ((k->wet > 0.35f || k->snow > 0.3f) && v > 9 && rnd(s) < dt * v * 1.7f) {
            float g = (k->snow > 0.3f ? 0.95f : 0.62f) * (0.45f + 0.55f * lit), rgb[3] = {g * 0.96f, g, g * 1.05f};
            puff(s, 0, add(at, v3(spread(s, 0.15f), spread(s, 0.15f), 0.12f)), add(mul(go, 0.42f), v3(spread(s, 0.9f), spread(s, 0.9f), 0.7f + rnd(s) * 1.5f)),
                0.22f, 2.2f, 0.35f + rnd(s) * 0.5f, rgb, 0.15f * fmaxf(k->wet, k->snow));
        }
    }
    V3 hit = v3(c->hit_x, c->hit_y, c->hit_z);
    int metal = c->hit_what == HIT_RAIL || c->hit_what == HIT_CAR || c->hit_what == HIT_WALL;
    int n = (int)(metal ? fminf(60, c->hit * 7) : 0) + (c->scrape > 0.1f ? (int)(1 + c->scrape * 5) : 0);
    for (int i = 0; i < n; i++) {
        float rgb[3] = {1.0f, 0.62f + rnd(s) * 0.25f, 0.25f};
        puff(s, 1, add(hit, v3(spread(s, 0.15f), spread(s, 0.15f), spread(s, 0.15f))),
            add(mul(go, 0.55f + rnd(s) * 0.4f), v3(spread(s, 4), spread(s, 4), 1 + rnd(s) * 4)), 0.016f, 0, 0.25f + rnd(s) * 0.5f, rgb, 1);
    }
    if (c->hit > 3)
        for (int i = 0; i < (int)fminf(14, c->hit * 1.5f); i++) {
            float g = 0.45f * lit, rgb[3] = {g * 1.1f, g, g * 0.85f};
            puff(s, 0, add(hit, v3(spread(s, 0.4f), spread(s, 0.4f), spread(s, 0.3f))), add(mul(go, 0.3f), v3(spread(s, 2), spread(s, 2), rnd(s) * 2)),
                0.4f, 2.2f, 0.8f + rnd(s), rgb, 0.35f);
        }
    if (c->hit_what == HIT_BUSH)
        for (int i = 0; i < 2; i++) {
            float rgb[3] = {0.30f * lit, 0.36f * lit, 0.12f * lit};
            puff(s, 2, hit, add(mul(go, 0.6f), v3(spread(s, 2.5f), spread(s, 2.5f), 1 + rnd(s) * 3)), 0.045f, 0, 0.9f, rgb, 1);
        }
    if (c->land > 3.5f)                        // down again: a ring of dust
        for (int i = 0; i < 18; i++) {
            float a = i * 0.35f, g = 0.62f * lit, rgb[3] = {g * 1.05f, g, g * 0.88f};
            puff(s, 0, v3(c->x + cosf(a) * 1.6f, c->y + sinf(a) * 1.6f, c->z + 0.15f), add(mul(go, 0.5f), v3(cosf(a) * 4, sinf(a) * 4, 0.6f + rnd(s))), 0.5f, 2.4f, 0.8f + rnd(s) * 0.5f, rgb, 0.34f);
        }
    if (c->damage > 0.45f && rnd(s) < dt * 45 * c->damage) {
        float g = mixf(0.35f, 0.06f, c->damage) * lit, rgb[3] = {g, g, g};
        puff(s, 0, v3(c->x - ch * 1.3f, c->y - sh * 1.3f, c->z + 0.85f), add(mul(go, 0.55f), v3(spread(s, 0.4f), spread(s, 0.4f), 1.2f)), 0.25f, 1.6f, 1.4f, rgb, 0.4f * c->damage);
    }
    for (int i = 0; i < s->soft_n; i++) {
        Soft *p = &s->soft[i];
        p->age += dt;
        if (p->age >= p->life) { *p = s->soft[--s->soft_n]; i--; continue; }
        if (p->kind == 0) {
            float d = expf(-dt * 1.8f);
            p->v = v3(p->v.x * d, p->v.y * d, p->v.z * d);
            p->size += p->grow * dt / (0.6f + p->age * 1.4f);
        } else {
            p->v.z -= 9.8f * dt;
            float g = s->eye.z - 3;
            if (p->p.z < c->z + 0.02f && p->p.z > g && p->v.z < 0) p->v.z *= -0.35f, p->v.x *= 0.7f, p->v.y *= 0.7f;
        }
        p->p = add(p->p, mul(p->v, dt));
    }
}

// How much of the sun the lens sees: a few points on the way to it, against
// the hills and (by the light on the ground there) the trees.
static float sun_free(Scene *s) {
    const float *d = s->w->dir;
    for (float t = 6; t < 1500; t *= 1.18f)
        if (land_z(s->w, s->eye.x + d[0] * t, s->eye.y + d[1] * t) > s->eye.z + d[2] * t) return 0;
    float a, b, sum = 0;
    for (int i = 0; i < 5; i++) {
        light_at(s->w, s->eye.x + d[0] * (i - 2) * 0.8f, s->eye.y + d[1] * (i - 2) * 0.8f, &a, &b);
        sum += a * 0.2f;
    }
    return sum;
}

// The film's colours, by the hour the game has come to: bright day, gold,
// a pink evening, blue night. What to multiply with, how colourful, and what
// is added to the shadows.
static void dye(Scene *s, const Look *k, float dt) {
    static const float FILM[4][8] = {
        {1.03f, 1.02f, 1.02f, 1.42f, 0.000f, 0.008f, 0.030f}, {1.16f, 0.99f, 0.74f, 1.40f, 0.040f, 0.008f, 0.035f},
        {1.12f, 0.76f, 0.86f, 1.45f, 0.085f, 0.010f, 0.110f}, {0.50f, 0.62f, 1.02f, 1.25f, 0.020f, 0.012f, 0.090f}};
    float g = clampf(k->grade, 0, 3);
    int i = g > 2 ? 2 : (int)g;
    for (int q = 0; q < 8; q++) {
        float to = mixf(FILM[i][q], FILM[i + 1][q], g - i);
        s->grade[q] += (to - s->grade[q]) * (s->grade[3] == 0 ? 1 : 1 - expf(-dt * 0.8f));
    }
}

void scene_step(Scene *s, const Car *c, const Look *k, float dt) {
    s->t += dt;
    crew_step(&s->crew, c, k->mood, k->talk, dt);
    dye(s, k, dt);
    effects(s, c, k, dt);
    float v = hypotf(c->vx, c->vy), ch = cosf(c->head), sh = sinf(c->head);
    float slide = v > 5 ? clampf(atan2f(c->vy, fmaxf(c->vx, 1)), -0.9f, 0.9f) : 0;
    // the camera hangs behind on a line to where the car is going, not where it points
    float want = c->head + slide * 0.62f + c->r * 0.05f;
    s->yaw = wrap(s->yaw + wrap(want - s->yaw) * (1 - expf(-dt * (3.2f + v * 0.10f))));
    s->shake += (fminf(c->hit * 0.10f + c->land * 0.06f, 1.0f) - s->shake) * (c->hit * 0.10f + c->land * 0.06f > s->shake ? 1 : 1 - expf(-dt * 6));
    float rough = 0;
    for (int q = 0; q < 4; q++) rough += c->w[q].surface == ASPHALT ? 0 : 0.25f;
    float amp = s->shake * 0.10f + rough * fminf(v, 30) * 0.0011f + v * v * 0.0000035f;
    float a = s->t * 43, jx = (sinf(a) + sinf(a * 1.7f + 1)) * amp, jz = (sinf(a * 1.3f + 2) + sinf(a * 2.1f)) * amp;
    // when she has something to say and the car stands or crawls, the camera listens
    s->close += ((s->crew.yell > 0 && c->fly <= 0 ? smooth(34, 16, v) : 0) - s->close) * (1 - expf(-dt * 4));
    s->intro = fmaxf(0, s->intro - dt);
    float in = smooth(0, 1, s->intro / INTRO);
    float dist = 5.2f + v * 0.010f - clampf(c->ax, -9, 6) * 0.030f + (c->turbo > 0) * 0.35f + (c->fly > 0) * 1.8f - 1.7f * s->close - 0.6f * in - s->zoom, up = 1.98f - 0.10f * s->close - 0.35f * in, yaw = s->yaw + 2.75f * in;
    V3 mid = v3(c->x + ch * 0.16f, c->y + sh * 0.16f, c->z);
    if (k->view == 1) {
        V3 f = v3(ch * cosf(c->pitch), sh * cosf(c->pitch), sinf(c->pitch));
        s->eye = add(mid, add(mul(f, 0.55f), v3(jx * 0.4f, 0, 1.16f + jz * 0.4f)));
        s->at = add(s->eye, add(mul(f, 10), v3(0, 0, -0.55f)));
    } else {
        if (k->view == 2) {
            s->orbit += dt * 0.16f;
            yaw = c->head + 2.6f + s->orbit; dist = 5.8f; up = 1.15f + 0.5f * sinf(s->orbit * 0.7f);
        }
        float cy = cosf(yaw), sy = sinf(yaw);
        float base = c->fly > 0 ? c->g.z + (c->z - c->g.z) * 0.72f : c->z, z = base + up;
        V3 e = v3(mid.x - cy * dist, mid.y - sy * dist, 0);
        Ground g;
        ground_at(s->w, e.x, e.y, c->g.i, &g);
        z = fmaxf(z - (base - g.z) * 0.45f, g.z + 0.75f);
        float ez = s->eye.z + (z - s->eye.z) * (1 - expf(-dt * 11));
        s->eye = v3(e.x - sy * jx, e.y + cy * jx, fmaxf(ez, g.z + 0.6f) + jz);
        float far = mixf(7, 0.2f, fmaxf(in, s->close * 0.8f));
        s->at = k->view == 2 ? v3(mid.x, mid.y, c->z + 0.55f) : v3(mid.x + cy * far, mid.y + sy * far, base + mixf(1.0f, 0.85f, in) + c->pitch * 5.0f * (1 - in));
    }
#ifdef CARD
    s->at.z += 0.28f;
#endif
    s->f = norm(sub(s->at, s->eye));
    s->r = norm(cross(s->f, v3(0, 0, 1)));
    s->u = cross(s->r, s->f);
    float lean = k->view == 2 ? 0 : clampf(-c->ay * 0.0028f, -0.04f, 0.04f);
    V3 r = add(mul(s->r, cosf(lean)), mul(s->u, sinf(lean)));
    s->u = cross(r, s->f); s->r = r;
    float fov = k->view == 2 ? 0.92f : mixf(1.10f, 1.40f, smooth(5, 75, v)) + (c->turbo > 0 ? 0.16f : 0) - 0.22f * s->close - 0.25f * in;
    s->fov += (fov - s->fov) * (1 - expf(-dt * (c->turbo > 0 ? 7 : 3)));
#ifdef CARD
    s->fov = 0.30f;
#endif
    s->tan_y = tanf(s->fov / 2); s->tan_x = s->tan_y * OUT_W / OUT_H;
    // the lens opens in the shade and closes in the sun, as an eye does
    float sun, sky, a2 = 0, b2 = 0;
    for (int q = 0; q < 4; q++) {
        light_at(s->w, c->x + ch * q * 7, c->y + sh * q * 7, &sun, &sky);
        a2 += sun * 0.25f; b2 += sky * 0.25f;
    }
    s->sunfree += (sun_free(s) - s->sunfree) * (1 - expf(-dt * 14));
    a2 *= 1 - k->overcast;
    float lit = 0.36f * a2 * 1.6f + 0.22f * b2 + 0.08f * (1 - b2);
    float ex = clampf(1.22f / sqrtf(lit + 0.04f), 1.4f, 4.4f) * (1 + 0.1f * k->overcast) * (1 - 0.25f * k->snow);
    s->exposure += (ex - s->exposure) * (1 - expf(-dt * (ex < s->exposure ? 2.4f : 1.3f)));
}

void scene_sun(Scene *s, float *x, float *y) { *x = s->sx; *y = s->sy; }

// ---------------------------------------------------------------- drawing

static int sees(Scene *s, V3 c, float r) {
    V3 d = sub(c, s->eye);
    if (dot(d, s->f) < -r) return 0;
    for (int i = 0; i < 4; i++)
        if (d.x * s->plane[i][0] + d.y * s->plane[i][1] + d.z * s->plane[i][2] < -r) return 0;
    return 1;
}

static void matrices(Scene *s, Frame *F) {
    float fx = 1 / s->tan_x, fy = 1 / s->tan_y;
    V3 r = s->r, u = s->u, f = s->f, e = s->eye;
    float m[16] = {fx * r.x, -fy * u.x, 0, f.x, fx * r.y, -fy * u.y, 0, f.y, fx * r.z, -fy * u.z, 0, f.z,
        -fx * dot(r, e), fy * dot(u, e), NEAR, -dot(f, e)};
    memcpy(F->vp, m, sizeof m);
    V3 p[4] = {norm(add(mul(f, s->tan_x), r)), norm(sub(mul(f, s->tan_x), r)), norm(add(mul(f, s->tan_y), u)), norm(sub(mul(f, s->tan_y), u))};
    memcpy(s->plane, p, sizeof p);
    V3 d = v3(s->w->dir[0], s->w->dir[1], s->w->dir[2]);
    float w = dot(d, f);
    s->sx = 0.5f + 0.5f * fx * dot(r, d) / fmaxf(w, 0.01f);
    s->sy = 0.5f - 0.5f * fy * dot(u, d) / fmaxf(w, 0.01f);
    s->sunvis = w > 0.05f ? smooth(1.5f, 0.6f, fabsf(s->sx - 0.5f) * 1.6f) * smooth(1.5f, 0.6f, fabsf(s->sy - 0.5f) * 1.6f) : 0;
}

static void *dyn(Scene *s, size_t size, VkDeviceSize *at) {
    size_t a = (s->dyn_at + 255) & ~(size_t)255;
    if (a + size > DYN_SIZE) return NULL;
    s->dyn_at = a + size;
    *at = a;
    return (uint8_t *)s->dyn[s->frame].p + a;
}

static void bind(Scene *s, VkCommandBuffer c, VkPipeline p, VkDescriptorSet d) {
    vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_GRAPHICS, p);
    vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_GRAPHICS, s->g.layout, 1, 1, &d, 0, NULL);
}

static void draw(Scene *s, VkCommandBuffer c, int count, int first, int base) {
    vkCmdDrawIndexed(c, count, 1, first, base, 0);
    s->tris += count / 3; s->draws++;
}

static void push(Scene *s, VkCommandBuffer c, const void *p, int n) {
    vkCmdPushConstants(c, s->g.layout, VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, n, p);
}

static void draw_land(Scene *s, VkCommandBuffer c) {
    static const VkDeviceSize Z = 0;
    bind(s, c, s->p_land, s->d_land);
    vkCmdBindVertexBuffers(c, 0, 1, &s->land_v.b, &Z);
    int last = -1;
    for (int l = 0; l < 5; l++)
        for (int k = 0; k < 1024; k++) {
            float x = k % 32 * 96.0f, y = k / 32 * 96.0f, z0 = s->land_z0[k], z1 = s->land_z1[k];
            if (z1 < -4) continue;                                           // sea bed no one sees
            float dx = fmaxf(fabsf(x + 48 - s->eye.x) - 48, 0), dy = fmaxf(fabsf(y + 48 - s->eye.y) - 48, 0);
            float d = sqrtf(dx * dx + dy * dy);
            int want = d < 16 ? 0 : d < 90 ? 1 : d < 235 ? 2 : d < 560 ? 3 : 4;
            if (want != l || !sees(s, v3(x + 48, y + 48, (z0 + z1) / 2), 68 + (z1 - z0) / 2)) continue;
            if (last != l) {
                vkCmdBindIndexBuffer(c, s->land_i[l].b, 0, VK_INDEX_TYPE_UINT16);
                if (last < 2 && l >= 2) vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_GRAPHICS, s->p_landfar);
                last = l;
            }
            float p[8] = {x, y, -60, 0, 96, 96, 700, 0};
            push(s, c, p, sizeof p);
            draw(s, c, s->land_n[l], 0, s->land[l][k].base);
        }
    bind(s, c, s->p_wide, s->d_wide);
    vkCmdBindVertexBuffers(c, 0, 1, &s->wide_v.b, &Z);
    vkCmdBindIndexBuffer(c, s->wide_i.b, 0, VK_INDEX_TYPE_UINT16);
    float span = (s->w->wn - 1) * s->w->wcell / 8;
    for (int k = 0; k < 64; k++) {
        Piece *p = &s->wide[k];
        V3 m = v3(s->w->wo + (k % 8 + 0.5f) * span, s->w->wo + (k / 8 + 0.5f) * span, (p->z0 + p->z1) / 2);
        if (p->count && sees(s, m, span * 0.75f + (p->z1 - p->z0) / 2)) draw(s, c, p->count, p->first, 0);
    }
}

// The pieces of the road in sight, nearest first; what: 0 road, 1 verge, 2 the things beside it.
static void draw_road(Scene *s, VkCommandBuffer c, int here, int what) {
    static const VkDeviceSize Z = 0;
    const World *w = s->w;
    bind(s, c, what == 0 ? s->p_road : what == 1 ? s->p_verge : s->p_thing, what == 0 ? s->d_road : what == 1 ? s->d_land : s->d_thing);
    vkCmdBindVertexBuffers(c, 0, 1, what == 0 ? &s->road_v.b : what == 1 ? &s->verge_v.b : &s->side_v.b, &Z);
    vkCmdBindIndexBuffer(c, what == 0 ? s->road_i.b : what == 1 ? s->verge_i.b : s->side_i.b, 0, VK_INDEX_TYPE_UINT32);
    int n = s->n_road, h = here / ROAD_CHUNK;
    float far = what == 0 ? 2600 : what == 1 ? 150 : 520;
    int far_[256], n_far = 0;
    for (int k = 0; k < n; k++) {
        int q = (h + (k & 1 ? -(k + 1) / 2 : k / 2) + 2 * n) % n;
        const Track *t = &w->t[(q * ROAD_CHUNK + ROAD_CHUNK / 2) % w->n];
        V3 m = v3(t->x, t->y, t->z + (what == 2 ? 2 : 0)), d = sub(m, s->eye);
        if (dot(d, d) > far * far || !sees(s, m, 46)) continue;
        if (what == 2) {
            if (q < s->n_side && s->side_first[q + 1] > s->side_first[q]) draw(s, c, s->side_first[q + 1] - s->side_first[q], s->side_first[q], 0);
        } else if (what == 0 && dot(d, d) > 230 * 230) {
            far_[n_far++] = q;
        } else {
            int a = q * ROAD_CHUNK, b = a + ROAD_CHUNK > w->n ? w->n : a + ROAD_CHUNK, per = what ? s->verge_n : s->road_n;
            draw(s, c, (b - a) * per, a * per, 0);
        }
    }
    if (!n_far) return;
    vkCmdBindIndexBuffer(c, s->road_far_i.b, 0, VK_INDEX_TYPE_UINT32);
    for (int i = 0; i < n_far; i++) {
        int a = far_[i] * ROAD_CHUNK, b = a + ROAD_CHUNK > w->n ? w->n : a + ROAD_CHUNK;
        draw(s, c, (b - a) / 4 * 24, a / 4 * 24, 0);
    }
}

// A plant: its picture on three pieces, one above the other, each only as
// wide as the plant is there (s->hull): the empty corners of a rectangle
// would cost as much to draw as the leaves.
static VPlant *one_plant(Scene *s, VPlant *v, float x, float y, float z, float scale, int sp, float d, float dx, float dy, float sun, float sky, float solid) {
    const float *t = &s->species[sp * 36];
    int views = (int)t[2];
    float a = atan2f(-dy, -dx) / (2 * PI) * (views == 2 ? 4 : views);
    a += 16;
    int k = (int)a;
    float f = a - k;
    if (f > 0.5f && d > PLANT_FAR) k++;                  // one picture: the nearer of the two
    const float *p = t + 4 + 4 * (k % views), *q = t + 4 + 4 * ((k + 1) % views);
    float hw = t[0] * scale * 0.5f, h = t[1] * scale, rx = dy / d * hw, ry = -dx / d * hw;       // to the right, seen from the eye
    uint8_t c[4] = {u8(sun), u8(sky), u8(smooth(0.25f, 0.75f, f)), u8(solid)};
    for (int i = 0; i < 4; i++) {
        const float *e = s->hull[sp][i];                 // height, half width
        for (int side = 0; side < 2; side++, v++) {
            float w = side ? e[1] : -e[1], u = 0.5f + 0.5f * w, r = 1 - e[0];
            v->p[0] = x + rx * w; v->p[1] = y + ry * w; v->p[2] = z + h * e[0];
            v->t[0] = u16(p[0] + p[2] * u); v->t[1] = u16(p[1] + p[3] * r);
            v->t[2] = u16(q[0] + q[2] * u); v->t[3] = u16(q[1] + q[3] * r);
            memcpy(v->c, c, 4);
        }
    }
    return v;
}

typedef struct { float d; int i; float solid; } Seen;

static int nearer(const void *a, const void *b) {
    float d = ((const Seen *)a)->d - ((const Seen *)b)->d;
    return d > 0 ? 1 : d < 0 ? -1 : 0;
}

static void draw_plants(Scene *s, VkCommandBuffer c, int here) {
    const World *w = s->w;
    static Seen list[MAX_PLANTS];
    int n = 0;
    // tufts of grass on the verge, near by (their numbers are negative)
    float from = here - 6, to = here + 42;
    for (int side = -1; side < 2; side++) {                // the lap's end wraps
        float a = from + side * w->n, b = to + side * w->n;
        if (b < 0 || a > w->n) continue;
        int lo = 0, hi = w->n_tufts;
        while (lo < hi) { int m = (lo + hi) / 2; if (w->tufts[m].station < a) lo = m + 1; else hi = m; }
        for (int i = lo; i < w->n_tufts && w->tufts[i].station < b && n < MAX_PLANTS; i++) {
            const Tuft *p = &w->tufts[i];
            float dx = p->x - s->eye.x, dy = p->y - s->eye.y, d = sqrtf(dx * dx + dy * dy);
            if (d > 75 || d < 0.5f || dx * s->f.x + dy * s->f.y < -1 || !sees(s, v3(p->x, p->y, p->z), 1.2f)) continue;
            list[n++] = (Seen){d, -1 - i, smooth(75, 45, d)};
        }
    }
    // trees and bushes, square by square
    int ci = (int)(s->eye.y / 96), cj = (int)(s->eye.x / 96);
    for (int i = ci - 7; i <= ci + 7; i++)
        for (int j = cj - 7; j <= cj + 7; j++) {
            if (i < 0 || j < 0 || i > 31 || j > 31) continue;
            int k = i * 32 + j;
            if (!sees(s, v3(j * 96.0f + 48, i * 96.0f + 48, (s->land_z0[k] + s->land_z1[k]) / 2 + 10), 80 + (s->land_z1[k] - s->land_z0[k]) / 2)) continue;
            for (int q = w->plant_first[k]; q < w->plant_first[k + 1] && n < MAX_PLANTS; q++) {
                const Plant *p = &w->plants[q];
                int sp = (int)p->species, bush = sp >= 7;
                float dx = p->x - s->eye.x, dy = p->y - s->eye.y, d2 = dx * dx + dy * dy;
                float far = bush ? 110 : 640;
                if (d2 > far * far || d2 < 0.8f) continue;
                // with distance fewer of them are drawn, by a rule that stays the same
                float d = sqrtf(d2), lot = ((q * 2654435761u) >> 8) * (1.0f / 16777216), keep = bush ? 1 : 1 - 0.70f * smooth(180, 600, d);
                if (lot > keep) continue;
                float h = s->species[sp * 36 + 1] * p->scale;
                if (!sees(s, v3(p->x, p->y, p->z + h * 0.5f), h * 0.62f)) continue;
                list[n++] = (Seen){d, q, fminf(smooth(far, far * 0.75f, d), clampf((keep - lot) * 12, 0, 1))};
            }
        }
    s->plants = n;
    if (!n) return;
    qsort(list, n, sizeof list[0], nearer);                // what is in front hides what is behind
    VkDeviceSize at;
    VPlant *v = dyn(s, (size_t)n * PLANT_V * sizeof(VPlant), &at);
    if (!v) return;
    int close = 0;
    for (int i = 0; i < n; i++) {
        const Seen *e = &list[i];
        if (e->d <= PLANT_FAR) close = i + 1;
        if (e->i < 0) {
            int q = -1 - e->i;
            const Tuft *p = &w->tufts[q];
            v = one_plant(s, v, p->x, p->y, p->z, p->scale, (int)p->species, e->d, p->x - s->eye.x, p->y - s->eye.y, s->tuft_sun[q], s->tuft_sky[q], e->solid);
        } else {
            const Plant *p = &w->plants[e->i];
            v = one_plant(s, v, p->x, p->y, p->z, p->scale, (int)p->species, e->d, p->x - s->eye.x, p->y - s->eye.y, s->plant_sun[e->i], s->plant_sky[e->i], e->solid);
        }
    }
    bind(s, c, s->p_plant, s->d_plant);
    vkCmdBindVertexBuffers(c, 0, 1, &s->dyn[s->frame].b, &at);
    vkCmdBindIndexBuffer(c, s->plant_i.b, 0, VK_INDEX_TYPE_UINT32);
    if (close) draw(s, c, close * PLANT_I, 0, 0);
    if (n > close) {
        vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_GRAPHICS, s->p_plantfar);
        draw(s, c, (n - close) * PLANT_I, close * PLANT_I, 0);
    }
}

typedef struct { float rgb[3], metal, rough, coat, flakes; } Paint;
static const Paint PAINT[12] = {
    {{0.480f, 0.008f, 0.008f}, 0.40f, 0.30f, 1.0f, 0.8f},        // the player's: red
    {{0.560f, 0.565f, 0.570f}, 0.80f, 0.34f, 1.0f, 0.6f},        // silver
    {{0.700f, 0.080f, 0.300f}, 0.20f, 0.34f, 1.0f, 0.5f},        // pink
    {{0.010f, 0.110f, 0.480f}, 0.45f, 0.32f, 1.0f, 0.9f},        // blue
    {{0.720f, 0.710f, 0.680f}, 0.05f, 0.42f, 0.9f, 0.0f},        // white
    {{0.800f, 0.210f, 0.010f}, 0.30f, 0.34f, 1.0f, 0.8f},        // orange
    {{0.030f, 0.360f, 0.130f}, 0.35f, 0.34f, 1.0f, 0.8f},        // green
    {{0.230f, 0.050f, 0.420f}, 0.45f, 0.34f, 1.0f, 0.7f},        // violet
    {{0.840f, 0.500f, 0.010f}, 0.05f, 0.40f, 1.0f, 0.0f},        // yellow
    {{0.050f, 0.450f, 0.520f}, 0.20f, 0.36f, 1.0f, 0.4f},        // turquoise
    {{0.300f, 0.560f, 0.360f}, 0.05f, 0.38f, 1.0f, 0.2f},        // mint
    {{0.560f, 0.040f, 0.030f}, 0.10f, 0.38f, 1.0f, 0.0f},        // brick red
};
// what is written on it, and what is written on
static const float SKIN[4][3] = {{0.70f, 0.69f, 0.66f}, {0.62f, 0.12f, 0.30f}, {0.020f, 0.160f, 0.420f}, {0.760f, 0.480f, 0.030f}};
static const float INK[4][3] = {{0.42f, 0.030f, 0.020f}, {0.020f, 0.080f, 0.200f}, {0.66f, 0.65f, 0.62f}, {0.040f, 0.060f, 0.040f}};

static Pose pose(float x, float y, float z, float head, float pitch, float roll) {
    Pose q;
    float c = cosf(head), s = sinf(head);
    q.fwd = norm(v3(c, s, pitch));
    V3 left = norm(v3(-s, c, roll));
    q.up = norm(cross(q.fwd, left));
    q.right = cross(q.fwd, q.up);
    q.p = v3(x, y, z);
    return q;
}

// Turned over: about its length by `flip`, about its width by `flop`, round a point `mid` above the ground.
static void tilt(Pose *q, float flip, float flop, float mid) {
    if (flip == 0 && flop == 0) return;
    Turn a = {q->right, q->fwd, q->up}, f = about_y(flip), n = about_x(-flop), b = turns(&f, &n), m = turns(&a, &b);
    V3 c = add(q->p, mul(q->up, mid));
    q->right = m.x; q->fwd = m.y; q->up = m.z;
    q->p = sub(c, mul(q->up, mid));
}

static void rows(CarPush *k, V3 x, V3 y, V3 z, V3 t) {
    float m[3][4] = {{x.x, y.x, z.x, t.x}, {x.y, y.y, z.y, t.y}, {x.z, y.z, z.z, t.z}};
    memcpy(k->r, m, sizeof m);
}

static void material(CarPush *k, int m, const Paint *p, int livery, float brake, float lamps, float sun, float sky, float dirt) {
    static const float M[22][7] = {      // rgb, metal, rough, coat, glow
        {0}, {0.020f, 0.020f, 0.021f, 0, 0.55f, 0, 0}, {0.004f, 0.005f, 0.006f, 0, 0.05f, 1.6f, 0}, {0.013f, 0.013f, 0.013f, 0, 0.85f, 0, 0},
        {0.30f, 0.30f, 0.31f, 0.9f, 0.28f, 0.4f, 0}, {0.9f, 0.95f, 1.0f, 0, 0.1f, 1, 1.4f}, {0.75f, 0.012f, 0.006f, 0, 0.1f, 1, 0.9f},
        {0.6f, 0.22f, 0.01f, 0, 0.1f, 1, 0.1f}, {0.006f, 0.006f, 0.006f, 0, 0.9f, 0, 0}, {0.016f, 0.016f, 0.018f, 0.2f, 0.30f, 0.9f, 0},
        {0.40f, 0.39f, 0.38f, 0.9f, 0.35f, 0, 0},
        {0.62f, 0.61f, 0.58f, 0, 0.45f, 0.25f, 0}, {0.42f, 0.03f, 0.02f, 0, 0.5f, 0.2f, 0}, {0.60f, 0.59f, 0.55f, 0, 0.5f, 0.3f, 0},
        {0.500f, 0.235f, 0.130f, 0, 0.55f, 0.10f, 0.02f}, {0.72f, 0.74f, 0.80f, 0, 0.85f, 0, 0}, {0.010f, 0.36f, 0.42f, 0, 0.7f, 0, 0},      // skin, his shirt, her top
        {0.860f, 0.520f, 0.130f, 0.10f, 0.42f, 0.12f, 0.03f}, {0.040f, 0.022f, 0.012f, 0.1f, 0.40f, 0.25f, 0},                           // her hair, his
        {0.330f, 0.150f, 0.055f, 0, 0.45f, 0.35f, 0}, {0.018f, 0.018f, 0.022f, 0, 0.9f, 0, 0}, {0.55f, 0.025f, 0.045f, 0, 0.35f, 0.4f, 0}};   // leather, cloth, lips
    if (m == 0) {
        memcpy(k->base, p->rgb, 12); k->base[3] = p->metal;
        k->surf[0] = p->rough; k->surf[1] = p->coat; k->surf[2] = 0; k->more[1] = p->flakes;
    } else {
        memcpy(k->base, M[m], 16);
        if (m == 11) memcpy(k->base, SKIN[livery & 3], 12);
        if (m == 12) memcpy(k->base, livery < 0 ? (p->rgb[1] > 0.3f ? INK[1] : SKIN[0]) : INK[livery & 3], 12);
        k->surf[0] = M[m][4]; k->surf[1] = M[m][5]; k->surf[2] = M[m][6]; k->more[1] = 0;
        if (m == 6) k->surf[2] = 0.7f + 7.5f * brake + 1.5f * lamps;
        if (m == 5) k->surf[2] = 1.2f + 7 * lamps;
    }
    k->surf[3] = sun; k->more[0] = sky; k->more[2] = m == 2 || m == 5 || m == 6 ? 0 : dirt; k->more[3] = 0;
}

static void draw_mesh(Scene *s, VkCommandBuffer c, const Mesh *m, CarPush *k, const Paint *p, int livery, float brake, float lamps, float sun, float sky, float dirt) {
    static const VkDeviceSize Z = 0;
    vkCmdBindVertexBuffers(c, 0, 1, &m->v.b, &Z);
    vkCmdBindIndexBuffer(c, m->i.b, 0, VK_INDEX_TYPE_UINT16);
    for (int i = 0; i < m->parts; i++) {
        material(k, m->part[i][0], p, livery, brake, lamps, sun, sky, dirt);
        push(s, c, k, sizeof *k);
        draw(s, c, m->part[i][2], m->part[i][1], 0);
    }
}

static float heavy_dirt(int kind) { return kind >= TRUCK ? 0.45f : 0.22f; }

static void light_around(Scene *s, float x, float y, float head, float *sun, float *sky) {
    *sun = *sky = 0;
    for (int i = 0; i < 5; i++) {
        float a, b, f = (i - 2) * 1.1f;
        light_at(s->w, x + cosf(head) * f + s->w->dir[0] * 1.2f, y + sinf(head) * f + s->w->dir[1] * 1.2f, &a, &b);
        *sun += a * 0.2f; *sky += b * 0.2f;
    }
}

// The two in it, and their hair.
static void draw_crew(Scene *s, VkCommandBuffer c, const Pose *q, float sun, float sky, const Look *k) {
    const Crew *w = &s->crew;
    if (!w->ready) return;
    Turn car = {q->right, q->fwd, q->up};
    CarPush p;
    for (int i = 0; i < CREW_PARTS; i++) {
        const CrewPart *a = &w->part[i];
        Turn m = turns(&car, &a->m);
        rows(&p, m.x, m.y, m.z, add(q->p, turn(&car, a->p)));
        draw_mesh(s, c, &s->crewm[a->mesh], &p, &PAINT[0], -1, 0, 0, sun, sky, 0);
    }
    VkDeviceSize at;
    HairV *v = dyn(s, LOCKS * LINKS * 4 * sizeof(HairV), &at);
    if (!v) return;
    V3 eye = unturn(&car, sub(s->eye, q->p));
    int her = crew_hair(w, eye, v, 0, LOCKS_HER), all = her + crew_hair(w, eye, v + her, LOCKS_HER, LOCKS);
    rows(&p, car.x, car.y, car.z, q->p);
    vkCmdBindVertexBuffers(c, 0, 1, &s->dyn[s->frame].b, &at);
    vkCmdBindIndexBuffer(c, s->quad_i.b, 0, VK_INDEX_TYPE_UINT32);
    for (int i = 0; i < 2; i++) {
        material(&p, i ? 18 : 17, &PAINT[0], -1, 0, 0, sun, sky, 0);
        push(s, c, &p, sizeof p);
        draw(s, c, (i ? all - her : her) / 4 * 6, (i ? her : 0) / 4 * 6, 0);
    }
}

// The phone's GPU gives up on a frame of much more than 70,000 triangles, and
// a knot of traffic alone could be that. So the traffic shares what the rest
// of the picture leaves: every car gets its plainest shape, then the nearest
// ones better shapes for as long as there is room.
#define MOST_TRIS 58000
#define MOST_OTHERS (N_TRAFFIC * 2)

typedef struct { const Other *o; int kind, detail; float x, y, z, head, pitch, roll, d2; } Seat;

static int mesh_tris(const Mesh *m) {
    int n = 0;
    for (int i = 0; i < m->parts; i++) n += m->part[i][2] / 3;
    return n;
}

static int other_tris(const Scene *s, int kind, int detail) {
    int n = mesh_tris(&s->body[kind][detail]);
    if (!detail) n += KIND[kind].wheel > 0.45f ? (kind >= TRACTOR ? 6 : 4) * mesh_tris(&s->wheel_t) : 4 * mesh_tris(&s->wheel_l);
    return n;
}

static int seat_nearer(const void *a, const void *b) {
    float d = ((const Seat *)a)->d2 - ((const Seat *)b)->d2;
    return d > 0 ? 1 : d < 0 ? -1 : 0;
}

static int seat(Scene *s, Seat *l, int n, const Other *o, int kind, float x, float y, float z, float head, float pitch, float roll) {
    V3 at = v3(x, y, z + KIND[kind].high * 0.5f), d = sub(at, s->eye);
    float d2 = dot(d, d);
    if (d2 > 700 * 700 || !sees(s, at, KIND[kind].hl + 1)) return n;
    l[n] = (Seat){o, kind, 2, x, y, z, head, pitch, roll, d2};
    return n + 1;
}

static int share_out(Scene *s, Seat *l, int n, int room) {
    qsort(l, n, sizeof *l, seat_nearer);
    for (int i = 0; i < n; i++) room -= other_tris(s, l[i].kind, 2);
    while (n && room < 0 && l[n - 1].d2 > 260 * 260) room += other_tris(s, l[--n].kind, 2);      // too much even so: the specks far away go
    for (int i = 0; i < n; i++) {
        float hl = KIND[l[i].kind].hl, near = hl * 0.8f + 11, mid = hl * 4 + 62;
        int want = l[i].d2 < near * near ? 0 : l[i].d2 < mid * mid ? 1 : 2, plain = other_tris(s, l[i].kind, 2);
        while (want < 2 && other_tris(s, l[i].kind, want) - plain > room) want++;
        l[i].detail = want;
        room -= other_tris(s, l[i].kind, want) - plain;
    }
    return n;
}

static void draw_other(Scene *s, VkCommandBuffer c, const Seat *e, const Look *k) {
    const Other *o = e->o;
    int kind = e->kind, far = e->detail;
    float x = e->x, y = e->y, z = e->z, head = e->head, sun, sky;
    const Kind *kd = &KIND[kind];
    light_around(s, x, y, head, &sun, &sky);
    CarPush p;
    Pose q = pose(x, y, z, head, e->pitch, e->roll);
    if (o->up > 0 && kind != TRAILER) tilt(&q, 6.2831853f * o->flips * (0.5f - 0.5f * cosf(clampf(o->loose / o->hop, 0, 1) * PI)), 0, kd->high * 0.4f);
    rows(&p, q.right, q.fwd, q.up, q.p);
    int livery = kind == VAN || kind == COACH ? -1 : o->paint % 4;
    const Paint *pt = &PAINT[o->paint % 12];
    draw_mesh(s, c, &s->body[kind][far], &p, pt, livery, o->brake, fmaxf(k->lamps, 0.25f), sun, sky, heavy_dirt(kind));
    if (far) return;
    // near by the wheels turn
    static const float EXTRA[2][3] = {{1.60f, -1.50f, -2.30f}, {-1.40f, -2.70f, -4.00f}};
    int big = kd->wheel > 0.45f, axles = kind >= TRACTOR ? 3 : 2;
    float size = kd->wheel / (big ? 0.50f : 0.383f), turn = -fmodf(o->loose > 0 ? 0 : fabsf(o->s) / kd->wheel, 2 * PI);
    V3 fy = add(mul(q.fwd, cosf(turn)), mul(q.up, sinf(turn))), fz = add(mul(q.up, cosf(turn)), mul(q.fwd, -sinf(turn)));
    for (int a = 0; a < axles; a++)
        for (int side = -1; side <= 1; side += 2) {
            float along = kind >= TRACTOR ? EXTRA[kind - TRACTOR][a] : a ? kd->axle_r : kd->axle_f;
            V3 m = add(q.p, add(mul(q.fwd, along), add(mul(q.right, side * kd->track), mul(q.up, kd->wheel))));
            if (big) {
                float wide = along < 0 ? 1.9f : 1.0f;            // twins behind
                rows(&p, mul(q.right, side * size * wide), mul(fy, size * side), mul(fz, size), m);
                draw_mesh(s, c, &s->wheel_t, &p, pt, -1, 0, 0, sun, sky * 0.8f, 0.5f);
            } else {
                rows(&p, mul(q.right, size), mul(fy, size), mul(fz, size), m);
                draw_mesh(s, c, side > 0 ? &s->wheel_r : &s->wheel_l, &p, pt, -1, 0, 0, sun, sky * 0.8f, 0.3f);
            }
        }
}

static void draw_cars(Scene *s, VkCommandBuffer c, const Car *car, const Look *k) {
    vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_GRAPHICS, s->p_car);
    vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_GRAPHICS, s->g.layout, 1, 1, &s->d_car, 0, NULL);
    CarPush p;
    float sun, sky, dirt = clampf(car->damage * 0.8f + 0.12f + 0.3f * k->wet, 0, 1);
    if (k->view != 1) {
        light_around(s, car->x, car->y, car->head, &sun, &sky);
        Pose q = pose(car->x, car->y, car->z, car->head, car->pitch, car->roll);
        q.p = add(q.p, mul(q.fwd, 0.1625f));
        tilt(&q, car->flip, car->flop, 0.60f);
        rows(&p, q.right, q.fwd, q.up, q.p);
        const Paint *pt = &PAINT[k->paint % 12];
        draw_mesh(s, c, &s->body[CABRIO][0], &p, pt, -1, car->brake > 0.05f ? 1 : 0, k->lamps, sun, sky, dirt);
        for (int i = 0; i < 4; i++) {
            const Wheel *w = &car->w[i];
            float a = i < 2 ? car->steer : 0;
            V3 f = add(mul(q.fwd, cosf(a)), mul(q.right, -sinf(a))), r = add(mul(q.right, cosf(a)), mul(q.fwd, sinf(a)));
            V3 o = add(q.p, add(mul(q.fwd, i < 2 ? 1.3995f : -1.3995f), mul(q.right, w->y > 0 ? -0.985f : 0.985f)));
            float z = car->fly > 0 ? -0.10f : clampf(w->ground - o.z, -0.11f, 0.10f);
            o = add(o, mul(q.up, z + 0.383f));
            float t = -w->turn;
            V3 y = add(mul(f, cosf(t)), mul(q.up, sinf(t))), u = add(mul(q.up, cosf(t)), mul(f, -sinf(t)));
            rows(&p, r, y, u, o);
            draw_mesh(s, c, w->y > 0 ? &s->wheel_l : &s->wheel_r, &p, pt, -1, 0, 0, sun, sky * 0.8f, dirt * 1.5f);
        }
        draw_crew(s, c, &q, sun, sky, k);
    }
    Seat l[MOST_OTHERS];
    int n = 0, own = s->tris;
    for (int i = 0; i < N_TRAFFIC; i++) {
        const Other *o = &car->other[i];
        if (!o->mark) continue;
        n = seat(s, l, n, o, o->kind, o->x, o->y, o->z, o->head, o->pitch, o->roll);
        if (KIND[o->kind].tail < 0) {
            float x, y;
            trailer_at(o, &x, &y);
            Ground a, b;                                // it lies on the road between its pin and its wheels
            float ch = cosf(o->trailer), sh = sinf(o->trailer);
            ground_at(s->w, x + ch * TRAILER_MID, y + sh * TRAILER_MID, o->i, &a);
            ground_at(s->w, x + ch * KIND[TRAILER].axle_r, y + sh * KIND[TRAILER].axle_r, o->i, &b);
            float len = TRAILER_MID - KIND[TRAILER].axle_r, pitch = (a.z - b.z) / len;
            n = seat(s, l, n, o, TRAILER, x, y, b.z - KIND[TRAILER].axle_r * pitch, o->trailer, pitch, -b.nx * sh + b.ny * ch);
        }
    }
    n = share_out(s, l, n, MOST_TRIS - own - (s->rest ? s->rest : 40000));
    for (int i = 0; i < n; i++) draw_other(s, c, &l[i], k);
}

// Shadows lie on the ground as it is: a grid over the square their picture shows.
#define SHADOW_GRID 9
static VPlant *one_shadow(Scene *s, VPlant *v, int kind, float x, float y, float z, float head, int hint) {
    const World *w = s->w;
    float a = (w->sun_az - (head - PI / 2)) / (2 * PI) * 32, span = s->span[kind];   // the sun as the car sees it (its nose is +y)
    a -= 32 * floorf(a / 32);
    int k0 = (int)a % 32, k1 = (k0 + 1) % 32, n = span > 20 ? SHADOW_GRID : 6;
    float f = a - (int)a, c = cosf(head), sn = sinf(head);
    V3 p[SHADOW_GRID + 1][SHADOW_GRID + 1];
    for (int i = 0; i <= n; i++)
        for (int j = 0; j <= n; j++) {
            float r = ((float)j / n - 0.5f) * span, l = ((float)i / n - 0.5f) * span;
            float px = x + r * sn + l * c, py = y - r * c + l * sn;
            Ground g;
            ground_at(w, px, py, hint, &g);
            p[i][j] = v3(px, py, g.z + 0.035f);
        }
    float strong = 1 - smooth(0.05f, 1.2f, z - p[n / 2][n / 2].z);
    uint8_t col[4] = {u8(f), u8(strong), 0, 0};
    float cols = 16, rowsn = 4 * ((KINDS + 1) / 2), cx = kind % 2 * 8, cy = kind / 2 * 4;
    for (int i = 0; i < n; i++)
        for (int j = 0; j < n; j++)
            for (int q = 0; q < 4; q++, v++) {
                int ii = i + (q > 1), jj = j + (q == 1 || q == 2);
                float u = (0.5f + (float)jj / n * 127) / 128, t = (0.5f + (float)ii / n * 127) / 128;
                memcpy(v->p, &p[ii][jj], 12);
                v->t[0] = u16((cx + k0 % 8 + u) / cols); v->t[1] = u16((cy + k0 / 8 + t) / rowsn);
                v->t[2] = u16((cx + k1 % 8 + u) / cols); v->t[3] = u16((cy + k1 / 8 + t) / rowsn);
                memcpy(v->c, col, 4);
            }
    return v;
}

static void draw_shadows(Scene *s, VkCommandBuffer c, const Car *car) {
    enum { MOST = 12 };
    VkDeviceSize at;
    VPlant *v0 = dyn(s, MOST * SHADOW_GRID * SHADOW_GRID * 4 * sizeof(VPlant), &at), *v = v0;
    if (!v0) return;
    int n = 1;
    v = one_shadow(s, v, CABRIO, car->x + cosf(car->head) * 0.1625f, car->y + sinf(car->head) * 0.1625f, car->z, car->head, car->g.i);
    for (int i = 0; i < N_TRAFFIC && n < MOST - 1; i++) {
        const Other *o = &car->other[i];
        V3 p = v3(o->x, o->y, o->z), d = sub(p, s->eye);
        if (!o->mark || dot(d, d) > 190 * 190) continue;
        if (sees(s, p, s->span[o->kind] * 0.6f)) v = one_shadow(s, v, o->kind, o->x, o->y, o->z, o->head, o->i), n++;
        if (KIND[o->kind].tail < 0) {
            float x, y;
            trailer_at(o, &x, &y);
            if (sees(s, v3(x, y, o->z), 18)) v = one_shadow(s, v, TRAILER, x, y, o->z, o->trailer, o->i), n++;
        }
    }
    bind(s, c, s->p_shadow, s->d_shadow);
    vkCmdBindVertexBuffers(c, 0, 1, &s->dyn[s->frame].b, &at);
    vkCmdBindIndexBuffer(c, s->quad_i.b, 0, VK_INDEX_TYPE_UINT32);
    draw(s, c, (v - v0) / 4 * 6, 0, 0);
}

static VSoft *flat(VSoft *v, V3 p, V3 a, V3 b, const uint8_t *c) {
    for (int i = 0; i < 4; i++) {
        float u = i == 1 || i == 2 ? 1 : -1, w = i > 1 ? 1 : -1;
        V3 q = add(p, add(mul(a, u), mul(b, w)));
        v[i] = (VSoft){{q.x, q.y, q.z}, {u * 0.5f + 0.5f, w * 0.5f + 0.5f}, {c[0], c[1], c[2], c[3]}};
    }
    return v + 4;
}

static int farther(const void *a, const void *b) {
    float d = ((const float *)b)[0] - ((const float *)a)[0];
    return d > 0 ? 1 : d < 0 ? -1 : 0;
}

static void draw_soft(Scene *s, VkCommandBuffer c, const Car *car, const Look *k) {
    VkDeviceSize at;
    // rubber
    VSoft *v0 = dyn(s, MAX_MARK * 4 * sizeof(VSoft), &at), *v = v0;
    if (v0) {
        for (int i = 0; i < MAX_MARK; i++) {
            Mark *m = &s->mark[i];
            if (!m->on) continue;
            V3 d = sub(m->b, s->eye);
            if (dot(d, d) > 140 * 140 || !sees(s, m->b, 2)) continue;
            V3 a = sub(m->b, m->a), n = mul(norm(cross(a, v3(0, 0, 1))), 0.125f);
            V3 q[4] = {sub(m->a, n), add(m->a, n), add(m->b, n), sub(m->b, n)};
            for (int j = 0; j < 4; j++, v++) *v = (VSoft){{q[j].x, q[j].y, q[j].z + 0.012f}, {j == 1 || j == 2 ? 1 : -1, 0}, {10, 10, 11, u8(m->k)}};
        }
        if (v > v0) {
            bind(s, c, s->p_mark, s->d_puff);
            vkCmdBindVertexBuffers(c, 0, 1, &s->dyn[s->frame].b, &at);
            vkCmdBindIndexBuffer(c, s->quad_i.b, 0, VK_INDEX_TYPE_UINT32);
            draw(s, c, (v - v0) / 4 * 6, 0, 0);
        }
    }
    v = v0 = dyn(s, (MAX_SOFT + 280) * 4 * sizeof(VSoft), &at);
    if (!v0) return;
    static float order[MAX_SOFT][2];
    for (int i = 0; i < s->soft_n; i++) order[i][0] = dot(sub(s->soft[i].p, s->eye), s->f), order[i][1] = i;
    qsort(order, s->soft_n, sizeof order[0], farther);
    float ex = s->exposure / 2;
    for (int i = 0; i < s->soft_n; i++) {
        if (order[i][0] < 0.6f) continue;
        Soft *p = &s->soft[(int)order[i][1]];
        float f = p->age / p->life, near = smooth(0.6f, 2.5f, order[i][0]);
        if (p->kind == 0) {
            float ca = cosf(p->spin + p->age * 0.5f) * p->size, sa = sinf(p->spin + p->age * 0.5f) * p->size;
            uint8_t col[4] = {u8(sqrtf(p->rgb[0] * ex * 0.25f)), u8(sqrtf(p->rgb[1] * ex * 0.25f)), u8(sqrtf(p->rgb[2] * ex * 0.25f)),
                u8(p->a * (1 - f) * (1 - f * 0.3f) * smooth(0, 0.12f, f) * near)};
            v = flat(v, p->p, add(mul(s->r, ca), mul(s->u, sa)), add(mul(s->r, -sa), mul(s->u, ca)), col);
        } else {
            uint8_t col[4] = {u8(p->kind == 1 ? 1 : sqrtf(p->rgb[0] * 0.25f)), u8(p->kind == 1 ? p->rgb[1] : sqrtf(p->rgb[1] * 0.25f)),
                u8(p->kind == 1 ? p->rgb[2] : sqrtf(p->rgb[2] * 0.25f)), u8((1 - f * f) * near)};
            V3 dir = sub(p->v, v3(cosf(car->head) * car->vx * 0.6f, sinf(car->head) * car->vx * 0.6f, 0));
            V3 a = norm(dir), b = norm(cross(a, s->f));
            v = flat(v, p->p, mul(b, p->size * 2.2f), mul(a, p->kind == 1 ? p->size + sqrtf(dot(dir, dir)) * 0.016f : p->size * 2), col);
        }
    }
    // the turbo: flames out of both pipes
    if (car->turbo > 0 && k->view != 1 && car->fly <= 0) {
        Pose q = pose(car->x, car->y, car->z, car->head, car->pitch, car->roll);
        V3 look = norm(sub(s->eye, q.p));
        for (int i = 0; i < 6; i++) {
            float side = i % 2 ? 0.63f : -0.63f, n = 0.75f + 0.5f * rnd(s), l = (i < 2 ? 0.75f : i < 4 ? 0.45f : 0.24f) * n * fminf(1, car->turbo * 2 + 0.3f);
            static const uint8_t HUE[3][4] = {{255, 70, 10, 150}, {255, 170, 40, 220}, {170, 215, 255, 255}};
            V3 p = add(q.p, add(mul(q.right, side), add(mul(q.up, 0.21f), mul(q.fwd, -1.93f - l))));
            V3 a = mul(norm(cross(q.fwd, look)), (i < 2 ? 0.19f : i < 4 ? 0.13f : 0.07f) * n);
            v = flat(v, p, a, mul(q.fwd, l * 1.15f), HUE[i / 2]);
            v = flat(v, p, mul(q.up, (i < 2 ? 0.19f : 0.10f) * n), mul(q.right, (i < 2 ? 0.19f : 0.10f) * n), HUE[i / 2]);
        }
    }
    // rain or snow: drops in a box round the eye that wraps, streaked by the speed past them
    if (k->rain > 0.02f) {
        V3 go = v3(car->vx * cosf(car->head) - car->vy * sinf(car->head), car->vx * sinf(car->head) + car->vy * cosf(car->head), 0);
        int snow = k->snow > 0.3f, n = (int)(240 * k->rain);
        float fall = snow ? 1.6f : 8.5f, box = 14;
        V3 past = v3(-go.x + 1.5f, -go.y + 0.6f, -fall);
        for (int i = 0; i < n; i++) {
            float h1 = fmodf(i * 0.61803f, 1), h2 = fmodf(i * 0.75488f, 1), h3 = fmodf(i * 0.56984f, 1);
            float x = h1 * box + 1.5f * s->t, y = h2 * box + 0.6f * s->t, z = h3 * box - fall * s->t;
            V3 p = v3(x - s->eye.x, y - s->eye.y, z - s->eye.z);
            p = v3(p.x - box * floorf(p.x / box) - box / 2, p.y - box * floorf(p.y / box) - box / 2, p.z - box * floorf(p.z / box) - box / 2);
            p = add(p, add(s->eye, mul(s->f, 5)));
            float d = dot(sub(p, s->eye), s->f);
            if (d < 0.9f || !sees(s, p, 0.5f)) continue;
            V3 a = mul(past, snow ? 0.012f : 0.016f), b = norm(cross(past, s->f));
            float w = snow ? 0.030f : 0.0065f;
            if (snow) a = add(a, mul(norm(past), 0.03f));
            uint8_t g = snow ? 135 : 110, col[4] = {g, g, (uint8_t)(g + 8), u8((snow ? 0.9f : 0.34f) * smooth(0.9f, 2.5f, d))};
            v = flat(v, p, mul(b, w + d * 0.0006f), a, col);
        }
    }
    if (v == v0) return;
    bind(s, c, s->p_soft, s->d_puff);
    vkCmdBindVertexBuffers(c, 0, 1, &s->dyn[s->frame].b, &at);
    vkCmdBindIndexBuffer(c, s->quad_i.b, 0, VK_INDEX_TYPE_UINT32);
    draw(s, c, (v - v0) / 4 * 6, 0, 0);
}

static void begin(VkCommandBuffer c, VkRenderPass p, const Target *t, int depth, int w, int h) {
    VkClearValue cv[2] = {{.color = {{0, 0, 0, 0}}}, {.depthStencil = {0, 0}}};
    VkRenderPassBeginInfo bi = {.sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO, .renderPass = p, .framebuffer = t->fb,
        .renderArea = {{0, 0}, {w, h}}, .clearValueCount = depth ? 2 : 0, .pClearValues = cv};
    vkCmdBeginRenderPass(c, &bi, VK_SUBPASS_CONTENTS_INLINE);
    VkViewport vp = {0, 0, w, h, 0, 1};
    VkRect2D sc = {{0, 0}, {w, h}};
    vkCmdSetViewport(c, 0, 1, &vp);
    vkCmdSetScissor(c, 0, 1, &sc);
}

void scene_draw(Scene *s, const Car *car, const Look *k) {
    double t0 = now_ms();
    int n = s->frame;
    if (s->busy[n]) {                      // nobody took it
        VK(vkWaitForFences(s->g.dev, 1, &s->fence[n], 1, 5000000000ull));
        s->busy[n] = 0;
    }
    s->dyn_at = 0; s->tris = s->draws = 0;
    // keep the time: draw fewer pixels when the frame before took too long
    if (k->target_ms > 0) {
        if (s->gpu_ms > k->target_ms * 1.02f) s->scale -= clampf((s->gpu_ms / k->target_ms - 1) * 0.12f, 0.004f, 0.05f);
        else if (s->gpu_ms < k->target_ms * 0.93f) s->scale += 0.006f;
        s->scale = clampf(s->scale, 0.62f, 1);
    } else s->scale = 1;
    s->vw = (int)(s->sw * s->scale / 8 + 0.5f) * 8; s->vh = (int)(s->sh * s->scale / 8 + 0.5f) * 8;
    if (s->vw > s->sw) s->vw = s->sw;
    if (s->vh > s->sh) s->vh = s->sh;
    const World *w = s->w;
    Frame F;
    memset(&F, 0, sizeof F);
    matrices(s, &F);
    float ex = s->exposure, over = k->overcast;
    F.eye[0] = s->eye.x; F.eye[1] = s->eye.y; F.eye[2] = s->eye.z; F.eye[3] = fmodf(s->t, 1000);
    memcpy(F.sun, w->dir, 12);
    F.sun[3] = 0.000115f + 0.00055f * over + 0.0012f * k->snow * k->rain;
    for (int i = 0; i < 3; i++) {
        F.sunc[i] = w->sun[i] / PI * ex;
        float grey = (w->sky[0] + w->sky[1] + w->sky[2]) / 3 * 1.15f;
        F.skyc[i] = mixf(w->sky[i], grey, over) / PI * ex * (1.30f + 0.25f * over);
        float fg = (w->fog[0] + w->fog[1] + w->fog[2]) / 3 * 1.05f;
        F.fog[i] = mixf(w->fog[i], fg, over) * ex;
        F.fogs[i] = mixf(w->fogs[i], fg, over) * ex;
    }
    F.sunc[3] = k->wet; F.skyc[3] = over; F.fog[3] = ex; F.fogs[3] = k->snow;
    F.car[0] = car->x; F.car[1] = car->y; F.car[2] = car->z;
    F.lamp[0] = cosf(car->head); F.lamp[1] = sinf(car->head); F.lamp[2] = k->lamps * 0.9f; F.lamp[3] = car->brake;
    memcpy(s->ubo[n].p, &F, sizeof F);

    VkCommandBuffer c = s->cmd[n];
    VkCommandBufferBeginInfo bi = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    VK(vkBeginCommandBuffer(c, &bi));
    static const VkDeviceSize Z = 0;
    Ground eye;
    ground_at(w, s->eye.x, s->eye.y, car->g.i, &eye);

    begin(c, s->pass_scene, &s->scene, 1, s->vw, s->vh);
    vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_GRAPHICS, s->g.layout, 0, 1, &s->d_frame[n], 0, NULL);
    int t_[8];
    static int skip = -1;
    if (skip < 0) skip = getenv("DRIVE_SKIP") ? atoi(getenv("DRIVE_SKIP")) : 0;     // for measuring
    if (!(skip & 1)) draw_cars(s, c, car, k);
    t_[0] = s->tris;
    if (!(skip & 2)) draw_road(s, c, eye.i, 0);
    t_[1] = s->tris;
    if (!(skip & 4)) draw_road(s, c, eye.i, 1), draw_road(s, c, eye.i, 2);
    t_[2] = s->tris;
    if (!(skip & 8)) draw_land(s, c);
    t_[3] = s->tris;
    if (getenv("DRIVE_TRIS") && *getenv("DRIVE_TRIS")) fprintf(stderr, "rest %d cars %d road %d verge+things %d land %d\n", s->rest, t_[0], t_[1] - t_[0], t_[2] - t_[1], t_[3] - t_[2]);
    if (!(skip & 16)) {
        bind(s, c, s->p_sea, s->d_sea);
        vkCmdBindVertexBuffers(c, 0, 1, &s->sea_v.b, &Z);
        vkCmdBindIndexBuffer(c, s->sea_i.b, 0, VK_INDEX_TYPE_UINT16);
        draw(s, c, s->sea_n, 0, 0);
    }
    if (!(skip & 32)) draw_plants(s, c, eye.i);
    if (!(skip & 64)) {
    bind(s, c, s->p_sky, s->d_sky);
    vkCmdBindVertexBuffers(c, 0, 1, &s->sky_v.b, &Z);
    vkCmdBindIndexBuffer(c, s->sky_i.b, 0, VK_INDEX_TYPE_UINT16);
    draw(s, c, s->sky_n, 0, 0);
    }
    draw_shadows(s, c, car);
    draw_soft(s, c, car, k);
    s->rest = s->tris - t_[0];
    vkCmdEndRenderPass(c);

    float v = hypotf(car->vx, car->vy), sun = s->sunvis * (1 - over);
    float sx = clampf(s->sx, -1, 2), sy = clampf(s->sy, -1, 2), kx = (float)s->vw / s->sw, ky = (float)s->vh / s->sh;
    float pg[4][4] = {{1.0f / OUT_W, 1.0f / OUT_H}, {sx, sy, sun}, {0}, {0, 0, kx, ky}};
    begin(c, s->pass_post, &s->glow, 0, s->glow.img.w, s->glow.img.h);
    bind(s, c, s->p_glow, s->d_glow);
    push(s, c, pg, sizeof pg);
    vkCmdDraw(c, 3, 1, 0, 0);
    vkCmdEndRenderPass(c);
    float free = s->sunfree * sun * (s->sx > -0.1f && s->sx < 1.1f && s->sy > -0.1f && s->sy < 1.1f);
    float pl[6][4] = {{1.0f / s->sw, 1.0f / s->sh, k->view == 2 ? 0 : smooth(12, 72, v) * (car->turbo > 0 ? 1.7f : 1), fmodf(s->t * 7.31f, 10)},
        {clampf(s->sx, 0, 1), clampf(s->sy, 0, 1), free, k->flash},
        {k->fade[0], k->fade[1], k->fade[2], k->fade[3]}, {0.5f, 0.55f, kx, ky}, {s->grade[0], s->grade[1], s->grade[2], s->grade[3]}, {s->grade[4], s->grade[5], s->grade[6], 0}};
    begin(c, s->pass_out, &s->out[n], 0, OUT_W, OUT_H);
    bind(s, c, s->p_lens, s->d_lens);
    push(s, c, pl, sizeof pl);
    vkCmdDraw(c, skip & 128 ? 0 : 3, 1, 0, 0);
    vkCmdEndRenderPass(c);
    if (!s->direct) {
        VkBufferImageCopy r = {.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, .imageExtent = {OUT_W, OUT_H, 1}};
        vkCmdCopyImageToBuffer(c, s->out[n].img.i, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, s->read[n].b, 1, &r);
    }
    VK(vkEndCommandBuffer(c));
    VK(vkResetFences(s->g.dev, 1, &s->fence[n]));
    VkSubmitInfo si = {.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &c};
    VK(vkQueueSubmit(s->g.q, 1, &si, s->fence[n]));
    s->busy[n] = 1;
    s->frame = (n + 1) % FRAMES;
    s->cpu_ms = now_ms() - t0;
}

const uint8_t *scene_take(Scene *s, int *pitch) {
    int n = s->frame;                      // the one that will be drawn into next is the oldest
    if (!s->busy[n]) return NULL;
    double t0 = now_ms();
    VK(vkWaitForFences(s->g.dev, 1, &s->fence[n], 1, 5000000000ull));
    double t1 = now_ms();
    s->wait_ms = t1 - t0;
    // the GPU was busy all the time if we had to wait for it
    float took = (float)(t1 - s->last_done);
    if (s->wait_ms < 1) took -= 1;
    s->last_done = t1;
    s->gpu_ms += (clampf(took, 0, 100) - s->gpu_ms) * 0.25f;
    s->busy[n] = 0;
    *pitch = s->direct ? (int)s->out_at[n].rowPitch : OUT_W * 4;
    return s->direct ? (uint8_t *)s->out_p[n] + s->out_at[n].offset : s->read[n].p;
}

int scene_tris(const Scene *s) { return s->tris; }

void scene_stats(Scene *s, char *out, int n) {
    snprintf(out, n, "%dx%d, %d triangles, %d draws, %d plants, record %.1f ms, wait %.1f ms, exposure %.2f", s->vw, s->vh, s->tris, s->draws, s->plants, s->cpu_ms, s->wait_ms, s->exposure);
}
