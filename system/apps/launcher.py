# The launcher, pulled up from the bottom edge: every installed app, and the
# strip (the panes swiped through sideways) to arrange.
#
#   Tap an app             opens it; one that is not on the strip shows in
#                          front of it until it is left (a swipe, Home)
#   Hold an app, drag it   onto the strip: it becomes a pane there, at the
#                          place it is dropped; a strip app dropped elsewhere
#                          on the strip moves, dropped below it leaves
#
# A change goes to the shell (ctx.set_layout), which applies it at once and
# saves it; the launcher redraws when the "layout" topic says so.
APP = {"title": "Apps", "color": 0x4FB3FF, "system": True}

import time

import appkit
import ui
from ui import W, H, MARGIN, BG_TOP, BG_BOT, CARD, CARD_HI, LINE, FG, DIM, MUTED, ACCENT

try:
    import haptic
except ImportError:
    haptic = None

HOLD_MS = 450         # a finger held still this long picks the app up
SLOP = 14             # ... within this many pixels

# The strip: small tiles in rows.
SS, SPITCH, SROW = 76, 84, 8
SY = 166
ZONE = (124, 372)     # a drop between these heights is a drop on the strip
# All apps: a grid.
GS, GCOLS, GY, GROW = 132, 4, 452, 204
GPITCH = (W - 2 * MARGIN - GS) // (GCOLS - 1)


def strip_slots(n):
    """Where n tiles of the strip are: [(x, y)], rows centred."""
    out = []
    for i in range(n):
        row, col = divmod(i, SROW)
        in_row = min(SROW, n - row * SROW)
        x0 = (W - (in_row * SPITCH - (SPITCH - SS))) // 2
        out.append((x0 + col * SPITCH, SY + row * (SPITCH + 14)))
    return out


