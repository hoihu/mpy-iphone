# MicroPython driver for the iPhone 6's cameras: the rear iSight camera and
# the front FaceTime camera, each a V4L2 capture device of the kernel's ISP
# driver (t8010_isp, running Apple's ISP firmware apple/isp-s5l8960x.bin).
#
#   import camera
#   cam = camera.Camera("rear")          # or "front"
#   cam.start()                          # boots the ISP and the sensor
#   if cam.grab(200):                    # a new frame within 200 ms?
#       cam.draw(fb, 0, 120, 750, 1000)  # upright into an fbdev.FB, filling the rectangle
#   path = cam.photo()                   # /data/var/photos/IMG_20261220_101500.jpg
#   path = cam.photo(hdr=True, look="Vivid", aspect=1)   # see Shot
#   cam.zoom = 2.0                       # the middle of the picture, 1.0 to 4.0
#   cam.stop()                           # powers the camera down
#
#   cam.set(ev=-1.0)                     # darker by a stop, -2.0 to 2.0
#   cam.set(shutter=1/30, iso=200)       # by hand; None: automatic again
#   cam.set(kelvin=5000)                 # white balance; None: automatic
#   cam.set(focus=0.8)                   # rear lens, 0 far to 1 near; None: automatic
#   cam.set(light=0.5)                   # the rear LED, 0 to 1
#   cam.point(0.3, 0.6)                  # focus and expose for this spot; None: all of it
#   cam.lock(True)                       # hold exposure, colour and focus
#   cam.info()                           # {"shutter": s, "iso": n, "kelvin": n, ...}
#
#   camera.snap("/tmp/test.jpg")         # one photo, start to stop
#   camera.sizes("rear")                 # every frame size a camera offers
#
# One camera runs at a time, at its full size all the time (rear 3264x2448,
# front 1280x960): a photo starts with the next frame. It is made of a burst
# of 3 to 12 frames, lined up and merged (modules/v4l2/photo.h): much less
# noise, and shadows that can be lifted. The work happens in the background,
# in one to two seconds; the viewfinder goes on.
#
# A dim scene gets longer exposures, down to 10 frames a second in the
# viewfinder. A photo of a very dim one ("night") takes frames of 1/8 s for
# over a second: hold still. A scene with highlights that are lost ("HDR") is
# exposed darker, and brightened from the merged frames; both can be.
#
# A zoom is a cut-out: the photo is the middle of the full-size frame,
# smaller but as sharp (at 2x, 1632x1224 from the rear camera).
# The frames come out of the sensor lying on their side; draw() and photo()
# turn them upright for a phone held upright, and the front camera's
# viewfinder is mirrored (its photos are not).
#
# While the rear camera runs, its firmware owns the LED (torch.py cannot
# switch it): cam.set(light=...). While a camera runs, and for two seconds
# after, torch.py's wires belong to the camera.
import os
import struct
import time

try:
    import v4l2
except ImportError:
    v4l2 = None

PHOTO_DIR = "/data/var/photos"
NAMES = {"rear": "Rear camera", "front": "Front camera"}
FULL = {"rear": (3264, 2448), "front": (1280, 960)}
STREAM = FULL
FPS = 30
ZOOM_MAX = 4.0
VIEW_FPS = 10        # how slow the viewfinder may get for a dim scene
SHOT_FPS = 15        # and a photo's frames: hands shake
NIGHT_FPS = 8
BASE_ISO = {"rear": 32, "front": 50}
LONGEST = 0.7        # seconds, by hand

