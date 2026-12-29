# Checks system/camera.py's bookkeeping, without a camera, with any Python:
#   python3 camera_check.py SYSTEM_DIR
# The EXIF block is read back with Pillow if there is one.
import io
import os
import sys
import tempfile

sys.path.insert(0, sys.argv[1])
import camera

failed = 0


def check(what, got, want):
    global failed
    ok = got == want
    failed += not ok
    print("%-46s %s" % (what, "ok" if ok else "FAILED: %r, not %r" % (got, want)))


def parts(v):
    return v & 255, v >> 8 & 255, v >> 16 & 255, v >> 24


# the sensor lies on its side: upright after a quarter turn clockwise, its left
# edge is at the top and its bottom edge on the left
check("middle", parts(camera.frame_window(0.5, 0.5, 20, 90, False)), (40, 40, 20, 20))
check("top left of the upright picture", parts(camera.frame_window(0, 0, 20, 90, False)), (0, 80, 20, 20))
check("top right", parts(camera.frame_window(1, 0, 20, 90, False)), (0, 0, 20, 20))
check("bottom left, mirrored", parts(camera.frame_window(0, 1, 20, 90, True)), (80, 0, 20, 20))
check("top left at zoom 2", parts(camera.frame_window(0, 0, 20, 90, False, 2.0)), (15, 65, 20, 20))
check("not turned", parts(camera.frame_window(0.25, 0.75, 10, 0, False)), (20, 70, 10, 10))
check("packed value is a positive int32", 0 < camera.frame_window(1, 1, 24, 270, False) < 1 << 31, True)

info = {"shutter": 1 / 15, "iso": 544}
now = (2026, 12, 29, 19, 5, 9, 0, 0)
block = camera.make_exif("rear", info, True, -1 / 3, True, 2.0, (-33.8567844, 151.2152967, 12.3), now)
check("starts as EXIF", block[:14], b"Exif\0\0II*\0\x08\0\0\0")
try:
    from PIL import Image
except ImportError:
    print("no Pillow: EXIF not read back")
else:
    f = io.BytesIO()
    Image.new("RGB", (16, 16)).save(f, "JPEG", exif=block)
    e = Image.open(f).getexif()
    x, g = e.get_ifd(0x8769), e.get_ifd(0x8825)
    check("model, time", (e[0x110], e[0x132]), ("iPhone 6", "2026:12:29 19:05:09"))
    check("shutter 1/15, ISO", (round(1 / x[0x829A]), x[0x8827]), (15, 544))
    check("bias, flash", (round(float(x[0x9204]), 2), x[0x9209]), (-0.33, 1))
    check("focal length, as on 35 mm film at 2x", (float(x[0x920A]), x[0xA405]), (4.15, 58))
    lat = sum(float(v) / 60 ** i for i, v in enumerate(g[2]))
    lon = sum(float(v) / 60 ** i for i, v in enumerate(g[4]))
    check("place", (g[1], round(lat, 5), g[3], round(lon, 5), float(g[6])), ("S", 33.85678, "E", 151.2153, 12.3))
    plain = camera.make_exif("front", {}, now=now)
    f = io.BytesIO()
    Image.new("RGB", (16, 16)).save(f, "JPEG", exif=plain)
    e = Image.open(f).getexif()
    check("without a place, no GPS block", (0x8825 in e, e.get_ifd(0x8769)[0xA405]), (False, 31))


class Fake:
    """A camera that shows what it is told to."""
    which, can, can_focus, can_light, manual, locked = "rear", True, True, True, False, False
    zoom, rot, light, ev, kelvin, running = 1.0, 90, 0.0, 0.0, None, True

    def __init__(self, mean=110, white=0.0, shutter=1 / 60, gain=2.0):
        self.s, self.i, self.said = (mean, white, 0, 1), {"shutter": shutter, "gain": gain, "iso": 64}, {}

    def stats(self):
        return self.s

    def info(self):
        return self.i

    def luma(self):
        return self.s[0]

    def focusing(self):
        return False

    def dim(self):
        return camera.Camera.dim(self)

    def _ctl(self, cid, v):
        self.said[cid] = v
        return True


def plan(cam, **k):
    s = camera.Shot(cam, os.path.join(tempfile.gettempdir(), "x.jpg"), **k)
    return ("night " if s.night else "") + ("hdr " if s.hdr else "") + ("flash " if s.flash else "") + str(s.want)


dark = dict(mean=60, shutter=0.1, gain=30)
check("daylight", plan(Fake(gain=1.0)), "3")
check("a window in the picture", plan(Fake(white=0.05, gain=1.0)), "hdr 3")
check("indoors", plan(Fake()), "5")
check("indoors with a lamp, noisy", plan(Fake(white=0.05, gain=12)), "hdr 12")
check("dark", plan(Fake(**dark)), "night 12")
check("dark, with a lamp", plan(Fake(white=0.05, **dark)), "night hdr 12")
check("dark, flash as needed", plan(Fake(**dark), flash="auto"), "flash 8")
check("flash as needed by day", plan(Fake(), flash="auto"), "5")
check("dark, everything off", plan(Fake(white=0.05, **dark), hdr=False, night=False), "8")
check("one frame", plan(Fake(white=0.05, **dark), frames=1), "1")
c = Fake(**dark)
c.ev = -1.0
c.s = (50, 0, 0, 1)
check("dark on purpose is not night", plan(c), "8")
c = Fake(white=0.05, **dark)
s = camera.Shot(c, os.path.join(tempfile.gettempdir(), "x.jpg"))
s._restore()
check("all is put back after the burst", (c.said[camera._EV], c.said[camera._MIN_FPS]), (6, camera.VIEW_FPS))
check("on its left side", (camera.turned("rear", "right"), camera.turned("front", "right")), (270, 90))
check("flat on a table", camera.turned("rear", "front"), None)
s = camera.Shot(Fake(), os.path.join(tempfile.gettempdir(), "x.jpg"), aspect=9 / 16, turn=90)
check("16:9 held sideways", (s.rot, round(s.aspect, 3)), (180, 1.778))
sys.exit(1 if failed else 0)
