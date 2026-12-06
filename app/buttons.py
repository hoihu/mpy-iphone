# MicroPython API for all iPhone 6 hardware buttons (/dev/input/event0 gpio-keys):
#   mute (113), vol_down (114), vol_up (115), power (116), home (172)
#
# Sync usage:
#   import buttons
#   b = buttons.Buttons()
#   for name, pressed, code in b.read(): ...
#   b.is_pressed("vol_up") / b.held_ms("power")
#
# Asyncio usage:
#   import asyncio, buttons
#   async def run():
#       with buttons.Buttons() as b:
#           async for name, pressed, code in b.events():
#               print(name, "down" if pressed else "up")
#           # or short/long press gestures:
#           async for name, kind, ms in b.gestures(long_ms=2000):
#               print(name, kind, ms)
import asyncio
import os
import select
import struct
import time

EVENT = "qqHHi"
EVENT_SIZE = struct.calcsize(EVENT)
EV_KEY = 0x01

MUTE = 113
VOL_DOWN = 114
VOL_UP = 115
POWER = 116
HOME = 172

NAMES = {
    MUTE: "mute",
    VOL_DOWN: "vol_down",
    VOL_UP: "vol_up",
    POWER: "power",
    HOME: "home",
}
CODES = {v: k for k, v in NAMES.items()}


def _to_code(key):
    if isinstance(key, str):
        return CODES[key]
    return key


def find_device():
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
            return "/dev/input/" + n
    return None


class _Events:
    def __init__(self, btns, poll_ms=25):
        self.btns = btns
        self.poll_ms = poll_ms
        self.queue = []

    def __aiter__(self):
        return self

    async def __anext__(self):
        while True:
            if not self.queue:
                self.queue.extend(self.btns.read())
            if self.queue:
                return self.queue.pop(0)
            await asyncio.sleep_ms(self.poll_ms)


class _Gestures:
    """Async iterator yielding (name, kind, duration_ms) where kind is 'short' or 'long'."""

    def __init__(self, btns, long_ms=2000, poll_ms=50):
        self.btns = btns
        self.long_ms = long_ms
        self.poll_ms = poll_ms
        self.long_fired = set()
        self.queue = []

    def __aiter__(self):
        return self

    async def __anext__(self):
        while True:
            now = time.ticks_ms()
            for name, pressed, code in self.btns.read():
                if pressed:
                    self.long_fired.discard(code)
                else:
                    if code in self.long_fired:
                        self.long_fired.discard(code)
                    else:
                        t0 = self.btns.last_down.get(code, now)
                        self.queue.append((name, "short", time.ticks_diff(now, t0)))
            for code, t0 in list(self.btns.pressed.items()):
                if code not in self.long_fired:
                    dt = time.ticks_diff(now, t0)
                    if dt >= self.long_ms:
                        self.long_fired.add(code)
                        self.queue.append((NAMES.get(code, str(code)), "long", dt))
            if self.queue:
                return self.queue.pop(0)
            await asyncio.sleep_ms(self.poll_ms)


class Buttons:
    """Hardware button reader with sync and asyncio interfaces."""

    def __init__(self, path=None):
        self.path = path or find_device()
        if not self.path:
            raise OSError("gpio-keys input device not found")
        self.f = open(self.path, "rb")
        self.poll = select.poll()
        self.poll.register(self.f, select.POLLIN)
        self.pressed = {}    # keycode -> ticks_ms when pressed
        self.last_down = {}  # keycode -> ticks_ms of most recent press

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.close()

    def fileno(self):
        return self.f.fileno()

    def read(self):
        """Non-blocking read of pending button events -> [(name, pressed, code), ...]."""
        out = []
        now = time.ticks_ms()
        while self.poll.poll(0):
            data = self.f.read(EVENT_SIZE)
            if not data or len(data) < EVENT_SIZE:
                break
            _, _, typ, code, value = struct.unpack_from(EVENT, data, 0)
            if typ == EV_KEY:
                if value == 1:
                    self.pressed[code] = now
                    self.last_down[code] = now
                elif value == 0:
                    self.pressed.pop(code, None)
                out.append((NAMES.get(code, str(code)), bool(value), code))
        return out

    def is_pressed(self, key):
        """Return True if key (name like 'power'/'home'/'vol_up'/'vol_down'/'mute' or int code) is held."""
        return _to_code(key) in self.pressed

    def held_ms(self, key):
        """Milliseconds the key has been held down, or None if not pressed."""
        t0 = self.pressed.get(_to_code(key))
        return None if t0 is None else time.ticks_diff(time.ticks_ms(), t0)

    def wait(self, key=None, timeout=None):
        """Blocking wait for next button event (or press of a specific key). Returns (name, pressed, code) or None."""
        want = _to_code(key) if key is not None else None
        deadline = None if timeout is None else time.time() + timeout
        while True:
            if deadline is not None:
                rem = int((deadline - time.time()) * 1000)
                if rem <= 0:
                    return None
                ready = self.poll.poll(rem)
            else:
                ready = self.poll.poll(-1)
            if not ready:
                return None
            for ev in self.read():
                if want is None or (ev[2] == want and ev[1]):
                    return ev

    async def wait_press(self, key=None, timeout=None, poll_ms=25):
        """Async wait for any button press (or a specific key). Returns (name, True, code) or None."""
        want = _to_code(key) if key is not None else None
        deadline = None if timeout is None else time.time() + timeout
        while True:
            for ev in self.read():
                if ev[1] and (want is None or ev[2] == want):
                    return ev
            if deadline is not None and time.time() >= deadline:
                return None
            await asyncio.sleep_ms(poll_ms)

    def events(self, poll_ms=25):
        """Async iterator yielding (name, pressed, code) for every button edge."""
        return _Events(self, poll_ms=poll_ms)

    def gestures(self, long_ms=2000, poll_ms=50):
        """Async iterator yielding (name, 'short'|'long', duration_ms)."""
        return _Gestures(self, long_ms=long_ms, poll_ms=poll_ms)
