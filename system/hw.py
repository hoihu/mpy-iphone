# The phone's screen, backlight and touchscreen.
import os
import select
import struct
import time

import fbdev


def open_screen(sim=False):
    if sim:
        return fbdev.FB(None, 750, 1334)
    return fbdev.FB("/dev/fb0")


class Backlight:
    """The panel backlight (sysfs). on()/off() keep the chosen level."""

    def __init__(self, level=0.4):
        self.path = None
        self.max = 0
        try:
            names = sorted(os.listdir("/sys/class/backlight"))
        except OSError:
            names = []
        if names:
            self.path = "/sys/class/backlight/" + names[0] + "/"
            try:
                with open(self.path + "max_brightness") as f:
                    self.max = int(f.read())
            except (OSError, ValueError):
                self.path = None
        self.level = level
        self.is_on = True
        if self.path:
            self.on()

    def _write(self, name, value):
        try:
            with open(self.path + name, "w") as f:
                f.write(str(value))
        except OSError:
            pass

    def set_level(self, level):
        self.level = min(1.0, max(0.02, level))
        if self.is_on:
            self.on()

    def on(self):
        self.is_on = True
        if self.path:
            self._write("brightness", max(1, int(self.max * self.level)))

    def dim(self, part):
        """Darker, by that factor, until the next on()."""
        if self.path and self.is_on:
            self._write("brightness", max(1, int(self.max * self.level * part)))

    def off(self):
        self.is_on = False
        if self.path:
            self._write("brightness", 0)

    def toggle(self):
        self.off() if self.is_on else self.on()


# struct input_event on 64-bit Linux: timeval (2 x long), type, code, value.
EVENT = "qqHHi"
EVENT_SIZE = struct.calcsize(EVENT)
EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03
KEY_MUTE = 113
KEY_VOLUMEDOWN = 114
KEY_VOLUMEUP = 115
KEY_POWER = 116
KEY_HOMEPAGE = 172
KEY_NAMES = {
    KEY_MUTE: "mute",
    KEY_VOLUMEDOWN: "vol_down",
    KEY_VOLUMEUP: "vol_up",
    KEY_POWER: "power",
    KEY_HOMEPAGE: "home",
}
BTN_TOUCH = 0x14A
ABS_MT_SLOT = 0x2F
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
ABS_MT_TRACKING_ID = 0x39


class _Events:
    """An evdev device. _next() is the next pending event (type, code,
    value) or None; sim.py replaces it with scripted events."""

    def _open(self, path):
        self.path = path
        self.f = open(path, "rb")
        self.poll = select.poll()
        self.poll.register(self.f, select.POLLIN)

    def _next(self):
        if not self.poll.poll(0):
            return None
        data = self.f.read(EVENT_SIZE)
        if not data or len(data) < EVENT_SIZE:
            return None
        _, _, typ, code, value = struct.unpack_from(EVENT, data, 0)
        return typ, code, value


class Buttons(_Events):
    """Hardware buttons (gpio-keys): tracks press/release events (code, value)."""

    def __init__(self, path):
        if path:
            self._open(path)
        self.pressed = {}  # keycode -> ticks_ms when pressed

    @staticmethod
    def find():
        try:
            names = sorted(os.listdir("/sys/class/input"))
        except OSError:
            return None
        for n in names:
            if not n.startswith("event"):
                continue
            try:
                with open("/sys/class/input/%s/device/name" % n) as f:
                    name = f.read().strip()
            except OSError:
                continue
            if "gpio-keys" in name.lower():
                return Buttons("/dev/input/" + n)
        return None

    def fileno(self):
        return self.f.fileno()

    def read(self, now_ms):
        """Read pending key events without blocking; returns list of (code, value)."""
        events = []
        while True:
            ev = self._next()
            if ev is None:
                break
            typ, code, value = ev
            if typ == EV_KEY:
                if value == 1:
                    self.pressed[code] = now_ms
                elif value == 0:
                    self.pressed.pop(code, None)
                events.append((code, value))
        return events

    def held_ms(self, code, now_ms):
        t0 = self.pressed.get(code)
        return None if t0 is None else (now_ms - t0)


