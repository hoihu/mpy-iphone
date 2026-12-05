# The phone's screen, backlight and touchscreen.
import os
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
EV_KEY = 0x01
EV_ABS = 0x03
BTN_TOUCH = 0x14A
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36


class Touch:
    """The touchscreen's evdev device. read() returns taps as (x, y) on release."""

    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        self.x = self.y = None
        self.down = False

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
        """Read what is pending (call after poll says so); list of finished taps."""
        taps = []
        data = self.f.read(EVENT_SIZE * 32)
        if not data:
            return taps
        for i in range(0, len(data) - EVENT_SIZE + 1, EVENT_SIZE):
            _, _, typ, code, value = struct.unpack_from(EVENT, data, i)
            if typ == EV_ABS:
                if code == ABS_MT_POSITION_X:
                    self.x = value
                elif code == ABS_MT_POSITION_Y:
                    self.y = value
            elif typ == EV_KEY and code == BTN_TOUCH:
                if value:
                    self.down = True
                elif self.down:
                    self.down = False
                    taps.append((self.x, self.y))
        return taps
