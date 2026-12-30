# The Photos app: every saved photo by day, and each of them on the whole
# screen. What there is, and the previews, hearts and trash: album.py.
#
#   All photos    tap one         opens it
#                 hold one        select several: a heart for all, or delete
#                 heart, top      only those with a heart
#   One photo     swipe           the next, the one before
#                 pinch, 2 taps   zoom
#                 pull down       back to all of them; so does pinching it small
#                 tap             the bars away, and back
#
# What makes it quick: the photo at hand and its neighbours are kept decoded
# and drawn (Page), so that a swipe only copies pixels, and previews are read
# as raw pixels. All that takes longer (35 ms to decode a photo) waits for a
# moment without a finger or a movement, a photo at a time.
#
# Camera opens it at the newest photo: ctx.open("photos", last=True,
# back="camera"); the arrow at the top left then leads back there.
APP = {"title": "Photos", "color": 0x5AD1B0, "quick": True}
ICON = """
tile 6BE3C0 14748C
box 17 22 66 56 9 FFFFFF
box 23 28 54 44 4 9ADCFF
disc 64 41 6.5 FFC62E
poly 23A67F 23 68 41 45 59 72 23 72
poly 157A66 46 72 62 54 77 68 77 72
"""

import math
import time

import album
import appkit
import camera
import fbdev
import icons
import ui
from ui import W, H, FG, DIM, MUTED, CARD, CARD_HI, LINE, ACCENT, BAD

try:
    import haptic
except ImportError:
    haptic = None

BG = 0x05070D
HEART = 0xFF4F6D
CELL, GAP = album.SIDE, 3
TOP = 116                   # the grid's bar
HEAD = 76                   # a day's line
FOOT = 70                   # room below the last row
BAR_T, BAR_B = 112, 136     # the bars over a photo
EDGE = 44                   # a touch from the screen's edge is the shell's (status, launcher)
SLOP = 14
HOLD_MS = 420
UNDO_MS = 6000
TWICE_MS = 240              # two taps within this are a double one
APART = 26                  # between two photos on the way past
MAX_ZOOM = 8.0
FRAME_MS = 8                # while something moves: the display sets the pace


def ease(u):
    return 1.0 - (1.0 - u) ** 3


def center(fb, text, x, y, color, font="sans"):
    ui.text_center(fb, text, y, color, font, int(x))


def place(fb, pic, x, y, w, h):
    """A picture into a rectangle that may reach beyond the screen: it fills
    it, the rest cropped evenly."""
    x0, y0, x1, y1 = max(0, int(x + 0.5)), max(0, int(y + 0.5)), min(W, int(x + w + 0.5)), min(H, int(y + h + 0.5))
    vw, vh = x1 - x0, y1 - y0
    if vw < 2 or vh < 2:
        return
    pw, ph = pic.width, pic.height
    s = max(w / pw, h / ph)
    pic.draw(fb, x0, y0, vw, vh, 0, False, max(1.0, s / max(vw / pw, vh / ph)), None,
             ((x0 + x1) / 2 - x - w / 2) / (pw * s), ((y0 + y1) / 2 - y - h / 2) / (ph * s))


# --- icons: drawn large and made small, white (or a colour) on black. They are
# added to what is there (blit's mode 2), so their edges are smooth on any
# dark ground.

def _heart(fb, u, r, inset, color):
    """A heart in a square of 24 units: two circles, and the lines from them
    to the tip."""
    cx, cy, tip = 4.6, 8.8, 20.8
    d = math.sqrt(cx * cx + (tip - cy) ** 2)
    tip -= inset / math.cos(math.atan2(tip - cy, cx) - math.acos(5.1 / d)) if inset else 0
    d = math.sqrt(cx * cx + (tip - cy) ** 2)
    a = math.atan2(tip - cy, cx) + math.acos(min(1.0, r / d))
    tx, ty = cx - r * math.cos(a), cy + r * math.sin(a)     # where the line leaves the circle
    for side in (-1, 1):
        fb.disc(int((12 + side * cx) * u), int(cy * u), int(r * u), color)
    ex = cx + abs(tx - cx)
    fb.quad(int((12 - ex) * u), int(ty * u), int(12 * u), int(tip * u),
            int((12 + ex) * u), int(ty * u), int(12 * u), int(cy * u), color)


def make_icon(name, size, color=FG):
    k = 4
    fb = fbdev.FB(None, size * k, size * k)
    fb.fill(0)
    u = size * k / 24

    def line(*p):
        w = 1.9 * u
        for i in range(0, len(p) - 2, 2):
            fb.line(int(p[i] * u), int(p[i + 1] * u), int(p[i + 2] * u), int(p[i + 3] * u), color, int(w))
        for i in range(0, len(p), 2):
            fb.disc(int(p[i] * u), int(p[i + 1] * u), int(w / 2), color)

    if name == "heart":
        _heart(fb, u, 5.1, 0, color)
    elif name == "heart_line":
        _heart(fb, u, 5.1, 0, color)
        _heart(fb, u, 3.3, 1.8, 0)
    elif name == "back":
        line(15.5, 4, 7.5, 12, 15.5, 20)
    elif name == "tick":
        line(5.5, 12.5, 10, 17, 18.5, 7.5)
    elif name == "info":
        fb.ring(12 * u, 12 * u, int(10 * u), int(1.8 * u), color)
        fb.disc(12 * u, int(7.4 * u), int(1.4 * u), color)
        line(12, 11.4, 12, 16.8)
    elif name == "trash":
        line(4, 6.2, 20, 6.2)
        line(9, 6.2, 9.6, 3.4, 14.4, 3.4, 15, 6.2)
        line(5.8, 6.2, 6.8, 20.6, 17.2, 20.6, 18.2, 6.2)
        line(10, 10, 10.3, 17)
        line(14, 10, 13.7, 17)
    out = icons.shrink(fb, k)
    fb.close()
    return out


