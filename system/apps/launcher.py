# The launcher, pulled up from the bottom edge: every installed app, the strip
# (the panes swiped through sideways) and the home pane's dock to arrange.
#
#   Tap an app             opens it; one that is not on the strip shows in
#                          front of it until it is left (a swipe, Home)
#   Hold an app, drag it   onto the strip: it becomes a pane there, at the
#                          place it is dropped
#                          onto the dock: it takes that slot; one that is in
#                          the dock already changes places with what is there
#                          anywhere else: it leaves the strip or the dock, if
#                          that is where it was picked up
#
# A change goes to the shell (ctx.set_layout), which applies it at once and
# saves it; the launcher redraws when the "layout" topic says so.
APP = {"title": "Apps", "color": 0x4FB3FF, "system": True}

import time

import appkit
import icons
import ui
from ui import W, H, MARGIN, BG_TOP, CARD_HI, FG, DIM, MUTED, ACCENT

try:
    import haptic
except ImportError:
    haptic = None

HOLD_MS = 450         # a finger held still this long picks the app up
SLOP = 14             # ... within this many pixels

# The strip: a row of small tiles, smaller still when there are many.
SS, SPITCH = icons.SMALL, 84
SY = 150
ZONE = (100, 250)     # a drop between these heights is a drop on the strip
# All apps: a grid.
GY, GLABEL = 300, 254


