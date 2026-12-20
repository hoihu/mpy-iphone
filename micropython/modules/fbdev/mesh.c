// A small flat-shaded 3D mesh renderer for fbdev (included by fbdev.c), for
// models of a few hundred faces drawn every frame, such as the player's car
// in NEON DRIVE (app/neon_car.py).
//
//   fb.mesh(verts, groups, mats, faces, colors, flags, light, cam, out)
//
// verts   array('f'): x, y, z of each vertex (model space)
// groups  bytes: for each vertex, which matrix moves it (parts that move on
//         their own, such as wheels, are groups of their own)
// mats    array('f'): 12 per group, a 3x4 row-major matrix from model space
//         to camera space (x right, y up, z away from the camera)
// faces   array('H'): 4 vertex indices per face, a triangle repeating its
//         third; front-facing when (B - A) x (C - A) points at the camera
// colors  array('I'): 0xAARRGGBB per face, alpha 0 meaning opaque
// flags   bytes per face: 1 unlit (lights, glass), 2 two-sided
// light   array('f'): unit vector toward the light (camera space), ambient
// cam     array('f'): focal length in pixels, centre x, centre y, near z
// out     array('f'), written: screen x, y and scale (pixels per unit) of
//         every vertex, 0 scale when it is behind the near plane; faceless
//         vertices serve as anchors for things drawn after the mesh
//
// Faces are culled, lit by their normal, sorted far to near and filled.
// Returns the number of faces drawn.

typedef struct {
    float depth;
    int face;
    uint32_t rgb;
    int alpha;
} mesh_face_t;

static int mesh_cmp(const void *a, const void *b) {
    float da = ((const mesh_face_t *)a)->depth, db = ((const mesh_face_t *)b)->depth;
    return da < db ? 1 : (da > db ? -1 : 0);
}

static mp_obj_t fbdev_mesh(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    size_t nv3, nm, nl, nc, nout;
    const float *v = float_array(args[1], &nv3, 0);
    mp_buffer_info_t gb, fcb, cb, flb;
    mp_get_buffer_raise(args[2], &gb, MP_BUFFER_READ);
    const float *mats = float_array(args[3], &nm, 0);
    mp_get_buffer_raise(args[4], &fcb, MP_BUFFER_READ);
    mp_get_buffer_raise(args[5], &cb, MP_BUFFER_READ);
    mp_get_buffer_raise(args[6], &flb, MP_BUFFER_READ);
    const float *light = float_array(args[7], &nl, 0);
    const float *cam = float_array(args[8], &nc, 0);
    float *out = float_array(args[9], &nout, 1);
    size_t nv = nv3 / 3, nf = fcb.len / 8, ng = nm / 12;
    if (fcb.typecode != 'H' || (cb.typecode != 'I' && cb.typecode != 'L') || nl < 4 || nc < 4
        || gb.len < nv || cb.len / 4 < nf || flb.len < nf || nout < nv * 3) {
        mp_raise_ValueError(MP_ERROR_TEXT("mesh: bad arrays"));
    }
    const uint8_t *groups = gb.buf, *flags = flb.buf;
    const uint16_t *faces = fcb.buf;
    const uint32_t *colors = cb.buf;
    float F = cam[0], ccx = cam[1], ccy = cam[2], near = cam[3];
    float lx = light[0], ly = light[1], lz = light[2], amb = light[3];

    float *cs = malloc(nv * 3 * sizeof(float) + nf * sizeof(mesh_face_t));
    if (cs == NULL) mp_raise_OSError(MP_ENOMEM);
    mesh_face_t *list = (mesh_face_t *)(cs + nv * 3);

    for (size_t i = 0; i < nv; i++) {
        size_t g = groups[i] < ng ? groups[i] : 0;
        const float *m = mats + g * 12;
        float x = v[i * 3], y = v[i * 3 + 1], z = v[i * 3 + 2];
        float X = m[0] * x + m[1] * y + m[2] * z + m[3];
        float Y = m[4] * x + m[5] * y + m[6] * z + m[7];
        float Z = m[8] * x + m[9] * y + m[10] * z + m[11];
        cs[i * 3] = X;
        cs[i * 3 + 1] = Y;
        cs[i * 3 + 2] = Z;
        if (Z > near) {
            float k = F / Z;
            out[i * 3] = ccx + X * k;
            out[i * 3 + 1] = ccy - Y * k;
            out[i * 3 + 2] = k;
        } else {
            out[i * 3] = ccx;
            out[i * 3 + 1] = ccy;
            out[i * 3 + 2] = 0;
        }
    }

    size_t n = 0;
    for (size_t f = 0; f < nf; f++) {
        const uint16_t *q = faces + f * 4;
        if (q[0] >= nv || q[1] >= nv || q[2] >= nv || q[3] >= nv) continue;
        const float *A = cs + q[0] * 3, *B = cs + q[1] * 3, *C = cs + q[2] * 3, *D = cs + q[3] * 3;
        if (A[2] <= near || B[2] <= near || C[2] <= near || D[2] <= near) continue;
        float ux = B[0] - A[0], uy = B[1] - A[1], uz = B[2] - A[2];
        float wx = C[0] - A[0], wy = C[1] - A[1], wz = C[2] - A[2];
        float nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx;
        if (nx * A[0] + ny * A[1] + nz * A[2] >= 0) {
            if (!(flags[f] & 2)) continue;     // facing away
            nx = -nx; ny = -ny; nz = -nz;
        }
        uint32_t c = colors[f];
        uint32_t rgb = c & 0xffffff;
        if (!(flags[f] & 1)) {
            float len = sqrtf(nx * nx + ny * ny + nz * nz);
            float d = len > 0 ? (nx * lx + ny * ly + nz * lz) / len : 0;
            float k = amb + (1.0f - amb) * (d > 0 ? d : 0);
            uint32_t r = (uint32_t)(((c >> 16) & 0xff) * k), gg = (uint32_t)(((c >> 8) & 0xff) * k);
            uint32_t b = (uint32_t)((c & 0xff) * k);
            rgb = ((r > 255 ? 255 : r) << 16) | ((gg > 255 ? 255 : gg) << 8) | (b > 255 ? 255 : b);
        }
        list[n].depth = (A[2] + B[2] + C[2] + D[2]) * 0.25f;
        list[n].face = (int)f;
        list[n].rgb = rgb;
        list[n].alpha = (c >> 24) ? (int)(c >> 24) : 255;
        n++;
    }
    qsort(list, n, sizeof(mesh_face_t), mesh_cmp);
    for (size_t k = 0; k < n; k++) {
        const uint16_t *q = faces + list[k].face * 4;
        const float *a = out + q[0] * 3, *b = out + q[1] * 3, *c = out + q[2] * 3, *d = out + q[3] * 3;
        mp_int_t rgb = list[k].rgb;
        uint32_t px = pack(s, rgb);
        fill_tri(s, a[0], a[1], b[0], b[1], c[0], c[1], px, rgb, list[k].alpha);
        if (q[3] != q[2]) {
            fill_tri(s, a[0], a[1], c[0], c[1], d[0], d[1], px, rgb, list[k].alpha);
        }
    }
    free(cs);
    return mp_obj_new_int((mp_int_t)n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_mesh_obj, 10, 10, fbdev_mesh);