class Main(appkit.App):
    def open(self):
        self.strip = []
        self.start = None
        self.names = []         # the grid's apps, in order
        self.tiles = []         # (name, x, y, size, on_strip): what can be touched
        self.down = False
        self.t0 = 0
        self.at = (0, 0)        # where the finger came down
        self.cand = None        # the app under it
        self.moved = False
        self.drag = None        # the app picked up
        self.pos = (0, 0)       # where the finger has it
        self.dropped = False    # this touch ended a drag: its tap is no tap
        self.subscribe("layout", self.on_layout)

    def on_layout(self, layout):
        self.strip = list(layout["strip"])
        self.start = layout["start"]
        edges = (layout["top"], layout["bottom"])
        apps = self.ctx.apps()
        self.names = [n for n in sorted(apps, key=lambda n: apps[n]["title"].lower())
                      if not apps[n].get("system") and n not in edges]
        self.draw()

    def enter(self):
        self.drag = None
        self.down = False
        self.draw()

    # --- drawing ---------------------------------------------------------------
    def insert_at(self):
        """While an app is dragged over the strip: the place it would take."""
        if self.drag is None or not (ZONE[0] <= self.pos[1] < ZONE[1]):
            return None
        rest = [n for n in self.strip if n != self.drag]
        best, best_d = 0, None
        for i, (x, y) in enumerate(strip_slots(len(rest) + 1)):
            d = (x + SS // 2 - self.pos[0]) ** 2 + (y + SS // 2 - self.pos[1]) ** 2
            if best_d is None or d < best_d:
                best, best_d = i, d
        return best

    def draw(self):
        fb = self.fb
        apps = self.ctx.apps()
        fb.gradient(0, 0, W, H, 0x070D1C, 0x0E1B33)
        fb.rect(0, 0, W, 3, ACCENT)
        fb.rrect((W - 104) // 2, 14, 104, 8, 4, 0x3A5078)
        fb.text("Apps", MARGIN, 40, FG, 1, None, "sans_lg")
        self.tiles = []

        # the strip
        fb.text("STRIP", MARGIN + 6, 118, DIM, 1, None, "sans")
        hint = "swipe sideways through these"
        tw, _ = fb.measure(hint, "mono")
        fb.text(hint, W - MARGIN - tw, 122, MUTED, 1, None, "mono")
        at = self.insert_at()
        shown = [n for n in self.strip if n != self.drag] if at is not None else list(self.strip)
        if at is not None:
            shown.insert(at, None)      # the gap the dragged app would fill
        for name, (x, y) in zip(shown, strip_slots(len(shown))):
            if name is None:
                fb.rrect(x - 4, y - 4, SS + 8, SS + 8, 20, ACCENT)
                fb.rrect(x - 1, y - 1, SS + 2, SS + 2, 17, 0x0B1428)
                continue
            info = apps.get(name) or {"title": name, "color": ui.BAD}
            ui.icon(fb, x, y, SS, info["color"], info["title"], dim=name == self.drag)
            if name == self.start:
                fb.rrect(x + SS // 2 - 9, y + SS + 8, 18, 5, 2, ACCENT)     # the home pane
            self.tiles.append((name, x, y, SS, True))

        # every app
        fb.text("ALL APPS", MARGIN + 6, 400, DIM, 1, None, "sans")
        for i, name in enumerate(self.names):
            row, col = divmod(i, GCOLS)
            x, y = MARGIN + col * GPITCH, GY + row * GROW
            info = apps[name]
            ui.icon(fb, x, y, GS, info["color"], info["title"], dim=name == self.drag)
            ui.text_center(fb, info["title"], y + GS + 10, FG if name != self.drag else MUTED, "sans", x + GS // 2)
            if name in self.strip:
                fb.rrect(x + GS - 30, y - 8, 38, 38, 19, 0x0B1428)
                fb.rrect(x + GS - 27, y - 5, 32, 32, 16, ACCENT)
                num = "%d" % (self.strip.index(name) + 1)
                tw, th = fb.measure(num, "mono")
                fb.text(num, x + GS - 11 - tw // 2, y + 11 - th // 2, BG_TOP, 1, None, "mono")
            self.tiles.append((name, x, y, GS, False))

        if self.drag is None:
            foot = "Tap opens  -  hold and drag arranges the strip"
        elif at is not None:
            foot = "Drop it: a pane of the strip, here"
        elif self.drag in self.strip and len(self.strip) > 1:
            foot = "Drop it: off the strip"
        else:
            foot = "Drag it onto the strip"
        ui.text_center(fb, foot, H - 92, DIM if self.drag is None else ACCENT, "sans")

        if self.drag is not None:
            info = apps.get(self.drag) or {"title": self.drag, "color": ui.BAD}
            s = 120
            x = min(W - s, max(0, self.pos[0] - s // 2))
            y = min(H - s, max(0, self.pos[1] - s - 24))    # above the finger, in sight
            fb.rrect(x - 5, y - 5, s + 10, s + 10, 30, 0x0B1428)
            ui.icon(fb, x, y, s, info["color"], info["title"])
        self.dirty = True

    # --- input -----------------------------------------------------------------
    def hit(self, x, y):
        for name, tx, ty, size, _ in self.tiles:
            if tx - 8 <= x <= tx + size + 8 and ty - 8 <= y <= ty + size + (8 if size == SS else 44):
                return name
        return None

    def on_touch(self, touch):
        x, y = touch.x or 0, touch.y or 0
        if touch.down and not self.down:
            self.down = True
            self.t0 = time.ticks_ms()
            self.at = (x, y)
            self.cand = self.hit(x, y)
            self.moved = False
            self.dropped = False
        elif touch.down:
            if self.drag is not None:
                if (x, y) != self.pos:
                    self.pos = (x, y)
                    self.draw()
            elif (x - self.at[0]) ** 2 + (y - self.at[1]) ** 2 > SLOP * SLOP:
                self.moved = True       # a swipe: the shell's
        elif self.down:
            self.down = False
            if self.drag is not None:
                self.drop()
                self.dropped = True
        return self.drag is not None or self.dropped

    def drop(self):
        name, at = self.drag, self.insert_at()
        self.drag = None
        rest = [n for n in self.strip if n != name]
        if at is not None:
            rest.insert(at, name)
        elif name not in self.strip or not rest:
            rest = self.strip           # not on the strip, or its last pane
        if rest != self.strip:
            self.ctx.set_layout(strip=rest)     # the "layout" message redraws
        self.draw()

    def on_tap(self, x, y):
        if self.dropped or x is None or y is None:
            return
        name = self.hit(x, y)
        if name:
            self.ctx.open(name)

    # --- frames ----------------------------------------------------------------
    def waiting(self):
        """A finger rests on an app and may yet pick it up."""
        return self.down and self.cand is not None and not self.moved and self.drag is None

    def tick(self):
        if self.waiting() and time.ticks_diff(time.ticks_ms(), self.t0) >= HOLD_MS:
            self.drag = self.cand
            self.pos = self.at
            if haptic:
                try:
                    haptic.click()
                except Exception:
                    pass
            self.draw()
        return super().tick()

    def wait_ms(self):
        return 30 if self.waiting() else None