# V4L2 controls (the last ones are this driver's own)
_ROTATION = 0x009A0923    # how far to turn a frame anticlockwise to stand it upright
_AE_MODE = 0x009A0901     # 0 auto, 1 manual
_EXPOSURE = 0x00980911    # microseconds
_GAIN = 0x009E0903        # 256 = 1
_EV = 0x009A0913          # 0..12: -2..+2 in thirds
_AWB = 0x0098090C
_KELVIN = 0x0098091A
_LOCK = 0x009A091B        # 1 exposure, 2 white balance, 4 focus
_AF = 0x009A090C
_FOCUS = 0x009A090A       # 0..255
_AF_START = 0x009A091C
_AF_STATUS = 0x009A091E   # 1 busy, 2 reached
_MAINS = 0x00980918
_LED = 0x009C0901         # 2 on
_LED_LEVEL = 0x009C0908   # 1..16
_MIN_FPS = 0x00981F02
_AE_WINDOW = 0x00981F03   # x | y << 8 | w << 16 | h << 24, in hundredths
_AF_WINDOW = 0x00981F04

# What a photo can look like: (contrast, saturation, warmth, fade) on top of
# the automatic development.
LOOKS = (
    ("Natural", (0.12, 1.06, 0.0, 0.0)),
    ("Vivid", (0.28, 1.35, 0.0, 0.0)),
    ("Warm", (0.15, 1.12, 0.6, 0.0)),
    ("Cool", (0.15, 1.02, -0.6, 0.0)),
    ("Fade", (-0.05, 0.75, 0.25, 0.8)),
    ("Mono", (0.18, 0.0, 0.0, 0.0)),
    ("Noir", (0.60, 0.0, 0.0, 0.0)),
)


def look_values(name):
    for n, v in LOOKS:
        if n == name:
            return v
    raise ValueError("no such look")


def find(which="rear"):
    """The /dev/videoN of a camera, or None."""
    want = NAMES[which]
    base = "/sys/class/video4linux"
    try:
        nodes = os.listdir(base)
    except OSError:
        return None
    for node in sorted(nodes):
        try:
            with open("%s/%s/name" % (base, node)) as f:
                if f.read().strip() == want and node.startswith("video"):
                    return "/dev/" + node
        except OSError:
            pass
    return None


def available():
    return v4l2 is not None and find("rear") is not None


def sizes(which="rear"):
    """The frame sizes a camera offers, [(width, height), ...]."""
    path = find(which)
    return v4l2.sizes(path) if path and v4l2 else []


def _mkdirs(path):
    parts = path.split("/")
    for i in range(2, len(parts) + 1):
        try:
            os.mkdir("/".join(parts[:i]))
        except OSError:
            pass


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _new_path():
    stem = "%s/IMG_%04d%02d%02d_%02d%02d%02d" % ((PHOTO_DIR,) + tuple(time.localtime()[:6]))
    path, n = stem + ".jpg", 1
    while _exists(path) or _exists(path + ".part"):
        n += 1
        path = "%s_%d.jpg" % (stem, n)
    return path


def frame_window(x, y, size, rot, mirror, zoom=1.0):
    """The spot (x, y) of the upright picture, 0..1 each way, as a window of
    the frame as it leaves the sensor, `size` hundredths on a side, in the
    driver's packing."""
    if mirror:
        x = 1 - x
    x, y = 0.5 + (x - 0.5) / zoom, 0.5 + (y - 0.5) / zoom
    if rot == 90:
        x, y = y, 1 - x
    elif rot == 180:
        x, y = 1 - x, 1 - y
    elif rot == 270:
        x, y = 1 - y, x
    px = min(100 - size, max(0, round(x * 100 - size / 2)))
    py = min(100 - size, max(0, round(y * 100 - size / 2)))
    return px | py << 8 | size << 16 | size << 24


