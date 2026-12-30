# The saved photos and what belongs to them: the list by days, their previews,
# the hearts, and a trash that Undo takes them out of again. The Photos app
# (apps/photos.py) shows it all.
#
#   a = album.Album()
#   a.scan()                     # look at the directory; True if it changed
#   a.photos                     # the Photos, newest first
#   a.thumb(p)                   # its preview, an fbdev.FB of SIDE x SIDE, or
#                                # None: there is none yet
#   a.small(p)                   # the whole photo as on the screen, 1/SMALL as
#                                # large, a new FB (or None): for when it has
#                                # to be there at once
#   a.make()                     # make the next one that is missing; its Photo
#   a.delete([p, ...])           # into the trash ...
#   a.undo()                     # ... and back, or
#   a.purge()                    # gone for good
#
# The photos are camera.PHOTO_DIR's *.jpg. A preview is the middle of the
# picture as raw pixels in THUMBS, the small one behind it in the same file:
# 490 kB, but read in a fraction of a millisecond, where the photo itself
# takes 35 ms to decode.
import json
import os
import time

import micropython

import camera
import fbdev

DIR = camera.PHOTO_DIR
TRASH = DIR + "/.trash"
THUMBS = "/data/var/thumbs"
HEARTS = "/data/var/photos.json"
SIDE = 248
FINE = 3            # drawn so many times larger and then made small: no jagged edges
SMALL = 4
SW, SH = 752 // SMALL, 1336 // SMALL
CACHE = 150         # previews kept in memory, 36 MB

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")


