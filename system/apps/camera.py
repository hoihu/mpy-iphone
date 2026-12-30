# The Camera app: viewfinder, photos and their viewer, on top of camera.py.
#
# Viewfinder
#   tap                focus and expose for that spot; then drag up or down
#                      beside it for brighter or darker, tap it again to let go
#   hold               the same, and keep focus, exposure and colour (LOCK)
#   two fingers        zoom, up to 4x (a cut-out, see camera.py); 1 2 4 below
#   shutter            a photo; so do the volume buttons
# The top row, each a tap further: FLASH (the front camera's is the screen),
# HDR, NIGHT, TIMER. MORE opens a panel: STYLE has the looks, live, the
# picture's shape and what the viewfinder shows (grid, level, histogram, and
# whether photos carry the place, which they do not unless asked); PRO sets
# exposure, shutter, ISO, white balance and focus by hand (a tap on a name:
# automatic again).
#
# A photo is made of a burst and develops in the background (camera.Shot),
# the viewfinder goes on; a dark scene ("night") wants the phone held still
# for a second or two. Photos are JPEGs under /data/var/photos, turned upright
# also when the phone was not (motion.py). The picture at the bottom left
# opens the viewer: swipe, two fingers or a double tap to zoom, delete.
#
# The camera runs only while the pane is in front: the shell calls leave()
# when it is not. Every photo is announced on the bus: topic "photo", the
# file's path. The settings are kept in /data/var/camera.json.
APP = {"title": "Camera", "color": 0xFFD60A}

import json
import math
import os
import time

import appkit
import bus
import camera
import fbdev

try:
    import haptic
except ImportError:
    haptic = None
try:
    import motion
except ImportError:
    motion = None

W, H = 750, 1334
BG = 0x05070B
BAR = 0x0A0D13
FG = 0xF2F6FC
DIM = 0x7D8DA8
FAINT = 0x46546C
LINE = 0x243044
ACCENT = 0xFFD60A   # camera yellow
GOOD = 0x3DDC84
BAD = 0xFF5A5F