class Camera:
    def __init__(self, which="rear", size=None, fps=FPS):
        if which not in NAMES:
            raise ValueError("rear or front")
        self.which = which
        self.size = size or STREAM[which]
        self.fps = fps
        self.cap = None
        self.rot = 90
        self.width = self.height = 0
        self.zoom = 1.0
        self.tables = None      # a look for the viewfinder: v4l2.tables()
        self.can = False        # the driver has the controls
        self.can_focus = False
        self.can_light = False
        # as set by set(), point() and lock(); None: automatic
        self.ev = 0.0
        self.shutter = self.iso = self.kelvin = self.focus = None
        self.light = 0.0
        self.spot = None
        self.locked = False
        self._led = None        # the LED driver's enable line

    # --- running --------------------------------------------------------------

    @property
    def running(self):
        return self.cap is not None

    @property
    def frames(self):
        return self.cap.frames if self.cap else 0

    def start(self):
        """Boot the camera (about a second). OSError if there is none."""
        if self.cap:
            return
        if v4l2 is None:
            raise OSError("this MicroPython has no v4l2 module")
        if find(self.which) is None:
            raise OSError("no %s (kernel without the ISP driver?)" % NAMES[self.which].lower())
        if self.which == "rear":
            self._led_enable()
        try:
            self._open()
        except OSError:
            self._led_release()
            raise

    def _open(self):
        cap = v4l2.Capture(find(self.which), self.size[0], self.size[1], self.fps)
        try:
            try:
                self.rot = (360 - cap.ctrl(_ROTATION)) % 360
            except OSError:
                self.rot = 90
            self.cap = cap
            self.can = self._has(_EV)
            self.can_focus = self.can and self._has(_AF)
            self.can_light = self.can and self._led is not None and self._has(_LED)
            # the driver keeps what the last program set: say all of it
            self._ctl(_LOCK, 0)
            self._ctl(_MAINS, 1)
            self._ctl(_MIN_FPS, VIEW_FPS)
            self._apply_all()
            cap.start(5)
        except OSError:
            self.cap = None
            cap.close()
            raise
        self.width, self.height = cap.width, cap.height

    def stop(self):
        if self.cap:
            if self.light:
                self._ctl(_LED, 0)
                self.light = 0.0
            self.cap.close()
            self.cap = None
        self._led_release()

    def _led_enable(self):
        # The firmware finds the LED driver chip only if it is enabled when
        # the camera starts. torch.py holds the same line while it shines.
        try:
            import torch
            t = torch._get()
            if t.en is None:
                t.en = torch.gpio.Pin(torch.PIN_EN, out=True, value=1)
                time.sleep_ms(6)
            self._led = t
        except (ImportError, AttributeError, OSError):
            self._led = None

    def _led_release(self):
        t, self._led = self._led, None
        if t is not None and t.en is not None:
            try:
                t.en.value(0)       # which turns the light off, whoever lit it
                t.en.close()
            except OSError:
                pass
            t.en = None
            t.is_on = False

    def grab(self, timeout_ms=0):
        """Take the newest frame; True if it is a new one."""
        return self.cap.grab(timeout_ms)

    def _wait(self, frames, timeout_ms=5000):
        """Let `frames` new frames pass."""
        end = self.cap.frames + frames
        deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
        while self.cap.frames < end:
            self.cap.grab(500)
            if time.ticks_diff(deadline, time.ticks_ms()) < 0:
                raise OSError("the camera sends no frames")

    def draw(self, fb, x, y, w, h, mirror=None, tables=None, zoom=None, spot=None):
        """The current frame, upright, filling a rectangle of an fbdev.FB.
        `tables` stands in for the viewfinder's look, `zoom` for its zoom;
        `spot`, (x, y) in 0..1, is then the middle."""
        if mirror is None:
            mirror = self.which == "front"
        x_, y_ = spot or (0.5, 0.5)
        if spot and zoom:           # a spot of the viewfinder's own cut-out
            x_, y_ = 0.5 + (x_ - 0.5) / self.zoom, 0.5 + (y_ - 0.5) / self.zoom
        self.cap.draw(fb, x, y, w, h, self.rot, mirror, zoom or self.zoom, tables or self.tables,
                      x_ - 0.5, y_ - 0.5)

    def luma(self):
        """The current frame's mean brightness, 0..255."""
        return self.cap.luma()

    def stats(self, columns=None):
        """The current frame's (mean 0..255, share of white, share of black,
        brightening it would get); `columns`, a bytearray, gets a histogram."""
        return self.cap.stats(columns)

    # --- controls -------------------------------------------------------------

    def _has(self, cid):
        try:
            self.cap.ctrl(cid)
            return True
        except OSError:
            return False

    def _ctl(self, cid, value):
        try:
            self.cap.ctrl(cid, int(value))
            return True
        except OSError:
            return False    # a kernel or a camera without it

    def _get(self, cid, default=None):
        try:
            return self.cap.ctrl(cid)
        except OSError:
            return default

    def _apply_exposure(self):
        if self.shutter is None and self.iso is None:
            self._ctl(_AE_MODE, 0)
            self._ctl(_EV, 6 + round(self.ev * 3))
            return
        now = self.info()       # one of the two by hand: the other as it is
        shutter = self.shutter or now["shutter"] or 1 / 30
        iso = self.iso or now["iso"] or BASE_ISO[self.which]
        self._ctl(_EXPOSURE, min(LONGEST, shutter) * 1000000)
        self._ctl(_GAIN, min(0x4000, max(0x100, iso * 256 / BASE_ISO[self.which])))
        self._ctl(_MIN_FPS, max(1, min(VIEW_FPS, int(0.98 / shutter))))
        self._ctl(_AE_MODE, 1)

    def _apply_colour(self):
        self._ctl(_AWB, self.kelvin is None)
        if self.kelvin is not None:
            self._ctl(_KELVIN, round(min(6500, max(2500, self.kelvin)) / 50) * 50)

    def _apply_focus(self):
        if self.can_focus:
            if self.focus is not None:
                self._ctl(_FOCUS, min(255, max(0, round(self.focus * 255))))
            self._ctl(_AF, self.focus is None)

    def _apply_spot(self):
        for cid, size in ((_AE_WINDOW, 24), (_AF_WINDOW, 20)):
            if cid == _AF_WINDOW and not self.can_focus:
                continue
            self._ctl(cid, 0 if self.spot is None else
                      frame_window(self.spot[0], self.spot[1], size, self.rot, self.which == "front", self.zoom))

    def _apply_light(self):
        if self.can_light:
            if self.light > 0:
                self._ctl(_LED_LEVEL, max(1, round(min(1.0, self.light) * 16)))
            self._ctl(_LED, 2 if self.light > 0 else 0)

    def _apply_all(self):
        if self.can:
            self._apply_exposure()
            self._apply_colour()
            self._apply_focus()
            self._apply_spot()
            # the light only once the camera runs: set(light=...)

    def set(self, **k):
        """Change settings, see the top of this file: ev, shutter, iso,
        kelvin, focus, light."""
        for name in k:
            if name not in ("ev", "shutter", "iso", "kelvin", "focus", "light"):
                raise ValueError(name)
            setattr(self, name, (k[name] or 0) if name == "light" else k[name])
        if not self.cap or not self.can:
            return
        if "shutter" in k or "iso" in k or "ev" in k:
            if self.shutter is None and self.iso is None:
                self._ctl(_MIN_FPS, VIEW_FPS)
            self._apply_exposure()
        if "kelvin" in k:
            self._apply_colour()
        if "focus" in k:
            self._apply_focus()
        if "light" in k:
            self._apply_light()

    @property
    def manual(self):
        return self.shutter is not None or self.iso is not None

    def point(self, x=None, y=None):
        """Expose and focus for a spot of the picture as draw() shows it,
        0..1 from the top left; without one, for all of it."""
        self.spot = None if x is None else (x, y)
        if self.cap and self.can:
            if self.locked:
                self.lock(False)
            self._apply_spot()
            if self.can_focus and self.focus is None:
                self._ctl(_AF_START, 0)

    def lock(self, on=True):
        """Hold exposure, white balance and focus as they are now."""
        self.locked = on
        if self.cap and self.can:
            self._ctl(_LOCK, (7 if self.can_focus else 3) if on else 0)

    def focusing(self):
        return bool(self.can_focus and self.focus is None and self._get(_AF_STATUS, 0) & 1)

    def info(self):
        """What the camera does now: shutter (seconds), iso, gain, kelvin,
        focus (0..1 or None); None where the driver cannot say."""
        us, gain, kelvin, focus = (self._get(c) if self.can else None for c in (_EXPOSURE, _GAIN, _KELVIN, _FOCUS))
        return {
            "shutter": us / 1000000 if us else None,
            "gain": gain / 256 if gain else None,
            "iso": round(gain / 256 * BASE_ISO[self.which]) if gain else None,
            "kelvin": kelvin,
            "focus": focus / 255 if focus is not None else None,
        }

    def dim(self):
        """The scene is too dark for a normal exposure."""
        if self.manual or not self.can:
            return False
        i = self.info()
        return bool(i["shutter"]) and (i["shutter"] > 0.9 / VIEW_FPS
                                      and self.stats()[0] < 90 * 2 ** min(0, self.ev))

    # --- photos ---------------------------------------------------------------

    def shoot(self, path=None, **options):
        """Begin a photo: a Shot, to be stepped with every new frame."""
        return Shot(self, path, **options)

    def photo(self, path=None, quality=95, full=True, thumb=None, **options):
        """Take a photo and return its path once it is written. With
        full=False, only the frame at hand goes into it. `thumb`, an
        fbdev.FB, gets the picture. The options are Shot's."""
        if not full:
            options.update(frames=1, hdr=False, night=False)
        shot = self.shoot(path, quality=quality, **options)
        try:
            while not shot.step():
                if shot.state == "work":
                    time.sleep_ms(20)
                    continue
                self._wait(1)
            if thumb is not None:
                shot.draw(thumb, 0, 0, thumb.width, thumb.height)
            return shot.path
        finally:
            shot.close()