@micropython.viper
def _shrink(dst, dst_stride: int, src, src_stride: int, w: int, h: int, k: int):
    """dst (w x h pixels) from src, k times as large: each pixel the mean of
    k x k."""
    d0 = ptr8(dst)
    s0 = ptr8(src)
    n = k * k
    y = 0
    while y < h:
        d = ptr32(int(d0) + y * dst_stride)
        x = 0
        while x < w:
            rb = 0
            g = 0
            j = 0
            while j < k:
                s = ptr32(int(s0) + (y * k + j) * src_stride + x * k * 4)
                i = 0
                while i < k:
                    v = int(s[i])
                    rb += v & 0xFF00FF
                    g += v & 0x00FF00
                    i += 1
                j += 1
            d[x] = (((rb >> 16) // n) << 16) | (((g >> 8) // n) << 8) | ((rb & 0xFFFF) // n)
            x += 1
        y += 1


def shrink(src, k):
    """A picture as a new FB, k times smaller."""
    out = fbdev.FB(None, src.width // k, src.height // k)
    _shrink(out, out.stride, src, src.stride, out.width, out.height, k)
    return out


class Photo:
    def __init__(self, name):
        self.name = name
        self.path = DIR + "/" + name
        s = name[4:12] + name[13:19]
        if not (name.startswith("IMG_") and len(s) == 14 and s.isdigit()):
            # not one of the camera's: the file's own time
            try:
                s = "%04d%02d%02d%02d%02d%02d" % time.localtime(os.stat(self.path)[8])[:6]
            except OSError:
                s = "19700101000000"
        self.when = s           # YYYYMMDDhhmmss
        self.bad = False        # it cannot be read

    @property
    def size(self):
        try:
            return os.stat(self.path)[6]
        except OSError:
            return 0


def day_name(when, now=None):
    """A photo's day, as one says it."""
    now = now or time.localtime()
    y, m, d = int(when[:4]), int(when[4:6]), int(when[6:8])
    try:
        noon = time.mktime((y, m, d, 12, 0, 0, 0, 0, -1))
        ago = (time.mktime((now[0], now[1], now[2], 12, 0, 0, 0, 0, -1)) - noon + 43200) // 86400
    except (OverflowError, ValueError):
        ago = -1
    if ago == 0:
        return "Today"
    if ago == 1:
        return "Yesterday"
    if 1 < ago < 7:
        return DAYS[time.localtime(noon)[6]]
    if not 1 <= m <= 12:
        return "Some day"
    return "%d %s" % (d, MONTHS[m - 1]) + ("" if y == now[0] else " %d" % y)


def _names(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


class Album:
    def __init__(self):
        self.photos = []
        self.hearts = set()
        self.trash = []         # what undo() brings back
        self._cache = {}        # name -> FB
        self._made = set()      # names with a preview on the disk
        self._work = None       # the large picture that a preview is made from
        self._next = 0
        try:
            with open(HEARTS) as f:
                self.hearts = set(json.load(f)["hearts"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        for d in (DIR, TRASH, THUMBS):
            camera._mkdirs(d)
        # deleted before a restart that came too soon for purge()
        for n in _names(TRASH):
            _remove(TRASH + "/" + n)

    def close(self):
        self.purge()
        self.spare()

    def spare(self):
        """Let go of the memory."""
        for fb in self._cache.values():
            fb.close()
        self._cache = {}
        if self._work:
            self._work.close()
            self._work = None

    # --- the list -------------------------------------------------------------

    def scan(self):
        names = set(n for n in _names(DIR) if n.endswith(".jpg"))
        old = {p.name: p for p in self.photos}
        made = set(n[:-4] for n in _names(THUMBS) if n.endswith(".raw"))
        kept = names.union(p.name for p in self.trash)
        for n in made - kept:       # its photo was deleted by somebody else
            _remove("%s/%s.raw" % (THUMBS, n))
        self._made = made & kept
        self._next = 0
        if len(old) == len(names) and all(n in old for n in names):
            return False
        for n in old:
            if n not in names:
                self._drop(n)
        self._sort([old.get(n) or Photo(n) for n in names])
        return True

    def _sort(self, photos):
        photos.sort(key=lambda p: (p.when, p.name), reverse=True)
        self.photos = photos

    def heart(self, photos, on):
        for p in photos:
            if on:
                self.hearts.add(p.name)
            else:
                self.hearts.discard(p.name)
        self._save()

    def _save(self):
        try:
            with open(HEARTS + ".new", "w") as f:
                json.dump({"hearts": sorted(self.hearts)}, f)
            os.rename(HEARTS + ".new", HEARTS)
        except OSError as e:
            print("album: hearts not saved:", e)

    # --- the trash --------------------------------------------------------------

    def delete(self, photos):
        """Into the trash; what was there before is gone for good. Returns how
        many went."""
        self.purge()
        gone = []
        for p in photos:
            try:
                os.rename(p.path, TRASH + "/" + p.name)
                gone.append(p)
            except OSError as e:
                print("album: %s not deleted: %s" % (p.name, e))
        names = set(p.name for p in gone)
        self.trash = gone
        self.photos = [p for p in self.photos if p.name not in names]
        self._next = 0
        return len(gone)

    def undo(self):
        """Out of the trash again. Returns the photos that came back."""
        back, self.trash = self.trash, []
        came = []
        for p in back:
            try:
                os.rename(TRASH + "/" + p.name, p.path)
                came.append(p)
            except OSError as e:
                print("album: %s lost: %s" % (p.name, e))
        self._sort(self.photos + came)
        self._next = 0
        return came

    def purge(self):
        gone, self.trash = self.trash, []
        if not gone:
            return
        loved = False
        for p in gone:
            _remove(TRASH + "/" + p.name)
            _remove(self._file(p.name))
            self._drop(p.name)
            self._made.discard(p.name)
            if p.name in self.hearts:
                self.hearts.discard(p.name)
                loved = True
        if loved:
            self._save()

    # --- the previews -------------------------------------------------------------

    def _file(self, name):
        return "%s/%s.raw" % (THUMBS, name)

    def _drop(self, name):
        fb = self._cache.pop(name, None)
        if fb:
            fb.close()

    def thumb(self, p):
        fb = self._cache.get(p.name)
        if fb is not None or p.name not in self._made:
            return fb
        fb = fbdev.FB(None, SIDE, SIDE)
        try:
            with open(self._file(p.name), "rb") as f:
                whole = f.readinto(fb) == SIDE * SIDE * 4
        except OSError:
            whole = False
        if not whole:
            fb.close()
            self._made.discard(p.name)
            self._next = 0
            return None
        self._cache[p.name] = fb
        return fb

    def small(self, p):
        if p.name not in self._made:
            return None
        fb = fbdev.FB(None, SW, SH)
        try:
            with open(self._file(p.name), "rb") as f:
                f.seek(SIDE * SIDE * 4)
                if f.readinto(fb) == SW * SH * 4:
                    return fb
        except OSError:
            pass
        fb.close()
        return None

    def trim(self, near):
        """Keep the memory in bounds: previews of photos not in `near` (names)
        go when there are too many."""
        if len(self._cache) > CACHE:
            for n in list(self._cache):
                if n not in near:
                    self._drop(n)

    def make(self, first=()):
        """Make one missing preview, of the photos in `first` before all
        others. Returns its Photo, None when none is missing."""
        for p in first:
            if p.name not in self._made and not p.bad:
                return self._make(p)
        while self._next < len(self.photos):
            p = self.photos[self._next]
            if p.name not in self._made and not p.bad:
                return self._make(p)
            self._next += 1
        if self._work:
            self._work.close()
            self._work = None
        return None

    def _make(self, p):
        try:
            pic = camera.v4l2.Jpeg(p.path, 2)
        except (OSError, AttributeError, MemoryError) as e:
            print("album: %s: %s" % (p.name, e))
            p.bad = True
            return p
        if self._work is None:
            self._work = fbdev.FB(None, SIDE * FINE, SIDE * FINE)
        pic.draw(self._work, 0, 0, SIDE * FINE, SIDE * FINE)
        fb = shrink(self._work, FINE)
        # the whole of it, by way of twice the size
        s = min(SW / pic.width, SH / pic.height) * 2
        w, h = min(SW * 2, int(pic.width * s + 0.5)), min(SH * 2, int(pic.height * s + 0.5))
        self._work.rect(0, 0, SW * 2, SH * 2, 0)
        pic.draw(self._work, (SW * 2 - w) // 2, (SH * 2 - h) // 2, w, h)
        pic.close()
        small = fbdev.FB(None, SW, SH)
        _shrink(small, small.stride, self._work, self._work.stride, SW, SH, 2)
        self._drop(p.name)
        self._cache[p.name] = fb
        path = self._file(p.name)
        try:
            with open(path + ".new", "wb") as f:
                f.write(fb)
                f.write(small)
            os.rename(path + ".new", path)
        except OSError as e:
            print("album: preview not saved:", e)       # it lasts as long as the memory
        small.close()
        self._made.add(p.name)
        return p
