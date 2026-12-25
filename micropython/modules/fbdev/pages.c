// The way to the glass (included by fbdev.c): a frame appears whole, at the
// moment the panel starts over, never half old and half new.
//
// The screen has two pages when the kernel gives /dev/fb0 room for them
// (kernel/patches/0016): one is on the glass, the other is hidden and may be
// drawn on. show() turns the page, which the display does at its next refresh.
// Waiting for that is a thread's work: the caller goes on with its next frame,
// and is only held up when it wants the hidden page before it is hidden. A
// frame that takes 20 ms so costs 20 ms, not two refreshes.
//
//   fb.begin()   the next frame will be drawn from edge to edge: draw it
//                straight into the hidden page, a copy less. Until show(); the
//                back buffer keeps an older frame, so whoever uses begin() has
//                to draw all of every frame.
//   fb.show()    without begin(): the back buffer's changes go to the hidden
//                page, and the page is turned
//   fb.wait()    until the last show() is on the glass: what is read now (a
//                finger) is on the glass one refresh later
//   fb.lend()    another program will draw on /dev/fb0 now. It stays with the
//                page it finds in front, so that is always the first one,
//                until the next show().
//   fb.synced    True if frames keep time with the refresh
// The first three return the milliseconds they waited.
//
// With one page (a kernel without the patch, or when a page would not turn)
// show() waits for the refresh and copies behind it. A frame that comes late
// is copied at once: waiting would make it later still.

struct _flipper_t {
    int fd, height;
    struct fb_var_screeninfo var;
    pthread_t thread;
    pthread_mutex_t lock;
    pthread_cond_t cond;
    int want;               // the page to turn to, -1 when that is done
    int failed, quit;
};

#define REFRESH_S 0.0167

static double now_s(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}

static uint8_t *page(const fbdev_obj_t *s, int i) {
    return s->screen + (size_t)i * s->height * s->stride;
}

static void *flipper(void *arg) {
    flipper_t *f = arg;
    pthread_mutex_lock(&f->lock);
    for (;;) {
        while (f->want < 0 && !f->quit) {
            pthread_cond_wait(&f->cond, &f->lock);
        }
        if (f->want < 0) {
            break;
        }
        f->var.yoffset = (uint32_t)(f->want * f->height);
        pthread_mutex_unlock(&f->lock);
        int r = ioctl(f->fd, FBIOPAN_DISPLAY, &f->var);     // returns once it is on the glass
        pthread_mutex_lock(&f->lock);
        if (r < 0) {
            f->failed = errno;
        }
        f->want = -1;
        pthread_cond_broadcast(&f->cond);
    }
    pthread_mutex_unlock(&f->lock);
    return NULL;
}

static void pages_open(fbdev_obj_t *s, const struct fb_var_screeninfo *var, const struct fb_fix_screeninfo *fix) {
    size_t size = (size_t)s->stride * s->height;
    size_t first = (size_t)var->xoffset * (s->bpp / 8);
    if (var->yres_virtual < 2 * var->yres || !fix->ypanstep || s->map_len < first + 2 * size) {
        return;
    }
    flipper_t *f = calloc(1, sizeof(*f));
    if (f == NULL) {
        return;
    }
    f->fd = s->fd;
    f->height = s->height;
    f->var = *var;
    f->want = -1;
    if (var->yoffset != 0 && var->yoffset != var->yres) {
        f->var.yoffset = 0;     // somebody left it between the two (a console)
        if (ioctl(f->fd, FBIOPAN_DISPLAY, &f->var) < 0) {
            free(f);
            return;
        }
    }
    pthread_mutex_init(&f->lock, NULL);
    pthread_cond_init(&f->cond, NULL);
    // Signals are for MicroPython's own threads.
    sigset_t all, old;
    sigfillset(&all);
    pthread_sigmask(SIG_SETMASK, &all, &old);
    int err = pthread_create(&f->thread, NULL, flipper, f);
    pthread_sigmask(SIG_SETMASK, &old, NULL);
    if (err) {
        free(f);
        return;
    }
    s->flip = f;
    s->screen = s->map + first;
    s->front = f->var.yoffset ? 1 : 0;
    s->px1 = s->width;          // nobody knows what the hidden page holds
    s->py1 = s->height;
}

static void flip_stop(fbdev_obj_t *s) {
    flipper_t *f = s->flip;
    pthread_mutex_lock(&f->lock);
    f->quit = 1;
    pthread_cond_broadcast(&f->cond);
    pthread_mutex_unlock(&f->lock);
    pthread_join(f->thread, NULL);
    pthread_mutex_destroy(&f->lock);
    pthread_cond_destroy(&f->cond);
    free(f);
    s->flip = NULL;
}

static void flip_to(fbdev_obj_t *s, int to) {
    flipper_t *f = s->flip;
    pthread_mutex_lock(&f->lock);
    f->want = to;
    pthread_cond_broadcast(&f->cond);
    pthread_mutex_unlock(&f->lock);
    s->front = to;
}