def turned(which, side):
    """Shot's `turn` for the side of the phone that points up (what
    motion.side_up() says), None where it does not say."""
    turn = {"top": 0, "left": 90, "bottom": 180, "right": 270}.get(side)
    if turn is not None and which == "front":
        turn = -turn % 360      # it looks the other way
    return turn


class Shot:
    """One photo in the making. step() after every new frame of the camera,
    and now and then while state is "work", until it returns True:

      settle   the exposure for the burst sets in (flash, HDR, night)
      burst    frames are collected
      work     they are merged and written in the background; the camera is
               free again
      done     `path` is written; OSError from step() if it could not be

    hdr, night: True, False or "auto". flash: True, False or "auto" (rear).
    "screen": the caller lights the scene (a white display), from now until
    state is "work". look: a name of LOOKS. aspect: width by height for a
    phone held upright, 0 for the whole frame. turn: degrees clockwise that
    stand the picture upright when the phone is not (turned()).
    place: (lat, lon, alt) to write into the file."""

    def __init__(self, cam, path=None, quality=95, hdr="auto", night="auto", flash=False,
                 look="Natural", aspect=0, frames=None, place=None, turn=0):
        self.cam = cam
        self.path = path or _new_path()
        self.quality, self.aspect, self.place = quality, aspect, place
        self.style = look_values(look)
        self.zoom, self.rot = cam.zoom, (cam.rot + turn) % 360
        if turn % 180 and aspect:
            self.aspect = 1 / aspect
        self.state = "settle"
        self.result = None
        self.taken = 0
        self._photo = None
        self._undo = []
        self._steady = 0
        self._last = (0, 0)     # exposure and brightness, a frame ago
        self._passed = 0
        self._need = 0       # frames until a change of exposure shows
        self._light = cam.light
        mean, white, _, _ = cam.stats()
        i = cam.info()
        dim = cam.dim()
        auto = cam.can and not cam.manual and not cam.locked and frames != 1
        led = flash is True or (flash == "auto" and dim)
        self.flash = flash == "screen" or bool(cam.can_light and cam.can and led)
        self.night = auto and not self.flash and (night is True or (night == "auto" and dim))
        self.hdr = auto and not self.flash and (hdr is True or (hdr == "auto" and white > 0.012))
        if flash == "screen":
            self._need = 5
        elif self.flash:
            self._change(_LED_LEVEL, 16, None)
            self._change(_LED, 2, 2 if cam.light else 0)
            if auto:        # what is near gets most of the light: keep it from burning out
                self._change(_EV, max(0, 4 + round(cam.ev * 3)), 6 + round(cam.ev * 3))
        if self.hdr:
            # a stop and a third down, by night a stop: there is less to spare
            down = 3 if self.night else 4
            self._change(_EV, max(0, 6 + round(cam.ev * 3) - down), 6 + round(cam.ev * 3))
        if self.night:
            self._change(_MIN_FPS, NIGHT_FPS, VIEW_FPS)
        elif auto and i["shutter"] and i["shutter"] > 1.05 / SHOT_FPS:
            self._change(_MIN_FPS, SHOT_FPS, VIEW_FPS)
        gain = i["gain"] or 8
        self.want = frames or (12 if self.night or (self.hdr and gain >= 8) else 3 if gain < 1.5 else 5 if gain < 4 else 8)
        _mkdirs(self.path.rsplit("/", 1)[0])

    def _change(self, cid, value, back):
        if self.cam._ctl(cid, value):
            self._need = 5
            if back is not None:
                self._undo.append((cid, back))

    def _restore(self):
        for cid, value in reversed(self._undo):
            self.cam._ctl(cid, value)
        self._undo = []

    def step(self):
        """Advance; True when the photo is written."""
        if self.state == "settle":
            if not self._settled():
                return False
            if not self.cam.locked and not self.cam.manual and self.cam.can and self.want > 1:
                if self.cam._ctl(_LOCK, 7 if self.cam.can_focus else 3):
                    self._undo.append((_LOCK, 0))
            self._photo = v4l2.Photo(self.want)
            self.info = self.cam.info()
            self.state = "burst"
        if self.state == "burst":
            try:
                self.taken = self._photo.add(self.cam.cap)
            except OSError:
                if not self.taken:          # no memory for a single frame
                    self.close()
                    raise
                self.want = self.taken
            if self.taken >= self.want:
                self._restore()
                self._develop()
                self.state = "work"
            return False
        if self.state == "work":
            if self._photo.busy():
                return False
            self.state = "done"
            self.result = self._photo.result()
        return True

    def _settled(self):
        self._passed += 1
        if not self.cam.can:
            return True
        if self.cam.focusing() and self._passed < 25:
            return False
        if self._need == 0:
            return True
        i = self.cam.info()
        now = (i["shutter"] or 0) * (i["gain"] or 0)
        mean = self.cam.luma()
        # the numbers repeat for a frame or two on their way, and the picture
        # comes after them: both have to stand still
        same = abs(now - self._last[0]) <= 0.04 * now and abs(mean - self._last[1]) <= 3
        self._steady = self._steady + 1 if same else 0
        self._last = (now, mean)
        return self._passed >= self._need and (self._steady >= 4 or self._passed >= 36)

    def _develop(self):
        contrast, saturation, warmth, fade = self.style
        noisy = self.info["gain"] or 8
        sharpen = 0.9 if noisy < 4 else 0.7 if noisy < 16 else 0.45
        gain = 0        # as the scene wants it ...
        if self.cam.manual or self.cam.ev:
            gain = 1.6 if self.hdr else 1       # ... unless the user said
        look = (gain, 0.9 if self.hdr or self.flash else 0.6 if self.night else 0.4, contrast,
                1.25 if self.hdr else 1.12, sharpen, saturation, warmth, fade)
        exif = make_exif(self.cam.which, self.info, self.flash, self.cam.ev, self.cam.kelvin is not None,
                         self.zoom, self.place)
        self._photo.save(self.path, self.quality, self.rot, False, self.zoom, look, exif, self.aspect)

    def draw(self, fb, x, y, w, h):
        """The picture (once done), upright, filling a rectangle."""
        self._photo.draw(fb, x, y, w, h, self.rot, False, self.zoom)

    def close(self):
        """Let go of the frames; waits for the work to end."""
        if self.cam.running:
            self._restore()
        self._undo = []
        if self._photo is not None:
            self._photo.close()
            self._photo = None
        self.state = "done"