def strip_slots(n):
    """Where n tiles of the strip are, [(x, y)], and their size."""
    pitch = min(SPITCH, (W - 2 * MARGIN + 8) // max(n, 1))
    s = pitch - (SPITCH - SS)
    x0 = (W - n * pitch + SPITCH - SS) // 2
    return [(x0 + i * pitch, SY + (SS - s) // 2) for i in range(n)], s


def grid_slots(n):
    """The same for the grid of n apps: 16 large ones fit, 25 smaller ones."""
    cols, s, row = (4, icons.LARGE, 184) if n <= 16 else (5, icons.MID, 148)
    pitch = (W - 2 * MARGIN - s) // (cols - 1)
    return [(MARGIN + i % cols * pitch, GY + i // cols * row) for i in range(n)], s


class _Apps:
    """The installed apps, and a stand-in for one that has just gone."""

    def __init__(self, apps):
        self.apps = apps

    def __getitem__(self, name):
        return self.apps.get(name) or {"title": name, "color": ui.BAD}


class Main(appkit.App):
    def open(self):
        self.strip = []
        self.dock = [None] * 4
        self.edges = ()
        self.start = None
        self.names = []         # the grid's apps, in order
        self.tiles = []         # (name, x, y, size, place): what can be touched
        self.down = False
        self.t0 = 0
        self.at = (0, 0)        # where the finger came down
        self.cand = None        # the app under it, and its place
        self.moved = False
        self.drag = None        # the app picked up
        self.origin = None      # ... from "strip", "grid" or a slot of the dock, 0 to 3
        self.pos = (0, 0)       # where the finger has it
        self.dropped = False    # this touch ended a drag: its tap is no tap
        self.subscribe("layout", self.on_layout)

    def on_layout(self, layout):
        self.strip = list(layout["strip"])
        self.dock = list(layout["dock"])
        self.start = layout["start"]
        self.edges = (layout["top"], layout["bottom"])
        apps = self.ctx.apps()
        # The status shade is here too: for the dock.
        self.names = [n for n in sorted(apps, key=lambda n: apps[n]["title"].lower())
                      if n != layout["bottom"] and (n == layout["top"] or not apps[n].get("system"))]
        self.draw()

    def enter(self):
        self.drag = self.origin = None
        self.down = False
        self.draw()

    # --- drawing ---------------------------------------------------------------
    def insert_at(self):
        """While an app is dragged over the strip: the place it would take."""
        if self.drag is None or self.drag in self.edges or not (ZONE[0] <= self.pos[1] < ZONE[1]):
            return None
        rest = [n for n in self.strip if n != self.drag]
        slots, s = strip_slots(len(rest) + 1)
        return min(range(len(slots)), key=lambda i: abs(slots[i][0] + s // 2 - self.pos[0]))

    def slot_at(self):
        """While an app is dragged over the dock: the slot it would take."""
        if self.drag is None or self.pos[1] < ui.DOCK_Y - 30:
            return None
        return min(3, max(0, (self.pos[0] - MARGIN) * 4 // (W - 2 * MARGIN)))

    def docked(self, slot):
        """The dock with the dragged app in this slot."""
        dock = list(self.dock)
        if self.drag in dock:
            dock[dock.index(self.drag)] = dock[slot]
        dock[slot] = self.drag
        return dock

    def draw(self):
        fb = self.fb
        apps = _Apps(self.ctx.apps())
        fb.gradient(0, 0, W, H, 0x070D1C, 0x0E1B33)
        fb.rect(0, 0, W, 3, ACCENT)
        fb.rrect((W - 104) // 2, 14, 104, 8, 4, 0x3A5078)
        fb.text("Apps", MARGIN, 34, FG, 1, None, "sans_lg")
        self.tiles = []
        at, slot = self.insert_at(), self.slot_at()

        # the strip
        fb.text("STRIP", MARGIN + 6, 104, ACCENT if at is not None else DIM, 1, None, "sans")
        hint = "swipe sideways through these"
        tw, _ = fb.measure(hint, "mono")
        fb.text(hint, W - MARGIN - tw, 108, MUTED, 1, None, "mono")
        shown = [n for n in self.strip if n != self.drag] if at is not None else list(self.strip)
        if at is not None:
            shown.insert(at, None)      # the gap the dragged app would fill
        slots, s = strip_slots(len(shown))
        for name, (x, y) in zip(shown, slots):
            if name is None:
                fb.rrect(x - 4, y - 4, s + 8, s + 8, 20, ACCENT)
                fb.rrect(x - 1, y - 1, s + 2, s + 2, 17, 0x0B1428)
                continue
            icons.draw(fb, x, y, s, apps[name], dim=name == self.drag)
            if name == self.start:
                fb.rrect(x + s // 2 - 9, SY + SS + 8, 18, 5, 2, ACCENT)     # the home pane
            self.tiles.append((name, x, y, s, "strip"))

        # every app
        fb.text("ALL APPS", MARGIN + 6, GLABEL, DIM, 1, None, "sans")
        slots, s = grid_slots(len(self.names))
        for name, (x, y) in zip(self.names, slots):
            info = apps[name]
            icons.draw(fb, x, y, s, info, dim=name == self.drag)
            ui.text_center(fb, info["title"], y + s + 8, FG if name != self.drag else MUTED, "sans", x + s // 2)
            if name in self.strip:
                fb.rrect(x + s - 30, y - 8, 38, 38, 19, 0x0B1428)
                fb.rrect(x + s - 27, y - 5, 32, 32, 16, ACCENT)
                num = "%d" % (self.strip.index(name) + 1)
                tw, th = fb.measure(num, "mono")
                fb.text(num, x + s - 11 - tw // 2, y + 11 - th // 2, BG_TOP, 1, None, "mono")
            self.tiles.append((name, x, y, s, "grid"))

        # the dock, as it would be
        fb.text("HOME", MARGIN + 6, 1040, ACCENT if slot is not None else DIM, 1, None, "sans")
        hint = "the four at the bottom of it"
        tw, _ = fb.measure(hint, "mono")
        fb.text(hint, W - MARGIN - tw, 1044, MUTED, 1, None, "mono")
        ui.dock_ground(fb, ACCENT if slot is not None else CARD_HI)
        dock = self.docked(slot) if slot is not None else self.dock
        s = ui.DOCK_ICON
        for i, (x, y) in enumerate(ui.dock_slots()):
            if i == slot:
                ui.dock_empty(fb, x, y, ACCENT, 0x0B1428, plus=False)
            elif dock[i]:
                icons.draw(fb, x, y, s, apps[dock[i]], dim=slot is None and i == self.origin)
                self.tiles.append((dock[i], x, y, s, i))
            else:
                ui.dock_empty(fb, x, y)

        if self.drag is None:
            foot = "Tap opens  -  hold and drag to the strip or home"
        elif slot is not None:
            out = self.dock[slot]
            if out is None or out == self.drag:
                foot = "Drop it: on the home pane, here"
            else:
                foot = "Drop it: %s %s" % ("changes places with" if self.drag in self.dock else "in place of", apps[out]["title"])
        elif at is not None:
            foot = "Drop it: a pane of the strip, here"
        elif self.origin == "strip" and len(self.strip) > 1:
            foot = "Drop it: off the strip"
        elif self.origin in range(4):
            foot = "Drop it: off the home pane"
        elif self.drag in self.edges:
            foot = "Drag it onto the home slots"
        else:
            foot = "Drag it onto the strip or the home slots"
        ui.text_center(fb, foot, 1254, DIM if self.drag is None else ACCENT, "sans")

        if self.drag is not None:
            s = icons.LARGE
            x = min(W - s, max(0, self.pos[0] - s // 2))
            y = min(H - s, max(0, self.pos[1] - s - 24))    # above the finger, in sight
            fb.rrect(x - 5, y - 5, s + 10, s + 10, 34, 0x0B1428)
            icons.draw(fb, x, y, s, apps[self.drag])
        self.dirty = True

    # --- input -----------------------------------------------------------------
    def hit(self, x, y):
        """The app at this place, and where it stands: (name, place) or None."""
        for name, tx, ty, size, place in self.tiles:
            if tx - 8 <= x <= tx + size + 8 and ty - 8 <= y <= ty + size + (40 if place == "grid" else 8):
                return name, place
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
        name, at, slot = self.drag, self.insert_at(), self.slot_at()
        strip, dock = list(self.strip), list(self.dock)
        if slot is not None:
            dock = self.docked(slot)
        elif at is not None:
            strip = [n for n in strip if n != name]
            strip.insert(at, name)
        elif self.origin == "strip" and len(strip) > 1:     # its last pane stays
            strip.remove(name)
        elif self.origin in range(4):
            dock[self.origin] = None
        self.drag = self.origin = None
        if strip != self.strip or dock != self.dock:
            self.ctx.set_layout(strip=strip, dock=dock)     # the "layout" message redraws
        self.draw()

    def on_tap(self, x, y):
        if self.dropped or x is None or y is None:
            return
        hit = self.hit(x, y)
        if hit:
            self.ctx.open(hit[0])

    # --- frames ----------------------------------------------------------------
    def waiting(self):
        """A finger rests on an app and may yet pick it up."""
        return self.down and self.cand is not None and not self.moved and self.drag is None

    def tick(self):
        if self.waiting() and time.ticks_diff(time.ticks_ms(), self.t0) >= HOLD_MS:
            self.drag, self.origin = self.cand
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
