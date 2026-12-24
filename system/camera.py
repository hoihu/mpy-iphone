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
#   path = cam.photo(full=False)         # at once, the frame just grabbed
#   cam.zoom = 2.0                       # the middle of the picture, 1.0 to 4.0
#   cam.stop()                           # powers the camera down
#
#   camera.snap("/tmp/test.jpg")         # one photo, start to stop
#   camera.sizes("rear")                 # every frame size a camera offers
#
# One camera runs at a time. It streams 4:3 frames from the whole sensor at a
# size made for the viewfinder (rear 1296x972, front 1280x960). photo() takes
# the rear camera to its full 3264x2448 for one picture and back, which
# takes about three seconds; the front camera has nothing larger to offer.
# A zoom is a cut-out: the viewfinder enlarges the middle of its frame, the
# photo is the middle of the full-size frame, smaller but as sharp (at 2x,
# 1632x1224 from the rear camera).
# The frames come out of the sensor lying on their side; draw() and photo()
# turn them upright for a phone held upright, and the front camera's
# viewfinder is mirrored (its photos are not).
#
# While a camera runs, and for two seconds after, the rear LED cannot be
# switched (torch.py): it shares the camera's I2C pads.
import os
import time

try:
    import v4l2
except ImportError:
    v4l2 = None

PHOTO_DIR = "/data/var/photos"
NAMES = {"rear": "Rear camera", "front": "Front camera"}
STREAM = {"rear": (1296, 972), "front": (1280, 960)}   # for the viewfinder
FULL = {"rear": (3264, 2448), "front": (1280, 960)}    # for photos
FPS = 30
SETTLE = 5   # frames to let pass after a change of size
ZOOM_MAX = 4.0
# V4L2_CID_CAMERA_SENSOR_ROTATION: how far to turn a frame anticlockwise to
# stand it upright
_CID_ROTATION = 0x009A0923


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
                if f.read().strip() == want:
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
        self._open(self.size)

    def _open(self, size):
        cap = v4l2.Capture(find(self.which), size[0], size[1], self.fps)
        try:
            try:
                self.rot = (360 - cap.ctrl(_CID_ROTATION)) % 360
            except OSError:
                self.rot = 90
            cap.start()
        except OSError:
            cap.close()
            raise
        self.cap = cap
        self.width, self.height = cap.width, cap.height

    def _wait(self, frames, timeout_ms=5000):
        """Let `frames` new frames pass."""
        end = self.cap.frames + frames
        deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
        while self.cap.frames < end:
            self.cap.grab(500)
            if time.ticks_diff(deadline, time.ticks_ms()) < 0:
                raise OSError("the camera sends no frames")

    def stop(self):
        if self.cap:
            self.cap.close()
            self.cap = None

    def grab(self, timeout_ms=0):
        """Take the newest frame; True if it is a new one."""
        return self.cap.grab(timeout_ms)

    def draw(self, fb, x, y, w, h, mirror=None):
        """The current frame, upright, filling a rectangle of an fbdev.FB."""
        if mirror is None:
            mirror = self.which == "front"
        self.cap.draw(fb, x, y, w, h, self.rot, mirror, self.zoom)

    def luma(self):
        """The current frame's mean brightness, 0..255."""
        return self.cap.luma()

    def photo(self, path=None, quality=92, full=True, thumb=None):
        """Save a JPEG and return its path: at the camera's full size
        (`full`, about three seconds on the rear camera), or else the
        current frame as it is; zoomed, its middle. `thumb`, an fbdev.FB,
        gets the picture."""
        if path is None:
            t = time.localtime()
            stem = "%s/IMG_%04d%02d%02d_%02d%02d%02d" % ((PHOTO_DIR,) + tuple(t[:6]))
            path, n = stem + ".jpg", 1
            while _exists(path):
                n += 1
                path = "%s_%d.jpg" % (stem, n)
        _mkdirs(path.rsplit("/", 1)[0])
        big = full and FULL[self.which] != (self.width, self.height)
        if big:
            self.cap.close()
            self.cap = None
            try:
                self._open(FULL[self.which])
                self._wait(SETTLE)
            except OSError:
                self.stop()
                self._open(self.size)
                raise
        try:
            # under another name until it is whole
            self.cap.save_jpeg(path + ".part", quality, self.rot, False, self.zoom)
            os.rename(path + ".part", path)
            if thumb is not None:
                self.cap.draw(thumb, 0, 0, thumb.width, thumb.height, self.rot, False, self.zoom)
        finally:
            if big:
                self.cap.close()
                self.cap = None
                self._open(self.size)
        return path


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def photos():
    """The saved photos' paths, oldest first."""
    try:
        names = sorted(n for n in os.listdir(PHOTO_DIR) if n.endswith(".jpg"))
    except OSError:
        return []
    return [PHOTO_DIR + "/" + n for n in names]


def snap(path=None, which="rear", settle=20, size=None):
    """One photo at `size` (the camera's full size if None): start the
    camera, let exposure and focus settle for `settle` frames, save, stop.
    Returns (path, mean brightness)."""
    cam = Camera(which, size or FULL[which])
    cam.start()
    try:
        cam._wait(settle, 8000)
        return cam.photo(path, full=False), cam.luma()
    finally:
        cam.stop()
