# All apps, from A to Z, games among them: pulled up from the bottom of the
# home screen.
#
#   tap    open it
#   hold   pick it up: the list goes away, and it can be put at the bottom of
#          the home screen
#   the letters at the right edge   go there (when the list is long)
#   down, from the top of the list  the home screen again
APP = {"title": "All apps", "color": 0x4FB3FF, "system": True}
import math
import time

import appkit
import fbdev
import haptic
import icons
import letters
import look
from ui import W, H

TOP = 140               # where the list begins
ROW = 108
ICON_X, TEXT_X = 76, 178
FOOT = 48
RAIL = 13               # with more apps than that there are letters at the right edge
HOLD_MS = 430
SLOP = 14
GOOD = 0x2FC46E


class Main(appkit.App):
    def open(self):
        self.tall = None        # the whole list, drawn once
        self.key = None         # ... and what it shows
        self.rows = []          # (name, title)
        self.scroll = 0.0
        self.speed = 0.0
        self.grab = None        # [y, the scroll then, what it does, last y, when, x]
        self.eat = False
        self.hold_at = None
        self.t = time.ticks_ms()
        self.subscribe("packages", self.on_change)
        self.subscribe("open", self.on_change)

    def on_change(self, _):
        self.dirty = True

    def enter(self):
        if not self.ctx.layout()["seen"]:
            self.ctx.set_layout(seen=True)
        self.dirty = True

    def leave(self):
        self.grab = self.hold_at = None
        self.speed = self.scroll = 0.0

    def close(self):
        if self.tall:
            self.tall.close()

    def spare(self):
        if self.tall and self.ctx.shell.active != self.ctx.name:
            self.tall.close()
            self.tall = self.key = None

    def preview(self):
        self.dirty = True
        self.tick()

    # --- drawing ---------------------------------------------------------------
    @property
    def depth(self):
        return max(0, TOP + len(self.rows) * ROW + FOOT - H)

    def letters_there(self):
        """[(letter, its first row)]."""
        out = []
        for i, (_, title) in enumerate(self.rows):
            if not out or out[-1][0] != title[0].upper():
                out.append((title[0].upper(), i))
        return out

    def make(self):
        """The list as one long picture, if what it shows has changed."""
        apps, shell = self.ctx.apps(), self.ctx.shell
        p = look.picture()
        tint = look.tint()
        rows = [(i["title"].lower(), n, i["title"]) for n, i in apps.items() if n != "home" and not i.get("system")]
        rows.sort()
        rows = [r[1:] for r in rows]
        key = rows, p.sheet, tint, tuple(shell.running), time.localtime()[:3]
        if key == self.key:
            return
        self.key, self.rows = key, rows
        if self.tall:
            self.tall.close()
        fb = self.tall = fbdev.FB(None, W, TOP + len(rows) * ROW + FOOT)
        fb.fill(p.sheet)
        letters.draw(fb, "title", "All apps", ICON_X, 96, p.ink)
        first = {i: c for c, i in self.letters_there()}
        for i, (name, title) in enumerate(rows):
            y = TOP + i * ROW
            if i in first:
                letters.draw(fb, "label", first[i], 38, y + ROW // 2 + 11, p.soft, "center")
            icons.draw(fb, ICON_X, y + (ROW - icons.SMALL) // 2, icons.SMALL, apps[name], False, tint)
            letters.draw(fb, "list", title, TEXT_X, y + ROW // 2 + 14, p.ink)
            if name in shell.running:
                fb.disc(TEXT_X + letters.width("list", title) + 24, y + ROW // 2 + 2, 6, GOOD)
        self.ink, self.sheet, self.soft = p.ink, p.sheet, p.soft

    @property
    def rail(self):
        """The letters at the right edge: [(letter, row, y)]."""
        if len(self.rows) <= RAIL:
            return []
        there = self.letters_there()
        step = min(52, (H - 260) // len(there))
        y = (H - step * len(there)) // 2 + step // 2
        return [(c, i, y + k * step) for k, (c, i) in enumerate(there)]

    def tick(self):
        now = time.ticks_ms()
        dt = min(0.05, max(0.001, time.ticks_diff(now, self.t) / 1000))
        self.t = now
        if self.hold_at is not None and time.ticks_diff(now, self.hold_at) >= 0:
            self.hold_at = None
            self.held()
        if self.speed and not self.grab:
            self.scroll = min(self.depth, max(0.0, self.scroll + self.speed * dt))
            self.speed *= math.exp(-3.2 * dt)
            if abs(self.speed) < 20 or self.scroll in (0, self.depth):
                self.speed = 0.0
            self.dirty = True
        if not self.dirty:
            return False
        self.dirty = False
        self.make()
        top = int(min(self.scroll, self.depth))
        fb = self.fb
        if self.tall.height - top < H:
            fb.fill(self.sheet)
        fb.blit(self.tall, 0, 0, 0, 0, top, W, min(H, self.tall.height - top))
        for c, _, y in self.rail:
            letters.draw(fb, "small", c, W - 34, y + 9, self.soft, "center")
        return True

    def wait_ms(self):
        if self.speed and not self.grab:
            return 16
        if self.hold_at is not None:
            return max(1, time.ticks_diff(self.hold_at, time.ticks_ms()))
        return None

    # --- fingers ---------------------------------------------------------------
    def row_at(self, y):
        i = int(y + self.scroll - TOP) // ROW
        return i if y + self.scroll >= TOP and i < len(self.rows) else None

    def to_letter(self, y):
        near = min(self.rail, key=lambda r: abs(r[2] - y))
        to = min(self.depth, max(0, near[1] * ROW - (H - TOP) // 3))
        if to != self.scroll:
            self.scroll = float(to)
            self.dirty = True

    def on_touch(self, touch):
        x, y, now = touch.x, touch.y, time.ticks_ms()
        g = self.grab
        if not touch.down or x is None or y is None:
            self.grab = self.hold_at = None
            if g is None or g[2] is None:
                return False
            if g[2] == "scroll" and time.ticks_diff(now, g[4]) > 80:
                self.speed = 0.0        # it rested before it left
            self.t = now
            return g[2] != "shell"
        if g is None:
            self.eat = self.speed != 0  # a touch that stops the list is no tap
            self.speed = 0.0
            self.grab = [y, self.scroll, None, y, now, x]
            if x > W - 64 and self.rail and y > TOP:
                self.grab[2] = "rail"
                self.eat = True
                self.to_letter(y)
                return True
            self.hold_at = time.ticks_add(now, HOLD_MS)
            return False
        if g[2] == "rail":
            self.to_letter(y)
            return True
        dy = y - g[0]
        if g[2] is None:
            if abs(dy) < SLOP and abs(x - g[5]) < SLOP:
                return False
            self.hold_at = None
            g[2] = "shell" if abs(dy) > abs(x - g[5]) and dy > 0 and g[1] <= 0 else "scroll"
            self.eat = g[2] != "shell"
        if g[2] != "scroll":
            return False
        dt = time.ticks_diff(now, g[4])
        if dt > 0 and y != g[3]:
            self.speed = 0.6 * self.speed + 0.4 * (g[3] - y) * 1000 / dt
            g[3], g[4] = y, now
        self.scroll = min(self.depth, max(0.0, g[1] - dy))
        self.dirty = True
        return True

    def held(self):
        g = self.grab
        i = self.row_at(g[0]) if g and g[2] is None else None
        if i is None:
            return
        self.eat = True
        g[2] = "carry"
        haptic.click()
        shell = self.ctx.shell
        shell.later(shell.carry, self.rows[i][0], g[5], g[0])

    def on_tap(self, x, y):
        if self.eat:
            self.eat = False
            return
        i = self.row_at(y)
        if i is not None:
            shell = self.ctx.shell
            s = icons.SMALL
            place = ICON_X, int(TOP + i * ROW - self.scroll) + (ROW - s) // 2, s, s, icons.radius(s)
            shell.later(shell.open, self.rows[i][0], {}, place)