# --- EXIF -----------------------------------------------------------------------

def _ratio(v):
    """A positive number as a fraction that EXIF can hold."""
    if v <= 0:
        return 0, 1
    if v < 0.25:
        return 1, round(1 / v)
    return round(v * 1000), 1000


def _ifd(entries, base):
    """An image file directory: entries (tag, type, values) in tag order,
    what does not fit into 4 bytes behind it."""
    head = struct.pack("<H", len(entries))
    tail = b""
    after = base + 2 + 12 * len(entries) + 4
    for tag, kind, v in entries:
        if kind == 2:                   # text
            data = v.encode() + b"\0"
            n = len(data)
        elif kind == 7:                 # bytes as they are
            data, n = v, len(v)
        elif kind == 1:
            data, n = bytes(v), len(v)
        elif kind == 3:
            data, n = struct.pack("<%dH" % len(v), *v), len(v)
        elif kind == 4:
            data, n = struct.pack("<%dI" % len(v), *v), len(v)
        else:                           # 5 and 10: fractions, unsigned and signed
            data = b"".join(struct.pack("<II" if kind == 5 else "<ii", a, b) for a, b in v)
            n = len(v)
        if len(data) > 4:
            at = after + len(tail)
            tail += data + (b"\0" if len(data) & 1 else b"")
            data = struct.pack("<I", at)
        head += struct.pack("<HHI", tag, kind, n) + (data + b"\0\0\0\0")[:4]
    return head + b"\0\0\0\0" + tail


