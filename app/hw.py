# The phone's screen, backlight and touchscreen.
import os
import select
import struct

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
    """The touchscreen's evdev device. read() returns the gestures of the
    first finger of a touch:
    ('drag', dx) / ('drag_end', dx, dy) for horizontal drags,
    ('vdrag', dy, sy) / ('vdrag_end', dy, sy) for vertical drags,
    or ('tap', x, y) on a quick tap.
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
        self._first = 0   # the slot of the touch's first finger, None once it lifted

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
                    if value < 0:
                        self.points.pop(self._slot, None)
                        if self._slot == self._first:
                            self._first = None
                    else:
                        if not self.points:
                            self._first = self._slot
                        self.points[self._slot] = self._pos.setdefault(self._slot, [self.x or 0, self.y or 0])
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
                    self._first = 0
                    dx = (self.x - self.sx) if (self.sx is not None and self.x is not None) else 0
                    dy = (self.y - self.sy) if (self.sy is not None and self.y is not None) else 0
                    if self.axis == "h" or (self.axis is None and abs(dx) >= 24 and abs(dx) >= abs(dy)):
                        gestures.append(("drag_end", dx, dy))
                    elif self.axis == "v" or (self.axis is None and abs(dy) >= 24 and abs(dy) > abs(dx)):
                        gestures.append(("vdrag_end", dy, self.sy or 0))
                    else:
                        gestures.append(("tap", self.x, self.y))
                    self.axis = None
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