class Touch(_Events):
    """The touchscreen's evdev device. read() returns the gestures of one
    finger:
    ('drag', dx) / ('drag_end', dx, dy) for horizontal drags,
    ('vdrag', dy, sy) / ('vdrag_end', dy, sy) for vertical drags,
    or ('tap', x, y) on a quick tap.
    That finger is the first on the glass, with two exceptions, for the thumb
    that rests on the edge while another finger does the work: a later
    finger that moves while the first has not takes the gesture over, and a
    later finger's quick tap is a tap. down, x and y are that finger's too.
    points holds every finger now on the glass, {slot: [x, y]}, for pages
    that follow the fingers themselves."""

    def __init__(self, path):
        if path:
            self._open(path)
        self.x = self.y = None
        self.sx = self.sy = None
        self.down = False
        self.axis = None  # None, "h", or "v"
        self.points = {}
        self._pos = {}    # each slot's last position: only changes are reported
        self._slot = 0    # the slot the events are about
        self._first = 0   # the slot of the finger whose gesture it is
        self._land = {}   # each finger's [x, y, ticks_ms] of landing; None in the frame it lands

    @staticmethod
    def find():
        try:
            names = sorted(os.listdir("/sys/class/input"))
        except OSError:
            return None
        for n in names:
            if not n.startswith("event"):
                continue
            try:
                with open("/sys/class/input/%s/device/name" % n) as f:
                    name = f.read().strip()
            except OSError:
                continue
            if "touch" in name.lower():
                return Touch("/dev/input/" + n)
        return None

    def fileno(self):
        return self.f.fileno()

    def _end(self, gestures):
        """The gesture's finger lifted: say what it did."""
        dx = (self.x - self.sx) if (self.sx is not None and self.x is not None) else 0
        dy = (self.y - self.sy) if (self.sy is not None and self.y is not None) else 0
        if self.axis == "h" or (self.axis is None and abs(dx) >= 24 and abs(dx) >= abs(dy)):
            gestures.append(("drag_end", dx, dy))
        elif self.axis == "v" or (self.axis is None and abs(dy) >= 24 and abs(dy) > abs(dx)):
            gestures.append(("vdrag_end", dy, self.sy or 0))
        elif self.axis is None:
            gestures.append(("tap", self.x, self.y))
        self.axis = None

    def read(self):
        """Read what is pending without blocking; list of gestures."""
        gestures = []
        moved = False
        while True:
            ev = self._next()
            if ev is None:
                break
            typ, code, value = ev
            if typ == EV_ABS:
                if code == ABS_MT_SLOT:
                    self._slot = value
                elif code == ABS_MT_TRACKING_ID:
                    slot = self._slot
                    if value < 0:
                        self.points.pop(slot, None)
                        land = self._land.pop(slot, None)
                        if slot == self._first:
                            self._first = None
                            if self.points and self.down:
                                # others stay on: its gesture ends here, and the
                                # last of them to land carries on without one
                                self._end(gestures)
                                moved = False
                                at = None
                                for s2 in self.points:
                                    l2 = self._land.get(s2)
                                    if l2 is None:        # it lands this very frame
                                        self._first = s2
                                        break
                                    if at is None or time.ticks_diff(l2[2], at) > 0:
                                        self._first = s2
                                        at = l2[2]
                                self.x, self.y = self._pos[self._first]
                                self.sx, self.sy = self.x, self.y
                                self.axis = "-"
                        elif land and self.axis in (None, "-"):
                            # a later finger, down and up again while the first rests: a tap
                            p = self._pos.get(slot)
                            if (p and abs(p[0] - land[0]) < 24 and abs(p[1] - land[1]) < 24
                                    and time.ticks_diff(time.ticks_ms(), land[2]) < 500):
                                gestures.append(("tap", p[0], p[1]))
                                self.axis = "-"       # and the first is no tap itself when it goes
                    else:
                        if not self.points:
                            self._first = slot
                        self.points[slot] = self._pos.setdefault(slot, [self.x or 0, self.y or 0])
                        self._land[slot] = None
                elif code == ABS_MT_POSITION_X or code == ABS_MT_POSITION_Y:
                    self._pos.setdefault(self._slot, [self.x or 0, self.y or 0])[code - ABS_MT_POSITION_X] = value
                    if self._slot != self._first:
                        continue
                    if code == ABS_MT_POSITION_X:
                        self.x = value
                    else:
                        self.y = value
                    if self.down and self.sx is not None:
                        moved = True
            elif typ == EV_SYN:
                now = time.ticks_ms()
                for s2, p in self.points.items():
                    land = self._land.get(s2)
                    if land is None:
                        self._land[s2] = [p[0], p[1], now]
                    elif (s2 != self._first and self.down and self.axis in (None, "-")
                          and (abs(p[0] - land[0]) >= 16 or abs(p[1] - land[1]) >= 16)):
                        # it moves and the first has not: the gesture is its own
                        self._first = s2
                        self.x, self.y = p
                        self.sx, self.sy = land[0], land[1]
                        self.axis = None
                        moved = True
                if self.down and self.sx is None:
                    # the frame a touch began in: this is where
                    self.sx, self.sy = self.x, self.y
            elif typ == EV_KEY and code == BTN_TOUCH:
                if value:
                    self.down = True
                    self.axis = None
                    self.sx = self.sy = None
                    p = self._pos.get(self._first)
                    if p:
                        self.x, self.y = p
                elif self.down:
                    self.down = False
                    self.points.clear()
                    self._land.clear()
                    self._first = 0
                    self._end(gestures)
                    moved = False
        if moved and self.down and self.sx is not None and self.x is not None:
            dx = self.x - self.sx
            dy = (self.y - self.sy) if (self.sy is not None and self.y is not None) else 0
            if self.axis is None:
                if abs(dx) >= 16 and abs(dx) >= abs(dy):
                    self.axis = "h"
                elif abs(dy) >= 16 and abs(dy) > abs(dx):
                    self.axis = "v"
            if self.axis == "h":
                gestures.append(("drag", dx))
            elif self.axis == "v":
                gestures.append(("vdrag", dy, self.sy or 0))
        return gestures