def _degrees(v):
    v = abs(v)
    d = int(v)
    m = int((v - d) * 60)
    return ((d, 1), (m, 1), (round(((v - d) * 60 - m) * 60 * 1000), 1000))


def make_exif(which, info, flash=False, ev=0.0, white_by_hand=False, zoom=1.0, place=None, now=None):
    """What a photo says about itself: camera, time, exposure, and the place
    if there is one."""
    stamp = "%04d:%02d:%02d %02d:%02d:%02d" % tuple((now or time.localtime())[:6])
    rear = which == "rear"
    exif = []
    if info.get("shutter"):
        exif.append((0x829A, 5, (_ratio(info["shutter"]),)))
    exif.append((0x829D, 5, ((22, 10),)))                           # f/2.2, both
    if info.get("iso"):
        exif.append((0x8827, 3, (min(65535, info["iso"]),)))
    exif += [
        (0x9000, 7, b"0221"),
        (0x9003, 2, stamp),
        (0x9204, 10, ((round(ev * 3), 3),)),
        (0x9209, 3, (1 if flash else 0,)),
        (0x920A, 5, ((415, 100) if rear else (265, 100),)),
        (0xA001, 3, (1,)),
        (0xA403, 3, (1 if white_by_hand else 0,)),
        (0xA404, 5, ((round(zoom * 100), 100),)),
        (0xA405, 3, (round((29 if rear else 31) * zoom),)),
    ]
    main = [
        (0x010F, 2, "Apple"),
        (0x0110, 2, "iPhone 6"),
        (0x0112, 3, (1,)),
        (0x0131, 2, "mpy-iphone"),
        (0x0132, 2, stamp),
        (0x8769, 4, (0,)),
    ]
    if place:
        main.append((0x8825, 4, (0,)))
    size = len(_ifd(main, 8))
    sub = _ifd(exif, 8 + size)
    main[5] = (0x8769, 4, (8 + size,))
    gps = b""
    if place:
        lat, lon = place[0], place[1]
        alt = place[2] if len(place) > 2 else None
        entries = [(0, 1, (2, 3, 0, 0)), (1, 2, "N" if lat >= 0 else "S"), (2, 5, _degrees(lat)),
                   (3, 2, "E" if lon >= 0 else "W"), (4, 5, _degrees(lon))]
        if alt is not None:
            entries += [(5, 1, (0 if alt >= 0 else 1,)), (6, 5, ((round(abs(alt) * 10), 10),))]
        at = 8 + size + len(sub)
        gps = _ifd(entries, at)
        main[6] = (0x8825, 4, (at,))
    return b"Exif\0\0II*\0\x08\0\0\0" + _ifd(main, 8) + sub + gps