# The viewfinder: 3:4, between a top and a bottom bar.
VX, VY, VW, VH = 0, 120, 750, 1000
BOTTOM = VY + VH
SHUTTER = (W // 2, BOTTOM + 88, 62)             # centre x, y, radius
THUMB = (40, BOTTOM + 28, 90, 120)              # the last photo
FLIP = (W - 40 - 170, BOTTOM + 52, 170, 72)     # the camera switch
CHIP = W // 5                                   # the top row's
PANEL_H = 380
PANEL_Y = BOTTOM - PANEL_H
ZOOMS = ((W // 2 - 84, 1), (W // 2, 2), (W // 2 + 84, 4))
ZOOM_Y = BOTTOM - 54
SPOT_CHIP = (W // 2 - 90, VY + 14, 180, 44)

FRAME_MS = 30        # the viewfinder's pace: every frame of the camera ...
BUSY_MS = 60         # ... or every other one while a photo develops
STALL_MS = 4000      # no frame for this long: the camera has stopped
HOLD_MS = 550        # a finger this long: lock
SPOT_MS = 30000      # a spot is forgotten after this
RETICLE_MS = 4000    # and its frame drawn for this long
FILE = "/data/var/camera.json"

SWITCHES = {
    "flash": ("OFF", "AUTO", "ON", "LIGHT"),
    "hdr": ("AUTO", "ON", "OFF"),
    "night": ("AUTO", "ON", "OFF"),
    "timer": ("OFF", "3 s", "10 s"),
}
SHAPES = (("4:3", 0), ("1:1", 1), ("16:9", 9 / 16))
SHOWS = ("grid", "level", "info", "place")
MODE = {"AUTO": "auto", "ON": True, "OFF": False}

# The sliders of PRO: name, lowest, highest, on a logarithmic scale.
SLIDERS = (
    ("ev", "BIAS", -2, 2, False),
    ("shutter", "TIME", 1 / 4000, 0.5, True),
    ("iso", "ISO", 32, 2000, True),
    ("kelvin", "WHITE", 2500, 6500, False),
    ("focus", "FOCUS", 0, 1, False),
)
SX, SW, ROW_Y, ROW_H = 170, 380, 60, 62


def shutter_text(s):
    if not s:
        return "-"
    return "1/%d" % round(1 / s) if s < 0.3 else "%.1f s" % s


def value_text(name, v):
    if v is None:
        return "-"
    if name == "ev":
        return "%+.1f" % v if v else "0"
    if name == "shutter":
        return shutter_text(v)
    if name == "kelvin":
        return "%d K" % v
    if name == "focus":
        return "far" if v < 0.02 else "near" if v > 0.98 else "%d %%" % round(v * 100)
    return "%d" % v


def slider_place(i, v):
    """Where on its slider a value is, 0..1."""
    _, _, lo, hi, log = SLIDERS[i]
    v = min(hi, max(lo, v))
    if log:
        return math.log(v / lo) / math.log(hi / lo)
    return (v - lo) / (hi - lo)


def slider_value(i, t):
    name, _, lo, hi, log = SLIDERS[i]
    t = min(1.0, max(0.0, t))
    if log:
        return lo * (hi / lo) ** t
    v = lo + (hi - lo) * t
    return round(v * 3) / 3 if name == "ev" else round(v / 50) * 50 if name == "kelvin" else v


def center(fb, text, x, y, color, font="sans"):
    tw, _ = fb.measure(text, font)
    fb.text(text, x - tw // 2, y, color, 1, None, font)


def button(fb, x, y, w, h, text, on=False, color=FG, bg=BAR):
    fb.rrect(x, y, w, h, 18, ACCENT if on else LINE)
    if not on:
        fb.rrect(x + 2, y + 2, w - 4, h - 4, 16, bg)
    _, th = fb.measure(text, "sans")
    center(fb, text, x + w // 2, y + (h - th) // 2, BG if on else color)


def apart(a, b):
    """The distance of two fingers, or None while it cannot be: a finger that
    lands may show up where the first one is, before its own place is known."""
    d = math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2)
    return d if d >= 50 else None


def inside(x, y, box, pad=12):
    return box[0] - pad <= x <= box[0] + box[2] + pad and box[1] - pad <= y <= box[1] + box[3] + pad


class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.conf = {"flash": "OFF", "hdr": "AUTO", "night": "AUTO", "timer": "OFF", "look": "Natural",
                     "shape": "4:3", "grid": False, "level": False, "info": False, "place": False}
        self._load()
        self.which = "rear"
        self.cam = None
        self.zoom = 1.0
        self.state = "off"   # off, starting, on, view, error
        self.shot = None
        self.pro = {}        # what is set by hand, by its slider's name
        self._todo = {}      # settings for the camera, at the next frame
        self.count = len(camera.photos())
        self.last = None     # the last photo's path
        self.note = ""       # a line over the picture, for a moment
        self.note_bad = False
        self._note_until = 0
        self.thumb = fbdev.FB(None, THUMB[2], THUMB[3])
        self.has_thumb = False
        self.panel = None    # "style", "pro"
        self.pane = None     # its picture
        self._pane_old = True
        self._look_i = 0
        self._tables = {}    # the looks' tables as they are, without gain
        self._gain = 1.0
        self._hist = bytearray(120)
        self._stats = (0, 0, 0, 1)
        self._info = {}
        self.viewer = None
        # the touch at hand
        self._land = None    # (x, y, ticks) where the finger landed
        self._mode = None    # what it does: pinch, slider, ev, hold, panel
        self._arg = None
        self._own = False
        self._eat = False    # its tap means nothing
        # the spot
        self._spot_at = 0
        self._spot_luma = 0
        self._locking = 0
        self._timer = None   # when the countdown ends
        self._white = False  # the screen is the flash
        self._level = None   # the light before that
        self._up = None      # where up is, smoothed
        self._side = None    # the side of the phone that is up
        self.turn = 0
        self._gps = None     # the subscription
        self._n = 0
        self._last_frame = 0
        self._blink = False
        self._changed = True

    # --- settings -----------------------------------------------------------

    def _load(self):
        try:
            with open(FILE) as f:
                saved = json.load(f)
            for k in self.conf:
                if isinstance(saved.get(k), type(self.conf[k])):
                    self.conf[k] = saved[k]
        except (OSError, ValueError, AttributeError):
            pass
        c = self.conf
        for k in SWITCHES:
            if c[k] not in SWITCHES[k]:
                c[k] = SWITCHES[k][0]
        if c["look"] not in [n for n, _ in camera.LOOKS]:
            c["look"] = "Natural"
        if c["shape"] not in [n for n, _ in SHAPES]:
            c["shape"] = "4:3"
        if c["flash"] == "LIGHT":
            c["flash"] = "OFF"

    def _save(self):
        try:
            with open(FILE + ".new", "w") as f:
                json.dump(self.conf, f)
            os.rename(FILE + ".new", FILE)
        except OSError:
            pass    # no /data: they last until the app closes

    @property
    def by_hand(self):
        """PRO has a say (brighter or darker alone does not count)."""
        return any(k != "ev" for k in self.pro)

    @property
    def shape(self):
        for name, v in SHAPES:
            if name == self.conf["shape"]:
                return v

    # --- the shell ----------------------------------------------------------

    @property
    def active(self):
        """The camera is running, or about to."""
        return self.state in ("starting", "on")

    def open(self):
        if self.conf["place"]:
            self._place(True)
        self.subscribe("side", self.on_side)
        self.draw_chrome()

    def close(self):
        self.leave()
        self._finish()
        self.thumb.close()
        if self.pane:
            self.pane.close()
            self.pane = None

    def spare(self):
        if self.pane and not self.panel:
            self.pane.close()
            self.pane = None

    def preview(self):
        pass    # sliding into view shows the pane as it is: tick() starts the camera

    def leave(self):
        """Stop the camera (the pane is no longer in front)."""
        if self.viewer:
            self.viewer.close()
            self.viewer = None
        self._timer = None
        self._mode = self._land = None
        self._lamp(False)
        if self.shot and self.shot.state in ("settle", "burst"):
            self.shot.close()       # not enough of it to keep
            self.shot = None
        if self.cam:
            self.cam.stop()
            self.cam = None
        if self.state != "error":
            self.state = "off"
        self._draw_top()
        self._draw_bottom()
        self._changed = True

    def on_button(self, name, kind):
        if name in ("vol_up", "vol_down") and self.state != "view":
            if kind == "press":
                self.shoot()
            return True
        return False

    def wait_ms(self):
        if self.state == "view":
            return 15 if self.viewer.busy else None
        return 10 if self.active or self.shot else 1000

    # --- chrome -------------------------------------------------------------

    def draw_chrome(self):
        fb = self.fb
        fb.rect(0, 0, W, H, BG)
        fb.rect(VX, VY, VW, VH, 0x000000)
        self._draw_top()
        self._draw_bottom()
        if self.state == "off":
            self._message("Camera", "swipe here to start it")
        self._changed = True

    def _switches(self):
        """The top row: (key, caption, value, usable)."""
        can = self.cam is None or self.cam.can
        light = self.cam is None or self.cam.can_light or (self.which == "front" and self.cam.can)
        c = self.conf
        return (("flash", "FLASH", c["flash"], light), ("hdr", "HDR", c["hdr"], can),
                ("night", "NIGHT", c["night"], can), ("timer", "TIMER", c["timer"], True),
                ("more", "MORE", "PRO" if self.by_hand else c["look"].upper()[:7], True))

    def _draw_top(self):
        fb = self.fb
        fb.rect(0, 0, W, VY, BAR)
        fb.rect(0, 0, W, 3, ACCENT)
        for i, (key, caption, value, usable) in enumerate(self._switches()):
            x = i * CHIP + CHIP // 2
            lit = value in ("ON", "LIGHT", "3 s", "10 s", "PRO") or (key == "more" and self.panel)
            if key == "more" and self.panel:
                fb.rrect(i * CHIP + 8, 14, CHIP - 16, VY - 24, 16, LINE)
            center(fb, caption, x, 24, DIM, "mono")
            center(fb, value if usable else "-", x, 60,
                   FAINT if not usable else ACCENT if lit else DIM if value == "OFF" else FG)

    def _draw_bottom(self):
        fb = self.fb
        fb.rect(0, BOTTOM, W, H - BOTTOM, BAR)
        self._draw_shutter()
        x, y, w, h = THUMB
        fb.rrect(x - 3, y - 3, w + 6, h + 6, 10, LINE)
        if self.has_thumb:
            fb.blit(self.thumb, x, y)
        else:
            fb.rect(x, y, w, h, BG)
        if self.count:
            fb.text("%d" % self.count, x + w + 16, y + h - 34, DIM, 1, None, "mono")
        button(fb, *FLIP, "FRONT" if self.which == "rear" else "REAR")

    def _draw_shutter(self):
        fb = self.fb
        cx, cy, r = SHUTTER
        fb.rect(cx - r - 8, cy - r - 8, 2 * r + 16, 2 * r + 16, BAR)
        s = self.shot
        if self._timer is not None:
            fb.ring(cx, cy, r, 6, ACCENT)
            center(fb, "STOP", cx, cy - 18, ACCENT)
            return
        ready = self.state == "on" and not s
        fb.ring(cx, cy, r, 6, FG if ready else LINE)
        fb.disc(cx, cy, r - 12, FG if ready else LINE)
        if s:
            # how far it is: once round for the burst, then waiting for the work
            n = 24 if s.state == "work" else 24 * s.taken // max(1, s.want)
            for i in range(n):
                a = i * math.pi / 12 - math.pi / 2
                fb.disc(int(cx + (r - 3) * math.cos(a)), int(cy + (r - 3) * math.sin(a)), 5, ACCENT)

    def _message(self, title, sub="", color=FG):
        """A notice in the middle of the viewfinder."""
        fb = self.fb
        tw, th = fb.measure(title, "sans_lg")
        sw, sh = fb.measure(sub, "sans") if sub else (0, 0)
        bw = min(W - 20, max(tw, sw) + 72)
        bh = th + (sh + 14 if sub else 0) + 48
        x, y = VX + (VW - bw) // 2, VY + (VH - bh) // 2
        fb.rrect(x, y, bw, bh, 24, LINE)
        fb.rrect(x + 2, y + 2, bw - 4, bh - 4, 22, BAR)
        center(fb, title, W // 2, y + 24, color, "sans_lg")
        if sub:
            center(fb, sub, W // 2, y + 24 + th + 14, DIM)

    def _say(self, text, bad=False, ms=2000):
        self.note, self.note_bad = text, bad
        self._note_until = time.ticks_add(time.ticks_ms(), ms)

    # --- the camera ---------------------------------------------------------

    def _fail(self, why):
        self.leave()
        self.state = "error"
        self._draw_top()
        self._draw_bottom()
        self._message("No picture", why, BAD)
        center(self.fb, "tap to try again", W // 2, BOTTOM - 80, DIM)
        self._changed = True
        print("camera:", why)

    def _start(self):
        try:
            self.cam = camera.Camera(self.which)
            self.cam.zoom = self.zoom
            for k in self.pro:
                setattr(self.cam, k, self.pro[k])
            self.cam.start()
        except OSError as e:
            self.cam = None
            self._fail(str(e))
            return
        self.state = "on"
        self._spot_at = 0
        self._gain = 1.0
        self._last_frame = time.ticks_ms()
        self._light()
        if not self.has_thumb and self.count:
            self._old_thumb()
        self._draw_top()
        self._draw_bottom()

    def _old_thumb(self):
        paths = camera.photos()
        if not paths:
            return
        try:
            j = camera.v4l2.Jpeg(paths[-1], 8)
        except (OSError, AttributeError, MemoryError):
            return
        j.draw(self.thumb, 0, 0, THUMB[2], THUMB[3])
        j.close()
        self.has_thumb = True

    def _light(self):
        if self.cam and self.cam.can_light:
            self.cam.set(light=0.4 if self.conf["flash"] == "LIGHT" else 0)

    def flip(self):
        if self.shot and self.shot.state != "work":
            return
        self.leave()
        self.which = "front" if self.which == "rear" else "rear"
        self.zoom = 1.0
        self.pro.pop("focus", None)
        if self.conf["flash"] == "LIGHT":
            self.conf["flash"] = "OFF"
        self.state = "off"
        self._pane_old = True
        self._draw_top()
        self._draw_bottom()

    def _place(self, on):
        """Listen to GPS (which switches it on), or stop."""
        if on and not self._gps:
            self._gps = self.subscribe("gps", lambda v: None)
        elif not on and self._gps:
            if self._gps[3] is not None:
                bus.unsubscribe(self._gps[3])
            self.ctx.subs.remove(self._gps)
            self._gps = None

    def _here(self):
        g = self.ctx.last("gps") if self._gps else None
        if g and g.get("fix") and g.get("lat") is not None:
            return (g["lat"], g["lon"]) + ((g["alt"],) if g.get("alt") is not None else ())
        return None

    def _lamp(self, on):
        """The screen as the front camera's flash: white, and bright."""
        light = getattr(self.ctx.shell, "light", None)
        if on and not self._white:
            self._white = True
            if light:
                self._level = light.level
                light.set_level(1.0)
            self.fb.rect(0, 0, W, H, 0xFFFFFF)
        elif not on and self._white:
            self._white = False
            if light and self._level is not None:
                light.set_level(self._level)
            self._level = None
            self.draw_chrome()

    # --- photos -------------------------------------------------------------

    def shoot(self):
        """The shutter: a photo, or the countdown to it, or no more of it."""
        if self._timer is not None:
            self._timer = None
            self._draw_shutter()
            return
        if self.state != "on" or self.shot or not self.cam.frames:
            return
        if haptic:
            haptic.click()
        wait = {"3 s": 3000, "10 s": 10000}.get(self.conf["timer"])
        if wait:
            self._timer = time.ticks_add(time.ticks_ms(), wait)
            self._draw_shutter()
        else:
            self._begin()

    def _begin(self):
        c, cam = self.conf, self.cam
        flash = {"AUTO": "auto", "ON": True}.get(c["flash"], False)
        if flash and self.which == "front":
            flash = "screen" if cam.can and (flash is True or cam.dim()) else False
        try:
            self.shot = cam.shoot(flash=flash, hdr=MODE[c["hdr"]], night=MODE[c["night"]], look=c["look"],
                                  aspect=self.shape, turn=self.turn, place=self._here())
        except OSError as e:
            self._say("no photo: %s" % e, True)
            return
        if flash == "screen":
            self._lamp(True)
        else:
            self._draw_shutter()

    def _step(self):
        """The photo in the making, a frame further."""
        s = self.shot
        before, taken = s.state, s.taken
        try:
            done = s.step()
        except OSError as e:
            self._drop("not saved: %s" % e)
            return
        if s.state != before or s.taken != taken:
            if s.state == "work" and before != "work":
                self._lamp(False)
                self._blink = True      # the shutter, to be seen
            if not self._white:
                self._draw_shutter()
        if done:
            self._keep()

    def _drop(self, why):
        self._lamp(False)
        self.shot.close()
        self.shot = None
        self._say(why, True, 4000)
        self._draw_shutter()
        print("camera:", why)

    def _keep(self):
        s, self.shot = self.shot, None
        s.draw(self.thumb, 0, 0, THUMB[2], THUMB[3])
        s.close()
        self.has_thumb = True
        self.count += 1
        self.last = s.path
        kind = [k for k, on in (("Night", s.night), ("HDR", s.hdr), ("Flash", s.flash)) if on]
        self._say(", ".join(kind + ["%d frames" % s.taken]), ms=1200)
        self._draw_bottom()
        print("photo", s.path)
        self.publish("photo", s.path, retain=False)

    def _finish(self):
        """Wait for a photo that is being written."""
        while self.shot and self.shot.state == "work":
            self._step()
            time.sleep_ms(20)

    # --- fingers ------------------------------------------------------------

    def on_touch(self, touch):
        if self.state == "view":
            return self.viewer.on_touch(touch)
        pts = [touch.points[k] for k in sorted(touch.points)]
        if not pts:
            own, self._own = self._own, False
            self._land = self._mode = None
            return own
        if self._land is None:
            self._landed(pts[0][0], pts[0][1])
        if len(pts) > 1 and self.state == "on":
            self._pinch(pts)
        elif self._mode == "pinch":
            self._arg = None        # one finger still down: another may join it again
        else:
            self._moved(pts[0][0], pts[0][1])
        return self._own

    def _landed(self, x, y):
        self._land = (x, y, time.ticks_ms())
        self._mode = None
        self._own = self._eat = False
        if self.state != "on" or not VY <= y < BOTTOM:
            return
        if self.panel and y >= PANEL_Y:
            self._mode, self._own = "panel", True
            i = (y - PANEL_Y - ROW_Y) // ROW_H
            if self.panel == "pro" and 0 <= i < len(SLIDERS) and SX - 30 <= x <= SX + SW + 30 and self._usable(i):
                self._mode, self._arg, self._eat = "slider", i, True
                self._slide(x)
        elif self._reticle_on() and abs(x - self._spot_xy()[0]) < 200:
            self._mode, self._own = "ev", True
            self._arg = self.cam.ev
        else:
            self._mode = "hold"

    def _moved(self, x, y):
        x0, y0, _ = self._land
        if self._mode == "slider":
            self._slide(x)
        elif self._mode == "ev":
            if abs(y - y0) > 14:
                self._eat = True
            if self._eat and not self.cam.manual:
                ev = min(2, max(-2, round((self._arg + (y0 - y) / 110) * 3) / 3))
                if ev != self.pro.get("ev", 0):
                    self._set("ev", ev or None)
                self._spot_at = time.ticks_ms()
        elif self._mode == "hold" and (abs(x - x0) > 16 or abs(y - y0) > 16):
            self._mode = None       # a swipe: the shell's

    def _pinch(self, pts):
        dist = apart(pts[0], pts[1])
        if self._mode != "pinch":
            if self._mode in ("panel", "slider") or not all(VY <= p[1] < BOTTOM for p in pts[:2]):
                return
            self._mode, self._arg, self._own, self._eat = "pinch", None, True, True
        if dist is None:
            return
        if self._arg is None:
            self._arg = (dist, self.zoom)
        else:
            self._zoom(self._arg[1] * dist / self._arg[0])

    def _zoom(self, zoom):
        zoom = min(camera.ZOOM_MAX, max(1.0, zoom))
        if abs(zoom - self.zoom) >= 0.02 or (zoom in (1, camera.ZOOM_MAX) and zoom != self.zoom):
            self.zoom = self.cam.zoom = zoom
            if self.cam.spot and not self.cam.locked:
                self.cam.point()    # it was a spot of another picture

    def _set(self, name, value):
        """A setting by hand, None: automatic. The camera gets it with the
        next frame."""
        if value is None:
            self.pro.pop(name, None)
        else:
            self.pro[name] = value
        self._todo[name] = (value or 0.0) if name == "ev" else value
        self._pane_old = True

    def _usable(self, i):
        name = SLIDERS[i][0]
        if not self.cam or not self.cam.can or (name == "focus" and not self.cam.can_focus):
            return False
        return name != "ev" or not ("shutter" in self.pro or "iso" in self.pro)

    def _slide(self, x):
        i = self._arg
        name = SLIDERS[i][0]
        v = slider_value(i, (x - SX) / SW)
        if name == "ev":
            v = v or None
        if name in ("shutter", "iso"):
            # the other of the two stays as it is now, by hand as well
            other = "iso" if name == "shutter" else "shutter"
            if other not in self.pro and self._info.get(other):
                self._set(other, self._info[other])
            if "ev" in self.pro:
                self._set("ev", None)
        self._set(name, v)

    def _spot_xy(self):
        x, y = self.cam.spot
        return VX + int(x * VW), VY + int(y * VH)

    def _reticle_on(self):
        return bool(self.cam and self.cam.spot
                    and (self.cam.locked or time.ticks_diff(time.ticks_ms(), self._spot_at) < RETICLE_MS))

    def _point(self, x, y, lock=False):
        if not self.cam.can:
            return
        self.cam.point((x - VX) / VW, (y - VY) / VH)
        self._spot_at = time.ticks_ms()
        self._spot_luma = None
        self._locking = self.cam.frames + 8 if lock else 0

    def _unpoint(self):
        self.cam.point()
        self._locking = 0
        if "ev" in self.pro and self.panel != "pro":
            self._set("ev", None)

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        if self.state == "view":
            return self.viewer.on_tap(x, y)
        if self._eat:
            return      # the end of a pinch or of a slider
        cx, cy, r = SHUTTER
        if (x - cx) ** 2 + (y - cy) ** 2 <= (r + 24) ** 2:
            self.shoot()
        elif inside(x, y, FLIP):
            self.flip()
        elif inside(x, y, THUMB, 20):
            self._view()
        elif self.state == "error" and VY <= y < BOTTOM:
            self.state = "off"      # try again
        elif self.state == "on" and y < VY:
            self._switch(x // CHIP)
        elif self.state == "on" and y < BOTTOM:
            if self.panel and y >= PANEL_Y:
                self._panel_tap(x, y - PANEL_Y)
            elif not self.panel and abs(y - ZOOM_Y) < 44 and abs(x - W // 2) < 130:
                self._zoom(min(ZOOMS, key=lambda z: abs(z[0] - x))[1])
            elif self.cam.spot and inside(x, y, SPOT_CHIP, 8):
                self._unpoint()
            elif self._reticle_on() and abs(x - self._spot_xy()[0]) < 70 and abs(y - self._spot_xy()[1]) < 70:
                self._unpoint()
            else:
                self._point(x, y)
        self._changed = True

    def _switch(self, i):
        key, _, value, usable = self._switches()[min(4, i)]
        if not usable:
            self._say("this kernel has no control for it" if self.which == "rear" else "not with this camera")
            return
        if key == "more":
            self.panel = None if self.panel else "pro" if self.by_hand else "style"
            self._pane_old = True
        else:
            all_ = SWITCHES[key]
            if key == "flash" and self.which == "front":
                all_ = all_[:3]
            self.conf[key] = all_[(all_.index(value) + 1) % len(all_)]
            if key == "flash":
                self._light()
            self._save()
        self._draw_top()

    def _panel_tap(self, x, y):
        c = self.conf
        if y < ROW_Y:
            self.panel = "style" if x < 190 else "pro" if x < 380 else self.panel if x < 560 else None
        elif self.panel == "pro":
            i = (y - ROW_Y) // ROW_H
            if i < len(SLIDERS) and self._usable(i):
                name = SLIDERS[i][0]
                self._set(name, None)
                if name in ("shutter", "iso"):      # automatic exposure is both
                    self._set("shutter" if name == "iso" else "iso", None)
        elif y < 230:
            c["look"] = camera.LOOKS[min(len(camera.LOOKS) - 1, max(0, (x - 18) // 102))][0]
        elif y < 304:
            c["shape"] = SHAPES[min(2, x // (W // 3))][0]
        else:
            k = SHOWS[min(3, x * 4 // W)]
            c[k] = not c[k]
            if k == "place":
                self._place(c[k])
        self._pane_old = True
        self._save()
        self._draw_top()

    # --- frames -------------------------------------------------------------

    def tick(self):
        """Advance; True when the pane changed."""
        now = time.ticks_ms()
        if self.state == "view":
            if self.viewer.tick():
                self._changed = True
        elif self.state == "off":
            # announce it first: starting blocks for about a second
            self.state = "starting"
            self._message("Starting camera")
            self._changed = True
        elif self.state == "starting":
            self._start()
            self._changed = True
        elif self.state == "on":
            self._tick_on(now)
        if self.shot and self.shot.state == "work":
            self._step()
            self._changed = True
        changed, self._changed = self._changed, False
        return changed

    def _tick_on(self, now):
        pace = BUSY_MS if self.shot and self.shot.state == "work" else FRAME_MS
        if time.ticks_diff(now, self._last_frame) < pace:
            return
        try:
            if self._todo:
                todo, self._todo = self._todo, {}
                self.cam.set(**todo)
            fresh = self.cam.grab(0)
        except OSError as e:
            self._fail(str(e))
            return
        if not fresh:
            if time.ticks_diff(now, self._last_frame) >= STALL_MS:
                self._fail("the camera stopped sending frames")
            return
        self._last_frame = now
        self._n += 1
        if self.shot and self.shot.state in ("settle", "burst"):
            self._step()
        if self._timer is not None and time.ticks_diff(now, self._timer) >= 0:
            self._timer = None
            self._begin()
        if (self._mode == "hold" and time.ticks_diff(now, self._land[2]) >= HOLD_MS
                and not (self.panel and self._land[1] >= PANEL_Y)):
            self._mode, self._own, self._eat = "held", True, True
            self._point(self._land[0], self._land[1], lock=True)
        if self._locking and self.cam.frames >= self._locking and not self.cam.focusing():
            self._locking = 0
            self.cam.lock(True)
            if haptic:
                haptic.click()
        if self._n % 4 == 0:
            self._measure(now)
        if self._n % 3 == 0:
            self._tilt()
        self._changed = True
        if self._white:
            return
        self._draw_view(now)

    def _measure(self, now):
        cam = self.cam
        self._stats = cam.stats(self._hist)
        self._info = cam.info()
        if self.panel == "pro":
            self._pane_old = True
        # the finished photo is brightened like this: so is the viewfinder
        want = 1.0 if cam.manual or cam.ev or not cam.can else self._stats[3]
        gain = self._gain + (want - self._gain) * 0.35
        if abs(gain - self._gain) > 0.03 or cam.tables is None:
            self._gain = gain
        self._retable()
        if cam.spot and not cam.locked and not self._locking:
            age = time.ticks_diff(now, self._spot_at)
            if self._spot_luma is None:
                if age > 1500:
                    self._spot_luma = self._stats[0]
            elif age > SPOT_MS or abs(self._stats[0] - self._spot_luma) > 45:
                self._unpoint()     # another scene

    def _retable(self):
        key = (self.conf["look"], round(self._gain, 2))
        if key != getattr(self, "_table_key", None) or self.cam.tables is None:
            self._table_key = key
            self.cam.tables = self._look_table(self.conf["look"], self._gain)

    def _look_table(self, name, gain):
        contrast, saturation, warmth, fade = camera.look_values(name)
        try:
            return camera.v4l2.tables((gain, 0.4, contrast, 1, 0, saturation, warmth, fade))
        except AttributeError:
            return None             # an older v4l2 module

    def on_side(self, side):
        self._side = side

    def _tilt(self):
        turn = camera.turned(self.which, self._side)
        if turn is not None:
            self.turn = turn
        if not motion:
            return
        try:
            a = motion.accel()
        except OSError:
            a = None
        if not a:
            self._up = None
            return
        u = self._up
        self._up = a if u is None else tuple(p + (q - p) * 0.4 for p, q in zip(u, a))

    def _crop(self):
        """The part of the viewfinder that the photo's shape keeps."""
        a = self.shape
        if not a or a == VW / VH:
            return VX, VY, VW, VH
        if a > VW / VH:
            h = int(VW / a)
            return VX, VY + (VH - h) // 2, VW, h
        w = int(VH * a)
        return VX + (VW - w) // 2, VY, w, VH

    def _draw_view(self, now):
        fb, cam, c = self.fb, self.cam, self.conf
        cam.draw(fb, VX, VY, VW, VH)
        if self._blink:
            self._blink = False
            fb.blend(VX, VY, VW, VH, 0x000000, 170)
        x, y, w, h = self._crop()
        if w < VW:
            fb.blend(VX, VY, x - VX, VH, 0, 190)
            fb.blend(x + w, VY, VX + VW - x - w, VH, 0, 190)
        elif h < VH:
            fb.blend(VX, VY, VW, y - VY, 0, 190)
            fb.blend(VX, y + h, VW, VY + VH - y - h, 0, 190)
        if c["grid"]:
            for i in (1, 2):
                fb.blend(x + w * i // 3 - 1, y, 2, h, 0xFFFFFF, 90)
                fb.blend(x, y + h * i // 3 - 1, w, 2, 0xFFFFFF, 90)
        if c["level"]:
            self._draw_level(x + w // 2, y + h // 2)
        if c["info"]:
            self._draw_info()
        if cam.spot:
            self._draw_spot()
        s = self.shot
        if self._timer is not None:
            n = str(1 + max(0, time.ticks_diff(self._timer, now) - 1) // 1000)
            tw, th = fb.measure(n, "clock")
            fb.text(n, W // 2 - tw // 2, VY + VH // 2 - th // 2, FG, 1, None, "clock")
        elif s and s.night and s.state in ("settle", "burst"):
            self._pill("Hold still", VY + 80, ACCENT)
        elif self.note:
            if time.ticks_diff(self._note_until, now) > 0:
                self._pill(self.note, VY + 80, BAD if self.note_bad else FG)
            else:
                self.note = ""
        elif c["night"] == "AUTO" and c["flash"] in ("OFF", "LIGHT") and cam.dim():
            self._pill("Night", VY + 80, DIM)
        if self.panel:
            self._draw_panel()
        else:
            for zx, z in ZOOMS:
                near = min(ZOOMS, key=lambda q: abs(math.log(self.zoom / q[1])))[1] == z
                fb.disc(zx, ZOOM_Y, 34 if near else 27, 0x000000, 130)
                t = ("%.1f" % self.zoom if self.zoom != z else "%dx" % z) if near else "%d" % z
                center(fb, t, zx, ZOOM_Y - 18, ACCENT if near else FG)

    def _pill(self, text, y, color):
        tw, th = self.fb.measure(text, "sans")
        self.fb.rrect(W // 2 - tw // 2 - 20, y, tw + 40, th + 12, (th + 12) // 2, BAR)
        center(self.fb, text, W // 2, y + 6, color)

    def _draw_level(self, cx, cy):
        u = self._up
        if not u:
            return
        n = math.sqrt(u[0] * u[0] + u[1] * u[1])
        if n < 0.35:
            return      # the phone lies flat: no horizon
        dx, dy = u[1] / n, u[0] / n
        off = math.degrees(math.atan2(dy, dx))
        off -= 90 * round(off / 90)
        color, r = (GOOD if abs(off) < 1 else FG), 130
        fb = self.fb
        fb.line(int(cx - r * dx), int(cy - r * dy), int(cx + r * dx), int(cy + r * dy), color, 3, 220)
        a, b = (1, 0) if abs(dx) > abs(dy) else (0, 1)
        for s in (-1, 1):
            fb.line(cx + s * 145 * a, cy + s * 145 * b, cx + s * 185 * a, cy + s * 185 * b, color, 3, 220)

    def _draw_info(self):
        fb, h, i = self.fb, self._hist, self._info
        x, y, high = 16, VY + 16, 80
        fb.blend(x, y, 2 * len(h) + 16, high + 82, 0x000000, 120)
        for k in range(len(h)):
            v = h[k] * high // 255
            if v:
                fb.rect(x + 8 + 2 * k, y + 8 + high - v, 2, v, FG)
        if self._stats[1] > 0.02:       # white that is gone
            fb.rect(x + 8 + 2 * len(h) - 6, y + 8, 6, high, BAD)
        fb.text("%s ISO %s" % (shutter_text(i.get("shutter")), i.get("iso") or "-"), x + 8, y + high + 14,
                FG, 1, None, "mono")
        fb.text("%s K" % (i.get("kelvin") or "-"), x + 8, y + high + 46, DIM, 1, None, "mono")

    def _draw_spot(self):
        fb, cam = self.fb, self.cam
        x, y, w, h = SPOT_CHIP
        fb.rrect(x, y, w, h, h // 2, ACCENT if cam.locked else BAR)
        center(fb, "LOCK  x" if cam.locked else "SPOT  x", W // 2, y + 4, BG if cam.locked else FG)
        if not self._reticle_on():
            return
        x, y = self._spot_xy()
        r = 64
        color = GOOD if self._n % 4 < 2 and cam.focusing() else ACCENT
        for sx in (-1, 1):
            for sy in (-1, 1):
                fb.rect(min(x + sx * r, x + sx * (r - 24)), y + sy * r - 1, 24, 3, color)
                fb.rect(x + sx * r - 1, min(y + sy * r, y + sy * (r - 24)), 3, 24, color)
        if cam.manual:
            return
        bx = x + r + 40 if x + r + 70 < W else x - r - 40
        fb.blend(bx - 1, max(VY, y - 110), 3, 220, color, 150)
        by = y - int(cam.ev * 50)
        fb.disc(bx, by, 14, color)
        for k in range(8):
            a = k * math.pi / 4
            fb.disc(int(bx + 21 * math.cos(a)), int(by + 21 * math.sin(a)), 3, color)
        if cam.ev:
            center(fb, "%+.1f" % cam.ev, x, y + r + 10, color)

    # --- the panel ----------------------------------------------------------

    def _draw_panel(self):
        if self.pane is None:
            self.pane = fbdev.FB(None, W, PANEL_H)
            self._pane_old = True
        if self._pane_old:
            self._pane_old = False
            p = self.pane
            p.rect(0, 0, W, PANEL_H, BAR)
            p.rect(0, 0, W, 2, LINE)
            for name, x in (("style", 32), ("pro", 220)):
                on = self.panel == name
                p.text(name.upper(), x, 12, ACCENT if on else DIM, 1, None, "sans")
                if on:
                    p.rect(x, 50, p.measure(name.upper(), "sans")[0], 3, ACCENT)
            center(p, "CLOSE", W - 80, 12, DIM)
            (self._draw_style if self.panel == "style" else self._draw_pro)(p)
        if self.panel == "style":
            # the looks on the live picture, one more with every frame
            i = self._look_i = (self._look_i + 1) % len(camera.LOOKS)
            name = camera.LOOKS[i][0]
            self.cam.draw(self.pane, 23 + 102 * i, 66, 92, 122, tables=self._look_table(name, self._gain))
        self.fb.blit(self.pane, 0, PANEL_Y)
        if self._mode == "slider" and SLIDERS[self._arg][0] == "focus":
            # focusing by hand: the middle, or the spot, enlarged
            x, y, s = W - 316, VY + 16, 300
            self.fb.rect(x - 3, y - 3, s + 6, s + 6, ACCENT)
            self.cam.draw(self.fb, x, y, s, s, zoom=8 if self.which == "rear" else 4, spot=self.cam.spot or (0.5, 0.5))

    def _draw_style(self, p):
        c = self.conf
        for i, (name, _) in enumerate(camera.LOOKS):
            x, on = 23 + 102 * i, name == c["look"]
            p.rect(x - 3, 63, 98, 128, ACCENT if on else LINE)
            self.cam.draw(p, x, 66, 92, 122, tables=self._look_table(name, self._gain))
            center(p, name, x + 46, 192, ACCENT if on else FG)
        for i, (name, _) in enumerate(SHAPES):
            button(p, 12 + i * 246, 238, 234, 58, name, name == c["shape"])
        for i, name in enumerate(SHOWS):
            button(p, 12 + i * 184, 308, 174, 58, name.upper(), c[name])

    def _draw_pro(self, p):
        for i, (name, caption, lo, hi, log) in enumerate(SLIDERS):
            y = ROW_Y + i * ROW_H
            usable, by_hand = self._usable(i), name in self.pro
            v = self.pro.get(name, 0 if name == "ev" else self._info.get(name))
            color = ACCENT if by_hand else DIM if usable else LINE
            p.text(caption, 32, y + 14, color if by_hand else FG if usable else FAINT, 1, None, "sans")
            p.rrect(SX, y + 28, SW, 6, 3, LINE)
            if v is not None and usable:
                x = SX + int(SW * slider_place(i, v))
                p.disc(x, y + 31, 17 if by_hand else 12, color)
            t = value_text(name, v) if usable else "-"
            p.text(t, SX + SW + 40, y + (2 if not by_hand and usable else 14), color, 1, None, "sans")
            if usable and not by_hand:
                p.text("auto", SX + SW + 40, y + 32, FAINT, 1, None, "mono")

    # --- the viewer ---------------------------------------------------------

    def _view(self):
        if not self.count or (self.shot and self.shot.state != "work"):
            return
        self._finish()
        paths = camera.photos()
        if not paths:
            return
        self.leave()
        self.state = "view"
        self.viewer = Viewer(self, paths)

    def view_closed(self, deleted):
        self.viewer.close()
        self.viewer = None
        self.state = "off"
        if deleted:
            self.count = len(camera.photos())
            self.has_thumb = False
        self.draw_chrome()


class Viewer:
    """The saved photos, over the whole pane."""
    BACK = (24, 24, 150, 72)
    DELETE = (W - 24 - 190, BOTTOM + 44, 190, 72)

    def __init__(self, app, paths):
        self.app, self.fb, self.paths = app, app.fb, paths
        self.i = len(paths) - 1
        self.pic = None
        self.full = False       # pic is at its full size
        self.why = ""
        self.deleted = False
        self.zoom, self.px, self.py = 1.0, 0.0, 0.0
        self.dx = 0             # the swipe at hand
        self._sure = None       # DELETE was tapped, until then
        self._pinch = None
        self._drag = None
        self._eat = False
        self._tap = None        # the last tap, for a double one
        self._load = True
        self._draw = True

    @property
    def busy(self):
        return self._load or self._draw or self._sure is not None or self._want_full()

    def close(self):
        if self.pic:
            self.pic.close()
            self.pic = None

    # --- the picture --------------------------------------------------------

    def _want_full(self):
        return bool(self.pic and not self.full and self.zoom > 1.6 and self._pinch is None and self._drag is None)

    def _open(self, scale):
        try:
            pic = camera.v4l2.Jpeg(self.paths[self.i], scale)
        except (OSError, AttributeError, MemoryError) as e:
            if scale > 1 or not self.pic:
                self.close()
                self.why = str(e) or "cannot be read"
            self.full = True        # do not try again
            return
        self.close()
        self.pic, self.full = pic, scale == 1

    def _go(self, i):
        self.i = i
        self.zoom, self.px, self.py, self.dx = 1.0, 0.0, 0.0, 0
        self.why = ""
        self._sure = None
        self._load = True

    def tick(self):
        if self._sure is not None and time.ticks_diff(time.ticks_ms(), self._sure) > 0:
            self._sure = None
            self._draw = True
        if self._load:
            self._load = False
            # large ones at half their size: still more than the screen has
            self._open(1 if self._small() else 2)
            self._draw = True
        elif self._want_full():
            self._open(1)
            self._draw = True
        if not self._draw:
            return False
        self._draw = False
        self._paint()
        return True

    def _small(self):
        try:
            return os.stat(self.paths[self.i])[6] < 400000
        except OSError:
            return True

    def _box(self):
        """(rectangle's width, height, zoom for draw(), pixels of the screen
        for the picture's whole width and height)."""
        p = self.pic
        s = min(VW / p.width, VH / p.height) * self.zoom
        w, h = min(VW, max(2, int(p.width * s))), min(VH, max(2, int(p.height * s)))
        return w, h, max(1.0, s / max(w / p.width, h / p.height)), p.width * s, p.height * s

    def _paint(self):
        fb = self.fb
        fb.rect(0, 0, W, H, 0x000000)
        if self.pic:
            w, h, z, _, _ = self._box()
            x, y = VX + (VW - w) // 2, VY + (VH - h) // 2
            if self.dx:
                # a swipe: the part that is still on the screen
                fb.rect(VX, VY, VW, VH, 0x000000)
                self._slid(x, y, w, h, z)
            else:
                self.pic.draw(fb, x, y, w, h, 0, False, z, None, self.px, self.py)
        else:
            center(fb, self.why, W // 2, VY + VH // 2, BAD)
        fb.rect(0, 0, W, VY, BAR)
        fb.rect(0, 0, W, 3, ACCENT)
        button(fb, *self.BACK, "BACK")
        name = self.paths[self.i].rsplit("/", 1)[1]
        t = "%d / %d" % (self.i + 1, len(self.paths))
        tw, _ = fb.measure(t, "sans")
        fb.text(t, W - 32 - tw, 20, FG, 1, None, "sans")
        when = name[4:-4]
        if len(when) >= 15:
            when = "%s-%s-%s  %s:%s" % (when[:4], when[4:6], when[6:8], when[9:11], when[11:13])
        tw, _ = fb.measure(when, "mono")
        fb.text(when, W - 32 - tw, 64, DIM, 1, None, "mono")
        fb.rect(0, BOTTOM, W, H - BOTTOM, BAR)
        if self._sure is not None:
            fb.rrect(*self.DELETE, 18, BAD)
            center(fb, "SURE?", self.DELETE[0] + 95, self.DELETE[1] + 18, FG)
        else:
            button(fb, *self.DELETE, "DELETE", color=BAD)
        if self.pic:
            k = 1 if self.full else 2
            try:
                size = os.stat(self.paths[self.i])[6] / 1e6
            except OSError:
                size = 0
            fb.text("%d x %d" % (self.pic.width * k, self.pic.height * k), 32, BOTTOM + 44, FG, 1, None, "sans")
            fb.text("%.1f MB" % size, 32, BOTTOM + 84, DIM, 1, None, "mono")

    def _slid(self, x, y, w, h, z):
        """Draw the picture moved sideways by dx."""
        x0, x1 = max(0, x + self.dx), min(W, x + w + self.dx)
        if x1 - x0 < 16:
            return
        # its part from x0 to x1: a cut-out as wide as that, at the same scale
        share = (x1 - x0) / w
        mid = ((x0 + x1) / 2 - self.dx - x) / w - 0.5
        fit = max((x1 - x0) / self.pic.width, h / self.pic.height)
        zoom = max(1.0, (w / self.pic.width) * z / fit)
        self.pic.draw(self.fb, x0, y, x1 - x0, h, 0, False, zoom, None, mid if share < 1 else 0, self.py)

    # --- fingers ------------------------------------------------------------

    def on_touch(self, touch):
        pts = [touch.points[k] for k in sorted(touch.points)]
        if not pts:
            d, self._drag, self._pinch = self._drag, None, None
            if d:
                self._released(d)
            return True
        (x, y) = pts[0]
        if len(pts) > 1:
            dist = apart(pts[0], pts[1])
            self._eat = True
            self._drag = None
            self.dx = 0
            if dist:
                if self._pinch is None:
                    self._pinch = (dist, self.zoom)
                self._set_zoom(self._pinch[1] * dist / self._pinch[0])
        elif self._pinch is None:
            if self._drag is None:
                self._drag = [x, y, self.px, self.py, x, y]
                self._eat = False
            self._drag[4:] = [x, y]
            self._dragged()
        return True

    def _set_zoom(self, z):
        self.zoom = min(8.0, max(1.0, z))
        if self.zoom == 1:
            self.px = self.py = 0.0
        self._clamp()
        self._draw = True

    def _clamp(self):
        if self.pic:
            w, h, _, pw, ph = self._box()
            mx, my = max(0, (pw - w) / 2 / pw), max(0, (ph - h) / 2 / ph)
            self.px, self.py = min(mx, max(-mx, self.px)), min(my, max(-my, self.py))

    def _dragged(self):
        x0, y0, px, py, x, y = self._drag
        if abs(x - x0) > 16 or abs(y - y0) > 16:
            self._eat = True
        if not self._eat or not self.pic or not VY <= y0 < BOTTOM:
            return
        if self.zoom > 1:
            _, _, _, pw, ph = self._box()
            self.px, self.py = px - (x - x0) / pw, py - (y - y0) / ph
            self._clamp()
        else:
            self.dx = x - x0
        self._draw = True

    def _released(self, d):
        dx, dy = d[4] - d[0], d[5] - d[1]
        self.dx = 0
        self._draw = True
        if self.zoom > 1:
            return
        if dy > 200 and dy > 2 * abs(dx):
            self.app.ctx.shell.later(self.app.view_closed, self.deleted)
        elif abs(dx) > 100 and abs(dx) > abs(dy):
            i = self.i + (1 if dx < 0 else -1)
            if 0 <= i < len(self.paths):
                self._go(i)

    def on_tap(self, x, y):
        if self._eat:
            return
        if inside(x, y, self.BACK):
            self.app.view_closed(self.deleted)
        elif inside(x, y, self.DELETE):
            self._delete()
        elif VY <= y < BOTTOM:
            now = time.ticks_ms()
            if self._tap and time.ticks_diff(now, self._tap) < 350:
                self._tap = None
                if self.zoom > 1:
                    self._set_zoom(1)
                elif self.pic:
                    _, _, _, pw, ph = self._box()
                    self.zoom = 3.0
                    self.px, self.py = (x - W / 2) / pw, (y - VY - VH / 2) / ph
                    self._set_zoom(3.0)
            else:
                self._tap = now

    def _delete(self):
        if self._sure is None:
            self._sure = time.ticks_add(time.ticks_ms(), 3000)
            self._draw = True
            return
        self._sure = None
        try:
            os.remove(self.paths[self.i])
        except OSError as e:
            print("camera: not deleted:", e)
            return
        self.deleted = True
        del self.paths[self.i]
        if self.paths:
            self._go(min(self.i, len(self.paths) - 1))
        else:
            self.app.view_closed(True)