class Main(appkit.App):
    def open(self):
        self.album = album.Album()
        self.shown = []         # the photos in the grid
        self.rows = []          # [(y, height, a day's name or None, the first one's index, how many)]
        self.length = 0
        self.only = False       # those with a heart
        self.scroll = 0.0
        self.speed = 0.0        # px/s, once the finger has let go
        self.grab = None        # [x, y, the scroll then, what it does, last y, when, when it landed]
        self.taken = False      # this touch was a scroll or a hold: its tap is none
        self.picked = None      # the names selected, while selecting
        self.view = None        # the photo on the whole screen
        self.under = None       # the grid, for the time it shows behind a photo
        self.toast = None       # (what was deleted, until when)
        self.icons = {}
        self._t = time.ticks_ms()
        self.album.scan()
        self.fill()
        self.subscribe("photo", self.on_photo)

    @property
    def dots(self):
        return self.view is None and self.picked is None

    def preview(self):
        self.arrive()
        self.tick()

    def enter(self):
        self.on_photo(None)
        self.arrive()
        self.dirty = True

    def arrive(self):
        """Do what ctx.open() asked for."""
        a, self.args = self.args, {}
        if a.get("last"):
            self.only, self.picked = False, None
            self.fill()
            if self.shown:
                self.show(0, back=a.get("back"))
        self.dirty = True

    def leave(self):
        self.forget()
        self.grab, self.speed, self.picked = None, 0.0, None
        if self.view:
            self.view.rest()
        self._no_under()
        self.dirty = True

    def close(self):
        self.leave()
        self.view = None
        self.album.close()
        for fb in self.icons.values():
            fb.close()
        self.icons = {}

    def spare(self):
        self.album.spare()

    def on_photo(self, _):
        if self.album.scan():
            self.changed()

    def changed(self):
        """The photos are others than before: the grid, and the photo in
        front if it is still there."""
        self.fill()
        if self.view:
            self.view.relist()

    def icon(self, fb, name, x, y, size=52, color=FG):
        """An icon around a point."""
        k = (name, size, color)
        if k not in self.icons:
            self.icons[k] = make_icon(name, size, color)
        fb.blit(self.icons[k], int(x - size / 2), int(y - size / 2), 2)

    # --- what is in the grid ------------------------------------------------------

    def fill(self):
        hearts = self.album.hearts
        self.shown = [p for p in self.album.photos if p.name in hearts] if self.only else self.album.photos
        now = time.localtime()
        rows, y, i, n = [], 0, 0, len(self.shown)
        while i < n:
            day = self.shown[i].when[:8]
            j = i
            while j < n and self.shown[j].when[:8] == day:
                j += 1
            rows.append((y, HEAD, album.day_name(day, now), i, j - i))
            y += HEAD
            while i < j:
                rows.append((y, CELL + GAP, None, i, min(3, j - i)))
                y += CELL + GAP
                i += 3
            i = j
        self.rows, self.length = rows, y + FOOT
        self.scroll = min(self.scroll, float(self.depth))
        self.dirty = True

    @property
    def depth(self):
        return max(0, self.length + (BAR_B - FOOT if self.picked is not None else 0) - (H - TOP))

    def visible(self):
        """The rows on the screen: their numbers from, to."""
        y, rows = int(self.scroll), self.rows
        lo, hi = 0, len(rows)
        while lo < hi:
            mid = (lo + hi) // 2
            if rows[mid][0] + rows[mid][1] <= y:
                lo = mid + 1
            else:
                hi = mid
        hi = lo
        while hi < len(rows) and rows[hi][0] < y + H - TOP:
            hi += 1
        return lo, hi

    def in_sight(self):
        lo, hi = self.visible()
        out = []
        for _, _, day, i, n in self.rows[lo:hi]:
            if day is None:
                out.extend(self.shown[i:i + n])
        return out

    def cell(self, i):
        """Where a photo of the grid is: (x, y) on the screen."""
        lo, hi = 0, len(self.rows)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.rows[mid][3] + (0 if self.rows[mid][2] else 1) <= i:
                lo = mid + 1
            else:
                hi = mid
        # the last row that begins at or before it
        r = self.rows[lo - 1] if lo and self.rows[lo - 1][2] is None else self.rows[min(lo, len(self.rows) - 1)]
        return (i - r[3]) * (CELL + GAP), TOP + r[0] - int(self.scroll)

    def hit(self, x, y):
        """The photo at a point of the screen, its index, or None."""
        if y < TOP:
            return None
        lo, hi = self.visible()
        for ry, h, day, i, n in self.rows[lo:hi]:
            y0 = TOP + ry - int(self.scroll)
            if y0 <= y < y0 + h:
                k = min(2, x // (CELL + GAP))
                return i + k if day is None and k < n else None
        return None

    # --- drawing --------------------------------------------------------------------

    def paint(self, fb, hole=None):
        """The grid; the photo `hole` is left out (it is on its way there)."""
        fb.rect(0, TOP, W, H - TOP, BG)
        alb, off = self.album, TOP - int(self.scroll)
        lo, hi = self.visible()
        for y, h, day, i, n in self.rows[lo:hi]:
            y += off
            if day is not None:
                fb.text(day, 24, y + 24, FG, 1, None, "sans")
                num = "%d" % n
                fb.text(num, W - 30 - fb.measure(num, "sans")[0], y + 24, MUTED, 1, None, "sans")
                continue
            for k in range(n):
                p, x = self.shown[i + k], k * (CELL + GAP)
                t = None if i + k == hole else alb.thumb(p)
                if t:
                    fb.blit(t, x, y)
                else:
                    fb.rect(x, y, CELL, CELL, CARD)
                    if p.bad:
                        center(fb, "not readable", x + CELL // 2, y + CELL // 2 - 18, MUTED)
                if i + k == hole:
                    continue
                if p.name in alb.hearts:
                    fb.disc(x + 26, y + CELL - 26, 18, 0, 110)
                    self.icon(fb, "heart", x + 26, y + CELL - 25, 24)
                if self.picked is not None:
                    on = p.name in self.picked
                    if on:
                        fb.blend(x, y, CELL, CELL, 0xFFFFFF, 70)
                        fb.rrect(x + CELL - 52, y + CELL - 52, 42, 42, 21, 0xFFFFFF)
                        fb.rrect(x + CELL - 49, y + CELL - 49, 36, 36, 18, 0x1E7FE0)
                        self.icon(fb, "tick", x + CELL - 31, y + CELL - 31, 26)
        if not self.shown:
            self._paint_none(fb)
        if self.depth > 4:
            h = H - TOP
            n = max(60, h * h // (h + self.depth))
            at = min(1.0, max(0.0, self.scroll / self.depth))
            fb.rrect(W - 9, TOP + int((h - n) * at), 5, n, 2, 0x8FA3C4)
        # the bar
        fb.rect(0, 0, W, TOP, BG)
        if self.scroll > 0:
            fb.rect(0, TOP - 1, W, 1, LINE)
        if self.picked is not None:
            n = len(self.picked)
            fb.text("%d selected" % n if n else "Select photos", 24, 44, FG, 1, None, "sans_lg")
            fb.text("Done", W - 32 - fb.measure("Done", "sans")[0], 54, ACCENT, 1, None, "sans")
            fb.rect(0, H - BAR_B, W, BAR_B, BG)
            fb.rect(0, H - BAR_B, W, 1, LINE)
            loved = n and all(k in alb.hearts for k in self.picked)
            self.icon(fb, "heart" if loved else "heart_line", W // 4, H - 74, 52, HEART if loved else FG if n else MUTED)
            self.icon(fb, "trash", W * 3 // 4, H - 74, 52, FG if n else MUTED)
            return
        x = fb.text("Photos", 24, 44, FG, 1, None, "sans_lg")
        if self.shown:
            fb.text("%d" % len(self.shown), x + 18, 55, MUTED, 1, None, "sans")
        if self.only or self.album.photos:
            if self.only:
                fb.rrect(W - 108, 38, 84, 60, 30, 0x401824)
            self.icon(fb, "heart" if self.only else "heart_line", W - 66, 69, 44, HEART if self.only else FG)

    def _paint_none(self, fb):
        y = 520
        if self.only:
            self.icon(fb, "heart_line", W // 2, y, 120, MUTED)
            center(fb, "No hearts yet", W // 2, y + 90, FG, "sans_lg")
            center(fb, "Tap the heart below a photo you like", W // 2, y + 156, DIM)
        else:
            center(fb, "No photos yet", W // 2, y, FG, "sans_lg")
            center(fb, "What you take with the camera is shown here", W // 2, y + 66, DIM)
            fb.rrect(W // 2 - 150, y + 150, 300, 80, 40, CARD_HI)
            center(fb, "Open the camera", W // 2, y + 171, FG)

    def paint_toast(self, fb, bottom):
        """What was deleted, and Undo. It ends at `bottom`."""
        if self.toast:
            fb.rrect(60, bottom - 84, W - 120, 84, 42, CARD_HI)
            fb.text(self.toast[0], 100, bottom - 61, FG, 1, None, "sans")
            fb.text("Undo", W - 100 - fb.measure("Undo", "sans")[0], bottom - 61, ACCENT, 1, None, "sans")

    def toast_bottom(self):
        return H - (BAR_B + 16 if self.view and self.view.bars else 60)

    # --- deleting ---------------------------------------------------------------------

    def delete(self, photos):
        n = self.album.delete(photos)
        if n:
            self.toast = ("Photo deleted" if n == 1 else "%d photos deleted" % n,
                          time.ticks_add(time.ticks_ms(), UNDO_MS))
        self.fill()
        return n

    def forget(self):
        """The time for Undo is over."""
        if self.toast:
            self.toast = None
            self.album.purge()
            self.dirty = True

    def undo(self, x, y):
        """A tap on the toast: True if it was one."""
        b = self.toast_bottom()
        if not self.toast or not (60 <= x < W - 60 and b - 100 <= y < b + 16):
            return False
        if x > W // 2:
            self.toast = None
            came = self.album.undo()
            self.fill()
            if self.view and came:
                self.view.jump(came[0])
        return True

    # --- a photo opens and closes --------------------------------------------------------

    def show(self, i, back=None, fly=False):
        at = self.cell(i) if fly else None
        if fly:
            self.grid_under(i)
        self.view = Viewer(self, i, back)
        if at:
            self.view.fly_in(at)
        self.speed = 0.0

    def grid_under(self, hole):
        if self.under is None:
            self.under = fbdev.FB(None, W, H)
        self.paint(self.under, hole)

    def _no_under(self):
        if self.under:
            self.under.close()
            self.under = None

    def find(self, photo):
        for i, p in enumerate(self.shown):
            if p is photo:
                return i
        return None

    def home_of(self, photo):
        """A photo is about to go back to its place in the grid: bring that
        into sight. Returns it, None if it has none."""
        self.fill()
        i = self.find(photo)
        if i is not None:
            _, y = self.cell(i)
            if y < TOP + 4:
                self.scroll = max(0.0, self.scroll - (TOP + HEAD - y))
            elif y + CELL > H - 60:
                self.scroll = min(float(self.depth), self.scroll + y + CELL - H + 60)
        self.grid_under(i)
        return self.cell(i) if i is not None else None

    def view_closed(self):
        self.view.rest()
        self.view = None
        self._no_under()
        self.fill()

    # --- fingers -----------------------------------------------------------------------------

    def on_touch(self, touch):
        if self.view:
            return self.view.on_touch(touch)
        x, y, now = touch.x or 0, touch.y or 0, time.ticks_ms()
        g = self.grab
        if not touch.down:
            self.grab = None
            if g is None:
                return False
            if g[3] == "scroll" and time.ticks_diff(now, g[5]) > 80:
                self.speed = 0.0            # it rested before it left
            self._t = now
            self.dirty = True
            return self.taken
        if g is None:
            self.taken = abs(self.speed) > 80       # a finger that stops the grid opens nothing
            self.speed = 0.0
            self.grab = [x, y, self.scroll, "shell" if y < EDGE or y > H - EDGE else None, y, now, now]
            return self.taken
        dx, dy = x - g[0], y - g[1]
        if g[3] is None and max(abs(dx), abs(dy)) > SLOP:
            if abs(dx) > abs(dy) or not self.depth or (dy > 0 and self.scroll <= 0):
                g[3] = "shell"
            else:
                g[3], g[1], g[2] = "scroll", y, self.scroll
                self.taken = True
                dy = 0
        if g[3] == "scroll":
            dt = time.ticks_diff(now, g[5])
            if dt > 0:
                self.speed = 0.5 * self.speed + 0.5 * (g[4] - y) * 1000 / dt
                g[4], g[5] = y, now
            s = g[2] - dy
            if s < 0:                       # beyond the ends it gives a little
                s /= 3
            elif s > self.depth:
                s = self.depth + (s - self.depth) / 3
            self.scroll = float(s)
            self.dirty = True
        return self.taken

    def holding(self):
        g = self.grab
        return g is not None and g[3] is None and not self.taken and self.view is None

    def _hold(self):
        """A finger rests on a photo: select."""
        i = self.hit(self.grab[0], self.grab[1])
        self.grab[3] = "held"
        if i is None:
            return
        self.taken = True
        if self.picked is None:
            self.forget()
            self.picked = set()
        self._pick(i)
        if haptic:
            try:
                haptic.click()
            except Exception:
                pass

    def _pick(self, i):
        n = self.shown[i].name
        if n in self.picked:
            self.picked.discard(n)
        else:
            self.picked.add(n)
        self.dirty = True

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        if self.view:
            self.view.on_tap(x, y)
            return
        if self.taken or self.undo(x, y):
            return
        self.dirty = True
        if self.picked is not None:
            self._tap_picking(x, y)
        elif y < TOP:
            if x > W - 140:
                self.only = not self.only
                self.scroll = 0.0
                self.fill()
            else:
                self.scroll = 0.0           # to the top
        elif not self.shown:
            if not self.only and 640 < y < 780:
                self.ctx.open("camera")
        else:
            i = self.hit(x, y)
            if i is not None and not self.shown[i].bad:
                self.show(i, fly=True)

    def _tap_picking(self, x, y):
        some = [p for p in self.shown if p.name in self.picked]
        if y < TOP:
            if x > W - 180:
                self.picked = None
        elif y >= H - BAR_B:
            if some and x < W // 2:
                self.album.heart(some, not all(p.name in self.album.hearts for p in some))
                self.picked = None
                self.fill()
            elif some:
                self.picked = None
                self.delete(some)
        else:
            i = self.hit(x, y)
            if i is not None:
                self._pick(i)
        self.scroll = min(self.scroll, float(self.depth))

    # --- frames ----------------------------------------------------------------------------------

    @property
    def moving(self):
        return self.grab is None and bool(self.speed or self.scroll < 0 or self.scroll > self.depth)

    def _coast(self, dt):
        """The grid goes on by itself."""
        s, end = self.scroll + self.speed * dt, float(self.depth)
        self.speed *= math.exp(-2.6 * dt)
        want = 0.0 if s < 0 else end if s > end else None
        if want is not None:                # past an end: back to it
            self.speed *= math.exp(-22 * dt)
            s = want + (s - want) * math.exp(-13 * dt)
            if abs(s - want) < 0.6:
                s, self.speed = want, 0.0
        elif abs(self.speed) < 25:
            self.speed = 0.0
        self.scroll = s
        self.dirty = True

    def tick(self):
        now = time.ticks_ms()
        dt = min(50, time.ticks_diff(now, self._t)) / 1000
        self._t = now
        if self.toast and time.ticks_diff(now, self.toast[1]) >= 0:
            self.forget()
        if self.view:
            if self.dirty:
                self.view.dirty = True
                self.dirty = False
            changed = self.view.tick(now, dt)
            if self.view:
                return changed
        if self.holding() and time.ticks_diff(now, self.grab[6]) >= HOLD_MS:
            self._hold()
        if self.moving:
            self._coast(dt)
        if not self.dirty:
            if self.grab or self.moving:
                return False
            # nothing moves: time for a preview that is missing
            sight = self.in_sight()
            p = self.album.make(sight)
            self.busy_making = p is not None
            self.album.trim(set(q.name for q in sight))
            if p not in sight:
                return False
        self.dirty = False
        self.paint(self.fb)
        self.paint_toast(self.fb, self.toast_bottom())
        self.busy_making = True             # look for missing ones, at the next tick
        return True

    busy_making = True

    def wait_ms(self):
        now = time.ticks_ms()
        if self.view:
            w = self.view.wait_ms(now)
        elif self.moving:
            w = FRAME_MS
        elif self.holding():
            w = 30
        elif self.busy_making and not self.grab:
            w = 1
        else:
            w = None
        if self.toast:
            left = max(1, time.ticks_diff(self.toast[1], now))
            w = left if w is None else min(w, left)
        return w


class Page:
    """A photo decoded, and drawn as it is on the screen at first: whole, on
    black."""

    def __init__(self, photo, fb):
        self.photo, self.fb = photo, fb
        self.pic = None
        self.half = photo.size > 400000     # large ones at half their size: still
        try:                                # more than the screen has
            self.pic = camera.v4l2.Jpeg(photo.path, 2 if self.half else 1)
        except (OSError, AttributeError, MemoryError) as e:
            print("photos: %s: %s" % (photo.name, e))
        fb.rect(0, 0, W, H, 0)
        if self.pic:
            s = min(W / self.pic.width, H / self.pic.height)
            self.w, self.h = self.pic.width * s, self.pic.height * s
            place(fb, self.pic, (W - self.w) / 2, (H - self.h) / 2, self.w, self.h)
        else:
            self.w, self.h = W, W
            center(fb, "This photo cannot be read", W // 2, H // 2 - 18, DIM)

    def close(self):
        if self.pic:
            self.pic.close()
            self.pic = None


class Viewer:
    def __init__(self, main, i, back=None):
        self.main, self.fb = main, main.fb
        self.list, self.i = main.shown, i
        self.back = back            # the app that the arrow leads to
        self.pages = {}             # name -> Page
        self.free = []              # their FBs, for the next ones
        self.smalls = {}            # name -> a small one, where no page was ready in time
        self.full = None            # (name, the picture at its full size), for a zoom
        self.way = 1                # which way it was swiped last: there comes the next
        self.bars = True
        self.info = None            # what the panel says
        self.dx = 0.0               # how far the photo is beside its place
        self.gone = None            # (page, side): a deleted one, still leaving
        self.z, self.ox, self.oy = 1.0, 0.0, 0.0    # the zoom, and the picture's middle from the screen's
        self.box = None             # its rectangle, when it is on its way from or to the grid
        self.shade = 255            # how dark the grid behind it is
        self.anim = None            # (since, ms, step(0..1), then)
        self.fling = None           # [vx, vy] of a zoomed photo let go
        self.mode = None            # what the fingers do: swipe, pull, pan, pinch, wait
        self.from_ = None           # where they began
        self.last = None            # [x, y, when, vx, vy]
        self.eat = False            # this touch's tap is none
        self.tap = None             # (x, y, when): one that may become a double one
        self.dirty = True

    # --- pages ---------------------------------------------------------------------

    @property
    def photo(self):
        return self.list[self.i]

    def page(self, i):
        p = self.list[i]
        g = self.pages.get(p.name)
        if g is None:
            g = self.pages[p.name] = Page(p, self.free.pop() if self.free else fbdev.FB(None, W, H))
        return g

    def _copy(self, i, x):
        """A photo to the screen, x pixels beside its place. If it goes past
        too fast to be decoded, the small one does until it has stopped."""
        p = self.list[i]
        if p.name not in self.pages:
            t = self.smalls.get(p.name) or self.main.album.small(p)
            if t:
                self.smalls[p.name] = t
                self.fb.sblit(t, x, 0, W, H, 0)
                return
        self.fb.blit(self.page(i).fb, x, 0)

    def _near(self):
        """The photos to have ready, the most urgent first."""
        i, w, n = self.i, self.way, len(self.list)
        return [k for k in (i, i + w, i - w, i + 2 * w) if 0 <= k < n]

    def _tidy(self):
        near = [self.list[k].name for k in self._near()]
        for n in list(self.pages):
            if n not in near:
                g = self.pages.pop(n)
                g.close()
                self.free.append(g.fb)

    def _no_smalls(self):
        for fb in self.smalls.values():
            fb.close()
        self.smalls = {}

    def _fine(self):
        """The picture to draw a zoom from."""
        g = self.page(self.i)
        if self.full and self.full[0] == self.photo.name and self.z > 1.3:
            return self.full[1]
        return g.pic

    def _no_full(self):
        if self.full:
            self.full[1].close()
            self.full = None

    def rest(self):
        """Out of sight: everything stands where it was going, and the memory
        is let go."""
        self._end()
        self._still()
        for g in self.pages.values():
            g.close()
            g.fb.close()
        for fb in self.free:
            fb.close()
        self.pages, self.free = {}, []
        self._no_smalls()
        self._no_full()
        self.dirty = True

    def _still(self):
        self.dx, self.z, self.ox, self.oy = 0.0, 1.0, 0.0, 0.0
        self.box, self.shade, self.gone, self.fling = None, 255, None, None
        self.mode = self.from_ = self.last = self.tap = None

    def relist(self, photo=None):
        """The list has changed: go on with the same photo, or this one."""
        photo = photo or self.photo
        self.list = self.main.shown
        self._no_full()
        self.info = None
        if not self.list:
            self._end()
            self.main.view_closed()
            return
        i = self.main.find(photo)
        self.i = min(self.i, len(self.list) - 1) if i is None else i
        self._tidy()
        self.dirty = True

    def jump(self, photo):
        self._end()
        self._still()
        self.relist(photo)

    # --- movements -----------------------------------------------------------------

    def _go(self, ms, step, then=None):
        self.anim = (time.ticks_ms(), ms, step, then)

    def _end(self):
        """Whatever moves has arrived."""
        a, self.anim = self.anim, None
        if a and a[3] != self._closed:
            a[2](1.0)
            if a[3]:
                a[3]()

    def _slide(self, ms=240):
        """The photo at hand goes to its place."""
        d = self.dx

        def step(u):
            self.dx = d * (1.0 - ease(u))

        def then():
            self.dx, self.gone = 0.0, None
        self._go(ms, step, then)

    def _zoom_to(self, z, ox, oy, ms=220):
        z0, x0, y0, s0 = self.z, self.ox, self.oy, self.shade
        ox, oy = self._bound(z, ox, oy)

        def step(u):
            e = ease(u)
            self.z, self.ox, self.oy = z0 + (z - z0) * e, x0 + (ox - x0) * e, y0 + (oy - y0) * e
            self.shade = int(s0 + (255 - s0) * e)
        self._go(ms, step)

    def _bound(self, z, ox, oy):
        g = self.page(self.i)
        mx, my = max(0, (g.w * z - W) / 2), max(0, (g.h * z - H) / 2)
        return min(mx, max(-mx, ox)), min(my, max(-my, oy))

    def rect(self):
        if self.box:
            return self.box
        g = self.page(self.i)
        w, h = g.w * self.z, g.h * self.z
        return ((W - w) / 2 + self.ox, (H - h) / 2 + self.oy, w, h)

    def _fly(self, a, b, s0, s1, ms, then):
        def step(u):
            e = ease(u)
            self.box = tuple(p + (q - p) * e for p, q in zip(a, b))
            self.shade = int(s0 + (s1 - s0) * e)
        step(0.0)
        self._go(ms, step, then)

    def fly_in(self, at):
        """From its place in the grid to the whole screen."""
        def then():
            self.box, self.shade = None, 255
        to = self.rect()                    # (decodes it: the time begins after that)
        self._fly((at[0], at[1], CELL, CELL), to, 0, 255, 230, then)

    def close(self):
        """Back into the grid."""
        self._no_full()
        a, s = self.rect(), self.shade
        self.info = self.gone = None
        self.dx = 0.0
        at = self.main.home_of(self.photo)
        b = (at[0], at[1], CELL, CELL) if at else (W / 2 - 40, H / 2 - 40, 80, 80)
        self._fly(a, b, s, 0, 210, self._closed)

    def _closed(self):
        self.main.view_closed()

    def step(self, way, ms=240):
        """On to the next photo, or the one before, from where it is now."""
        self.i += way
        self.way = way
        self.dx += way * (W + APART)
        self.info = None
        self._no_full()
        self._slide(ms)

    # --- drawing --------------------------------------------------------------------

    def paint(self):
        fb = self.fb
        if self.shade < 255 and self.main.under:
            fb.blit(self.main.under, 0, 0)
            if self.shade > 0:
                fb.blend(0, 0, W, H, 0, self.shade)
            pic = self.page(self.i).pic
            if pic:
                place(fb, pic, *self.rect())
            return
        if self.box or self.z != 1 or self.ox or self.oy:
            fb.rect(0, 0, W, H, 0)
            pic = self._fine()
            if pic:
                place(fb, pic, *self.rect())
        else:
            dx = int(self.dx)
            self._copy(self.i, dx)
            if dx:
                side = -1 if dx > 0 else 1
                x = dx + side * (W + APART)
                fb.rect(dx - APART if dx > 0 else dx + W, 0, APART, H, 0)
                if self.gone and self.gone[1] == side:
                    fb.rect(max(0, x), 0, min(W, x + W) - max(0, x), H, 0)
                    fb.blit(self.gone[0], x, 0)
                elif 0 <= self.i + side < len(self.list):
                    self._copy(self.i + side, x)
                else:
                    fb.rect(max(0, x), 0, min(W, x + W) - max(0, x), H, 0)
        if self.bars:
            self._paint_bars(fb)
        self.main.paint_toast(fb, self.main.toast_bottom())

    def _paint_bars(self, fb):
        p, m = self.photo, self.main
        fb.blend(0, 0, W, BAR_T, 0, 150)
        fb.blend(0, H - BAR_B, W, BAR_B, 0, 150)
        m.icon(fb, "back", 38, 68, 44, ACCENT)
        if self.back:
            title = m.ctx.apps().get(self.back, {}).get("title", "Back")
            fb.text(title, 64, 50, ACCENT, 1, None, "sans")
        t = "%d of %d" % (self.i + 1, len(self.list))
        fb.text(t, W - 28 - fb.measure(t, "sans")[0], 50, DIM, 1, None, "sans")
        center(fb, "%s  %s:%s" % (album.day_name(p.when), p.when[8:10], p.when[10:12]), W // 2, 50, FG)
        y = H - 74
        loved = p.name in m.album.hearts
        m.icon(fb, "heart" if loved else "heart_line", W // 6, y, 56, HEART if loved else FG)
        m.icon(fb, "info", W // 2, y, 52, ACCENT if self.info else FG)
        m.icon(fb, "trash", W * 5 // 6, y, 52)
        if self.info:
            h = 32 + 52 * len(self.info)
            y = H - BAR_B - 16 - h
            fb.rrect(24, y, W - 48, h, 28, CARD)
            for name, text in self.info:
                fb.text(name, 56, y + 24, DIM, 1, None, "sans")
                fb.text(text, W - 56 - fb.measure(text, "sans")[0], y + 24, FG, 1, None, "sans")
                y += 52

    def _tell(self):
        """What there is to say about the photo: [(name, text)]."""
        p, g = self.photo, self.page(self.i)
        e, w = camera.read_exif(p.path), p.when
        out = [("Taken", "%d %s %s, %s:%s:%s" % (int(w[6:8]), album.MONTHS[(int(w[4:6]) or 1) - 1], w[:4],
                                                w[8:10], w[10:12], w[12:14]))]
        k = 2 if g.half else 1
        if g.pic:
            x, y = g.pic.width * k, g.pic.height * k
            out.append(("Size", "%d x %d, %.1f MP, %.1f MB" % (x, y, x * y / 1e6, p.size / 1e6)))
        made = []
        t = e.get("shutter")
        if t:
            made.append("1/%d s" % round(1 / t) if t < 0.3 else "%.1f s" % t)
        if e.get("iso"):
            made.append("ISO %d" % e["iso"])
        if e.get("f"):
            made.append("f/%.1f" % e["f"])
        if e.get("flash", 0) & 1:
            made.append("flash")
        if made:
            out.append(("Exposure", ", ".join(made)))
        if e.get("place"):
            a, o = e["place"]
            out.append(("Place", "%.5f %s, %.5f %s" % (abs(a), "N" if a >= 0 else "S", abs(o), "E" if o >= 0 else "W")))
        return out

    # --- fingers ----------------------------------------------------------------------

    def on_touch(self, touch):
        pts = [touch.points[k] for k in sorted(touch.points)]
        now = time.ticks_ms()
        if self.anim and self.anim[3] == self._closed or self.box and self.mode is None:
            self.eat = True                 # it is flying: nothing to take hold of
            self.from_ = None
            return True
        if not pts:
            mode, self.mode, self.from_ = self.mode, None, None
            if mode:
                self._released(mode, now)
            return True
        x, y = pts[0]
        if len(pts) > 1:
            if self.mode in ("swipe", "pull"):
                return True                 # (what one finger has begun, one finger ends)
            self._pinched(pts)
            return True
        if self.from_ is None or self.mode == "pinch":
            # a finger lands, or stays when another has left
            f = self.fling
            self.eat = self.mode == "pinch" or f is not None and abs(f[0]) + abs(f[1]) > 200
            self.fling = None
            self.from_ = (x, y, self.dx, self.ox, self.oy)
            self.last = [x, y, now, 0.0, 0.0]
            if self.mode == "pinch":
                self.mode = "pan" if self.z > 1 else "wait"
            elif self.anim and self.dx:     # caught on its way past
                self.anim = None
                self.mode, self.eat = "swipe", True
            else:
                self._end()
                self.from_ = (x, y, self.dx, self.ox, self.oy)
                self.mode = "wait"
            return True
        la = self.last
        dt = time.ticks_diff(now, la[2])
        if dt > 0:
            la[3] = 0.4 * la[3] + 0.6 * (x - la[0]) * 1000 / dt
            la[4] = 0.4 * la[4] + 0.6 * (y - la[1]) * 1000 / dt
            la[0], la[1], la[2] = x, y, now
        x0, y0, dx0, ox0, oy0 = self.from_
        dx, dy = x - x0, y - y0
        if self.mode == "wait" and max(abs(dx), abs(dy)) > SLOP:
            self.eat = True
            self.tap = None
            if self.z > 1:
                self.mode = "pan"
            elif abs(dx) > abs(dy):
                self.mode = "swipe"
            elif dy > 0:
                self.mode = "pull"
                self.info = None
                self.main.home_of(self.photo)
            else:
                self.mode = "up"
            # from here on, without a jump
            self.from_ = (x, y, dx0, ox0, oy0)
            dx = dy = 0
        if self.mode == "swipe":
            d = dx0 + dx
            if d > 0 and self.i == 0 or d < 0 and self.i == len(self.list) - 1:
                d /= 3                      # there is no other: it gives a little
            self.dx = d
        elif self.mode == "pan":
            self.ox, self.oy = self._bound(self.z, ox0 + dx, oy0 + dy)
        elif self.mode == "pull":
            g = self.page(self.i)
            k = 1.0 - min(0.5, max(0, dy) / 1800)
            # it shrinks around the finger
            fx, fy = self.from_[0], self.from_[1]
            self.box = (fx + ((W - g.w) / 2 - fx) * k + dx, fy + ((H - g.h) / 2 - fy) * k + dy, g.w * k, g.h * k)
            self.shade = int(255 * (1.0 - min(0.9, max(0, dy) / 700)))
        self.dirty = True
        return True

    def _pinched(self, pts):
        (ax, ay), (bx, by) = pts[0], pts[1]
        d = math.sqrt((ax - bx) ** 2 + (ay - by) ** 2)
        mx, my = (ax + bx) / 2 - W / 2, (ay + by) / 2 - H / 2
        if self.mode != "pinch":
            self._end()
            self.dx, self.fling, self.tap, self.info = 0.0, None, None, None
            self.mode, self.eat = "pinch", True
            self.main.home_of(self.photo)
            self.from_ = (max(40.0, d), mx, my, self.z, self.ox, self.oy)
            return
        d0, mx0, my0, z0, ox0, oy0 = self.from_
        z = min(MAX_ZOOM, max(0.4, z0 * d / d0))
        # what was between the fingers stays there
        self.z, self.ox, self.oy = z, mx - (mx0 - ox0) * z / z0, my - (my0 - oy0) * z / z0
        self.shade = 255 if z >= 1 else int(255 * max(0.1, (z - 0.4) / 0.6))
        self.dirty = True

    def _released(self, mode, now):
        x, y, at, vx, vy = self.last or (0, 0, now, 0.0, 0.0)
        if time.ticks_diff(now, at) > 80:
            vx = vy = 0.0                   # it rested before it left
        self.dirty = True
        if self.z < 1:                      # pinched small
            if self.z < 0.8:
                self.close()
            else:
                self._zoom_to(1.0, 0, 0)
        elif mode == "swipe":
            way = 0
            if self.dx + vx * 0.15 < -W * 0.4 and vx < 200:
                way = 1
            elif self.dx + vx * 0.15 > W * 0.4 and vx > -200:
                way = -1
            if way and 0 <= self.i + way < len(self.list):
                left = W + APART - abs(self.dx)
                # it goes on as fast as the finger was
                self.step(way, int(min(280, max(140, 3000 * left / max(1.0, abs(vx))))))
            else:
                self._slide(200)
        elif mode == "pull":
            if self.box and (self.box[1] + self.box[3] / 2 - H / 2 > 90 or vy > 600) and vy > -300:
                self.close()
            elif self.box:
                def then():
                    self.box, self.shade = None, 255
                g = self.page(self.i)
                self._fly(self.box, ((W - g.w) / 2, (H - g.h) / 2, g.w, g.h), self.shade, 255, 200, then)
        elif mode == "up":
            if self.last and vy <= 0 and not self.info:
                self.bars = True
                self.info = self._tell()
        elif mode == "pan" or mode == "pinch":
            self._zoom_settle(vx, vy)

    def _zoom_settle(self, vx, vy):
        ox, oy = self._bound(self.z, self.ox, self.oy)
        if self.z <= 1.03:
            self._zoom_to(1.0, 0, 0, 120)
        elif abs(ox - self.ox) > 1 or abs(oy - self.oy) > 1:
            self._zoom_to(self.z, ox, oy, 180)
        elif self.mode is None and abs(vx) + abs(vy) > 200:
            self.fling = [vx, vy]

    def on_tap(self, x, y):
        if self.eat or self.box:
            return
        if self.main.undo(x, y):
            return
        if self.bars:
            if y < BAR_T and x < W // 3:
                if self.back:
                    self.main.ctx.open(self.back)
                else:
                    self.close()
                return
            if y >= H - BAR_B:
                self._button(x * 3 // W)
                return
        now = time.ticks_ms()
        if self.tap and abs(x - self.tap[0]) < 90 and abs(y - self.tap[1]) < 90:
            self.tap = None
            if self.z > 1:
                self._zoom_to(1.0, 0, 0)
            elif self.page(self.i).pic:
                z = 3.0
                self._zoom_to(z, -(x - W / 2) * (z - 1), -(y - H / 2) * (z - 1))
        else:
            self.tap = (x, y, now)

    def _button(self, k):
        self.dirty = True
        p, m = self.photo, self.main
        if k == 0:
            m.album.heart([p], p.name not in m.album.hearts)
        elif k == 1:
            self.info = None if self.info else self._tell()
        else:
            self._delete()

    def _delete(self):
        """The photo leaves to the left, the next one follows it."""
        self._end()
        self._still()
        p, old, i = self.photo, self.list, self.i
        page = self.page(i)
        if not self.main.delete([p]):
            return
        # its picture, kept for the time it takes to leave
        del self.pages[p.name]
        page.close()
        self.free.append(page.fb)
        last = i == len(old) - 1
        if len(old) > 1:
            self.relist(old[i - 1] if last else old[i + 1])
        else:
            self.relist()
        if self.list and self.main.view is self:
            self.free.remove(page.fb)       # (not for a new page while it is seen)
            side = 1 if last else -1
            self.gone = (page.fb, side)
            self.way = -side
            self.dx = float(-side * (W + APART))

            def then():
                self.dx, self.gone = 0.0, None
                self.free.append(page.fb)
            d = self.dx
            self._go(230, lambda u: setattr(self, "dx", d * (1.0 - ease(u))), then)

    # --- frames ------------------------------------------------------------------------

    def tick(self, now, dt):
        """Advance and draw; True if the pane changed."""
        a = self.anim
        if a:
            u = min(1.0, (time.ticks_diff(now, a[0]) + 12) / a[1])      # (the first frame moves already)
            if u >= 1.0:
                self.anim = None
                a[2](1.0)
                if a[3]:
                    a[3]()
                if self.main.view is not self:
                    return False
            else:
                a[2](u)
            self.dirty = True
        elif self.fling:
            v = self.fling
            x, y = self.ox + v[0] * dt, self.oy + v[1] * dt
            self.ox, self.oy = self._bound(self.z, x, y)
            k = math.exp(-4.5 * dt)
            v[0], v[1] = v[0] * k if self.ox == x else 0.0, v[1] * k if self.oy == y else 0.0
            if abs(v[0]) + abs(v[1]) < 30:
                self.fling = None
            self.dirty = True
        if self.tap and time.ticks_diff(now, self.tap[2]) >= TWICE_MS:
            self.tap = None
            if self.info:
                self.info = None
            else:
                self.bars = not self.bars
            self.dirty = True
        if self.dirty:
            self.dirty = False
            self.paint()
            return True
        if self._idle():
            self._prepare()
        return False

    def _idle(self):
        return self.anim is None and self.fling is None and self.from_ is None

    def _missing(self):
        """What to have ready before it is wanted: an index, "full" or None."""
        if self.z > 1.5:
            g = self.pages.get(self.photo.name)
            if g and g.half and g.pic and (not self.full or self.full[0] != self.photo.name):
                return "full"
            return None
        for k in self._near():
            if self.list[k].name not in self.pages:
                return k
        return None

    def _prepare(self):
        k = self._missing()
        if k is None:
            return
        if k == "full":
            self._no_full()
            try:
                self.full = (self.photo.name, camera.v4l2.Jpeg(self.photo.path, 1))
                self.dirty = True
            except (OSError, MemoryError) as e:
                print("photos: not at its full size:", e)
                self.page(self.i).half = False      # do not try again
            return
        self._tidy()
        self.page(k)
        if k == self.i:
            self.dirty = True               # until now it was the small one
        self._no_smalls()

    def wait_ms(self, now):
        if self.anim or self.fling:
            return FRAME_MS
        w = max(1, TWICE_MS - time.ticks_diff(now, self.tap[2])) if self.tap else None
        if self.dirty or self._idle() and self._missing() is not None:
            return 1
        return w