def read_exif(path):
    """What a photo says about itself, as far as it does: shutter (s), iso,
    f, focal (mm on 35 mm film), flash, place (lat, lon)."""
    out = {}
    try:
        with open(path, "rb") as f:
            data = f.read(65536)
        at = 2
        while data[at] == 0xFF and data[at + 1] != 0xDA:
            size = data[at + 2] << 8 | data[at + 3]
            if data[at + 1] == 0xE1 and data[at + 4:at + 10] == b"Exif\0\0":
                _exif_into(out, data[at + 10:at + 2 + size])
                break
            at += 2 + size
    except (OSError, IndexError, ValueError, KeyError, ZeroDivisionError):
        pass        # (what was found until then stays)
    return out


def _exif_into(out, t):
    end = "<" if t[:2] == b"II" else ">"

    def read(at):
        tags = {}
        for i in range(struct.unpack_from(end + "H", t, at)[0]):
            tag, kind, n = struct.unpack_from(end + "HHI", t, at + 2 + 12 * i)
            size, code = {1: (1, "B"), 2: (1, "s"), 3: (2, "H"), 4: (4, "I"), 5: (8, "II"),
                          10: (8, "ii")}.get(kind, (0, ""))
            if not size or n > 64:
                continue
            p = at + 10 + 12 * i
            if n * size > 4:
                p = struct.unpack_from(end + "I", t, p)[0]
            if kind == 2:
                tags[tag] = bytes(t[p:p + n]).rstrip(b"\0")
                continue
            v = [struct.unpack_from(end + code, t, p + size * k) for k in range(n)]
            tags[tag] = [a[0] / a[1] if a[1] else 0 for a in v] if size == 8 else [a[0] for a in v]
        return tags

    main = read(struct.unpack_from(end + "I", t, 4)[0])
    if 0x8769 in main:
        e = read(main[0x8769][0])
        for name, tag in (("shutter", 0x829A), ("f", 0x829D), ("iso", 0x8827), ("focal", 0xA405), ("flash", 0x9209)):
            if e.get(tag):
                out[name] = e[tag][0]
    if 0x8825 in main:
        g = read(main[0x8825][0])
        lat, lon = [g[k][0] + g[k][1] / 60 + g[k][2] / 3600 for k in (2, 4)]
        out["place"] = (-lat if g.get(1) == b"S" else lat, -lon if g.get(3) == b"W" else lon)


# --- the saved ones ---------------------------------------------------------------

def photos():
    """The saved photos' paths, oldest first."""
    try:
        names = sorted(n for n in os.listdir(PHOTO_DIR) if n.endswith(".jpg"))
    except OSError:
        return []
    return [PHOTO_DIR + "/" + n for n in names]


def snap(path=None, which="rear", settle=20, size=None, **options):
    """One photo, at the camera's full size unless told otherwise: start the
    camera, let exposure and focus settle for `settle` frames, save, stop.
    Returns (path, mean brightness)."""
    cam = Camera(which, size)
    cam.start()
    try:
        cam._wait(settle, 8000)
        luma = cam.luma()
        return cam.photo(path, **options), luma
    finally:
        cam.stop()