// Until the page is turned. Returns the milliseconds that took.
static int flip_wait(fbdev_obj_t *s) {
    flipper_t *f = s->flip;
    if (f == NULL) {
        return 0;
    }
    double t0 = now_s();
    MP_THREAD_GIL_EXIT();
    pthread_mutex_lock(&f->lock);
    while (f->want >= 0) {
        pthread_cond_wait(&f->cond, &f->lock);
    }
    int failed = f->failed;
    pthread_mutex_unlock(&f->lock);
    MP_THREAD_GIL_ENTER();
    if (failed) {
        // The page before is still in front. From now on there is only that one.
        fprintf(stderr, "fbdev: the page did not turn (error %d), copying from now on\n", failed);
        flip_stop(s);
        int shown = !s->front;
        memcpy(page(s, shown), page(s, s->front), (size_t)s->stride * s->height);
        s->front = shown;
    }
    return (int)((now_s() - t0) * 1000 + 0.5);
}

static void pages_close(fbdev_obj_t *s) {
    if (s->flip != NULL) {
        flip_stop(s);           // (it turns the last page first)
    }
    if (s->aside != NULL) {
        s->back = s->aside;
        s->aside = NULL;
    }
}

static void copy_rect(fbdev_obj_t *s, uint8_t *to, int x0, int y0, int x1, int y1) {
    int bytes = s->bpp / 8;
    size_t off = (size_t)x0 * bytes, n = (size_t)(x1 - x0) * bytes;
    for (int y = y0; y < y1; y++) {
        memcpy(to + (size_t)y * s->stride + off, s->back + (size_t)y * s->stride + off, n);
    }
}

// begin(): the next frame goes straight into the hidden page.
static mp_obj_t fbdev_begin(mp_obj_t self_in) {
    fbdev_obj_t *s = get_fb(self_in);
    int ms = 0;
    if (s->aside == NULL) {
        ms = flip_wait(s);
        if (s->flip != NULL) {
            s->aside = s->back;
            s->back = page(s, !s->front);
        }
    }
    return MP_OBJ_NEW_SMALL_INT(ms);
}
static MP_DEFINE_CONST_FUN_OBJ_1(fbdev_begin_obj, fbdev_begin);

// show(full=False): bring the changed rectangle (or everything) to the screen.
static mp_obj_t fbdev_show(size_t n_args, const mp_obj_t *args) {
    fbdev_obj_t *s = get_fb(args[0]);
    int ms = 0;
    if (n_args > 1 && mp_obj_is_true(args[1])) {
        mark(s, 0, 0, s->width, s->height);
    }
    if (s->aside != NULL) {                     // the frame is in the hidden page already
        s->back = s->aside;
        s->aside = NULL;
        s->px0 = s->py0 = 0;
        s->px1 = s->width;
        s->py1 = s->height;
        flip_to(s, !s->front);
    } else if (s->dx1 > s->dx0 && s->screen != NULL) {
        ms = flip_wait(s);
        if (s->flip != NULL) {
            // the hidden page also lacks what the last frame changed
            int x0 = s->dx0, y0 = s->dy0, x1 = s->dx1, y1 = s->dy1;
            if (s->px1 > s->px0) {
                mark(s, s->px0, s->py0, s->px1, s->py1);
            }
            copy_rect(s, page(s, !s->front), s->dx0, s->dy0, s->dx1, s->dy1);
            s->px0 = x0; s->py0 = y0; s->px1 = x1; s->py1 = y1;
            flip_to(s, !s->front);
        } else {
            double t0 = now_s();
            if (!s->nosync && t0 - s->shown < REFRESH_S) {
                uint32_t zero = 0;
                MP_THREAD_GIL_EXIT();
                int r = ioctl(s->fd, FBIO_WAITFORVSYNC, &zero);
                int e = errno;
                MP_THREAD_GIL_ENTER();
                if (r < 0 && e != EINTR) {
                    s->nosync = 1;
                }
                ms = (int)((now_s() - t0) * 1000 + 0.5);
            }
            copy_rect(s, page(s, s->front), s->dx0, s->dy0, s->dx1, s->dy1);
            s->shown = now_s();
        }
    }
    s->dx0 = s->dy0 = s->dx1 = s->dy1 = 0;
    return MP_OBJ_NEW_SMALL_INT(ms);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fbdev_show_obj, 1, 2, fbdev_show);

// wait(): until the last show() is on the glass.
static mp_obj_t fbdev_wait(mp_obj_t self_in) {
    return MP_OBJ_NEW_SMALL_INT(flip_wait(get_fb(self_in)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(fbdev_wait_obj, fbdev_wait);

// lend(): the picture stays, on the first page, for another program to go on from.
static mp_obj_t fbdev_lend(mp_obj_t self_in) {
    fbdev_obj_t *s = get_fb(self_in);
    if (s->aside != NULL) {                     // a frame nobody will show
        s->back = s->aside;
        s->aside = NULL;
        s->dx0 = s->dy0 = s->dx1 = s->dy1 = 0;
    }
    flip_wait(s);
    if (s->flip != NULL) {
        if (s->front != 0) {
            memcpy(page(s, 0), page(s, 1), (size_t)s->stride * s->height);
            flip_to(s, 0);
            flip_wait(s);
        }
        s->px0 = s->py0 = 0;
        s->px1 = s->width;
        s->py1 = s->height;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(fbdev_lend_obj, fbdev_lend);
