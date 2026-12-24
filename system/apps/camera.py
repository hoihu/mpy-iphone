# The Camera app: a live viewfinder for the rear and front cameras
# (camera.py). The shutter button, or a volume button, saves a JPEG under
# /data/var/photos: from the rear camera at its full 8 megapixels, which
# takes about three seconds, from the front camera the frame on the screen.
# FRONT/REAR changes camera; two fingers on the viewfinder zoom, up to 4x (a
# cut-out, see camera.py). The camera runs only while the pane is in front:
# the shell calls leave() when it is not. Every photo is announced on the
# bus: topic "photo", the file's path.
APP = {"title": "Camera", "color": 0xFFD60A}

import time

import appkit
import camera
import fbdev

try:
    import haptic
except ImportError:
    haptic = None

W, H = 750, 1334
BG = 0x05070B
BAR = 0x0A0D13
FG = 0xF2F6FC
DIM = 0x7D8DA8
LINE = 0x243044
ACCENT = 0xFFD60A   # camera yellow
BAD = 0xFF5A5F

# The viewfinder: 3:4, between a top and a bottom bar.
VX, VY, VW, VH = 0, 120, 750, 1000
BOTTOM = VY + VH
SHUTTER = (W // 2, BOTTOM + 88, 62)             # centre x, y, radius
THUMB = (40, BOTTOM + 28, 90, 120)              # the last photo
FLIP = (W - 40 - 170, BOTTOM + 52, 170, 72)     # the camera switch

FRAME_MS = 62        # the viewfinder's pace, 16 frames a second
STALL_MS = 4000      # no frame for this long: the camera has stopped


class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.which = "rear"
        self.cam = None
        self.zoom = 1.0
        self._pinch = None   # (the fingers' distance, the zoom) when two came down
        self._owned = False  # the touch on the glass is a pinch
        self.state = "off"   # off, starting, on, shooting, error
        self.error = ""
        self.count = len(camera.photos())
        self.note = ""       # one line in the top bar: the last photo, or what went wrong
        self.note_bad = False
        self.thumb = fbdev.FB(None, THUMB[2], THUMB[3])
        self.has_thumb = False
        self.fps = 0
        self._fps_n = 0
        self._fps_t0 = 0
        self._last_frame = 0
        self._flash = False
        self._changed = True

    @property
    def active(self):
        """The camera is running, or about to."""
        return self.state in ("starting", "on", "shooting")

    # --- the shell ----------------------------------------------------------

    def open(self):
        self.draw_chrome()

    def close(self):
        self.leave()
        self.thumb.close()

    def preview(self):
        pass    # sliding into view shows the pane as it is: tick() starts the camera

    def on_touch(self, touch):
        self._owned = self.set_touch(touch.points)
        return self._owned

    def on_button(self, name, kind):
        if name in ("vol_up", "vol_down"):
            if kind == "press":
                self.shoot()
            return True
        return False

    # --- chrome -------------------------------------------------------------

    def draw_chrome(self):
        fb = self.fb
        fb.rect(0, 0, W, H, BG)
        fb.rect(VX, VY, VW, VH, 0x000000)
        self._draw_top()
        self._draw_bottom()
        self._message("Camera", "swipe here to start it")
        self._changed = True

    def _draw_top(self):
        fb = self.fb
        fb.rect(0, 0, W, VY, BAR)
        fb.rect(0, 0, W, 3, ACCENT)
        fb.text("Camera", 32, 28, FG, 1, None, "sans_lg")
        if self.state == "on":
            info = "%s  %dx%d  %d fps" % (self.which.upper(), self.cam.width, self.cam.height, self.fps)
            if self.zoom > 1.0:
                info = "%.1fx  %s" % (self.zoom, info)
        elif self.state == "starting":
            info = "%s  starting" % self.which.upper()
        else:
            info = self.which.upper()
        tw, _ = fb.measure(info, "mono")
        fb.text(info, W - 32 - tw, 30, DIM, 1, None, "mono")
        if self.note:
            tw, _ = fb.measure(self.note, "mono")
            fb.text(self.note, W - 32 - tw, 70, BAD if self.note_bad else ACCENT, 1, None, "mono")

    def _draw_bottom(self):
        fb = self.fb
        fb.rect(0, BOTTOM, W, H - BOTTOM, BAR)
        cx, cy, r = SHUTTER
        ready = self.state == "on"
        fb.ring(cx, cy, r, 6, FG if ready else LINE)
        fb.disc(cx, cy, r - 12, FG if ready else LINE)
        x, y, w, h = THUMB
        fb.rrect(x - 3, y - 3, w + 6, h + 6, 10, LINE)
        if self.has_thumb:
            fb.blit(self.thumb, x, y)
        else:
            fb.rect(x, y, w, h, BG)
        label = "%d" % self.count
        fb.text(label, x + w + 16, y + h - 34, DIM, 1, None, "mono")
        x, y, w, h = FLIP
        fb.rrect(x, y, w, h, 20, LINE)
        fb.rrect(x + 2, y + 2, w - 4, h - 4, 18, BAR)
        label = "FRONT" if self.which == "rear" else "REAR"
        tw, th = fb.measure(label, "sans")
        fb.text(label, x + (w - tw) // 2, y + (h - th) // 2, FG, 1, None, "sans")

    def _message(self, title, sub="", color=FG):
        """A notice in the middle of the viewfinder."""
        fb = self.fb
        tw, th = fb.measure(title, "sans_lg")
        sw, sh = fb.measure(sub, "sans") if sub else (0, 0)
        bw = max(tw, sw) + 72
        bh = th + (sh + 14 if sub else 0) + 48
        x, y = VX + (VW - bw) // 2, VY + (VH - bh) // 2
        fb.rrect(x, y, bw, bh, 24, LINE)
        fb.rrect(x + 2, y + 2, bw - 4, bh - 4, 22, BAR)
        fb.text(title, VX + (VW - tw) // 2, y + 24, color, 1, None, "sans_lg")
        if sub:
            fb.text(sub, VX + (VW - sw) // 2, y + 24 + th + 14, DIM, 1, None, "sans")

    def _set_note(self, text, bad=False):
        self.note, self.note_bad = text, bad
        self._draw_top()
        self._changed = True

    # --- the camera ---------------------------------------------------------

    def _fail(self, why):
        self.leave()
        self.state = "error"
        self.error = why
        self.note, self.note_bad = "tap the picture to try again", True
        self._draw_top()
        self._draw_bottom()
        self._message("No picture", why, BAD)
        self._changed = True
        print("camera:", why)

    def leave(self):
        """Stop the camera (the pane is no longer in front)."""
        if self.cam:
            self.cam.stop()
            self.cam = None
        if self.state != "error":
            self.state = "off"
        self._draw_top()
        self._draw_bottom()
        self._changed = True

    def flip(self):
        self.leave()
        self.which = "front" if self.which == "rear" else "rear"
        self.zoom = 1.0
        self.state = "off"
        self._draw_bottom()

    def shoot(self):
        """Take a photo: announced now, taken by the next tick()."""
        if self.state != "on" or not self.cam.frames:
            return
        if haptic:
            haptic.click()
        self.state = "shooting"
        if camera.FULL[self.which] != (self.cam.width, self.cam.height):
            self._message("Hold still")   # the full size takes a few seconds
        self._draw_bottom()
        self._changed = True

    def _take(self):
        try:
            path = self.cam.photo(thumb=self.thumb)
        except OSError as e:
            if self.cam.running:
                self.state = "on"
                self._set_note("not saved: %s" % e, True)
            else:
                self._fail(str(e))
            return
        self.state = "on"
        self.count += 1
        self.has_thumb = True
        self._flash = True
        self._last_frame = time.ticks_ms()
        self._draw_bottom()
        self._set_note(path.rsplit("/", 1)[1])
        print("photo", path)
        self.publish("photo", path, retain=False)

    def set_touch(self, points):
        """The fingers now on the glass, {slot: [x, y]}. Two of them on the
        viewfinder zoom; returns True while they do and until both are up,
        and the gestures the shell reads from that touch are not swipes."""
        pts = [points[k] for k in sorted(points)]
        if len(pts) >= 2 and self.state == "on":
            (x0, y0), (x1, y1) = pts[0], pts[1]
            dist = max(1.0, ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
            if self._pinch is None and not (VY <= y0 < BOTTOM and VY <= y1 < BOTTOM):
                return False
            if self._pinch is None or self._pinch[0] is None:
                self._pinch = (dist, self.zoom)
            else:
                zoom = self._pinch[1] * dist / self._pinch[0]
                zoom = min(camera.ZOOM_MAX, max(1.0, zoom))
                if abs(zoom - self.zoom) >= 0.02:
                    self.zoom = self.cam.zoom = zoom
                    self._draw_top()
                    self._changed = True
            return True
        if self._pinch is None:
            return False
        if pts:
            # one finger still down: another may join it again
            self._pinch = (None, self.zoom)
            return True
        self._pinch = None
        return True

    def on_tap(self, x, y):
        if x is None or y is None or self._owned:
            return      # nothing, or the end of a pinch
        cx, cy, r = SHUTTER
        if (x - cx) ** 2 + (y - cy) ** 2 <= (r + 24) ** 2:
            self.shoot()
            return
        fx, fy, fw, fh = FLIP
        if fx - 12 <= x <= fx + fw + 12 and fy - 12 <= y <= fy + fh + 12:
            self.flip()
            return
        if self.state == "error" and VY <= y < BOTTOM:
            self.state = "off"   # try again

    # --- frames -------------------------------------------------------------

    def wait_ms(self):
        return 15 if self.active else 1000

    def tick(self):
        """Advance; True when the pane changed."""
        now = time.ticks_ms()
        if self.state == "off":
            # announce it first: starting blocks for about a second
            self.state = "starting"
            self._draw_top()
            self._message("Starting camera")
            self._changed = True
        elif self.state == "starting":
            try:
                self.cam = camera.Camera(self.which)
                self.cam.zoom = self.zoom
                self.cam.start()
            except OSError as e:
                self.cam = None
                self._fail(str(e))
            else:
                self.state = "on"
                self.fps = 0
                self._fps_n = 0
                self._fps_t0 = self._last_frame = time.ticks_ms()
                self._draw_top()
                self._draw_bottom()
                self._changed = True
        elif self.state == "shooting":
            self._take()
        elif self.state == "on":
            if time.ticks_diff(now, self._last_frame) >= FRAME_MS:
                try:
                    fresh = self.cam.grab(0)
                except OSError as e:
                    self._fail(str(e))
                    fresh = False
                if fresh:
                    self._last_frame = now
                    self.cam.draw(self.fb, VX, VY, VW, VH)
                    if self._flash:
                        self._flash = False
                        self.fb.blend(VX, VY, VW, VH, 0xFFFFFF, 170)
                    self._fps_n += 1
                    dt = time.ticks_diff(now, self._fps_t0)
                    if dt >= 1000:
                        fps = (self._fps_n * 1000 + dt // 2) // dt
                        self._fps_n, self._fps_t0 = 0, now
                        if fps != self.fps:
                            self.fps = fps
                            self._draw_top()
                    self._changed = True
                elif self.state == "on" and time.ticks_diff(now, self._last_frame) >= STALL_MS:
                    self._fail("the camera stopped sending frames")
        changed, self._changed = self._changed, False
        return changed
