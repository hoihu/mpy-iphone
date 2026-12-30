# The simulator's fingers and buttons: the whole UI without a phone
# (tools/sim.sh). The shell runs as on the phone, but reads its input from a
# script and draws into a buffer that the script saves as pictures.
#
# The script, a step a line (# starts a comment):
#   wait MS                    let the UI run
#   tap X Y
#   swipe left|right|up|down   across the middle of the screen
#   drag X0 Y0 X1 Y1 [MS]      one finger, MS on the way (default 200)
#   down X Y / move X Y / up   one finger, step by step (a held finger)
#   pinch X Y D0 D1 [MS]       two fingers around a point, D0 and then D1 apart
#   key NAME [MS]              home, power, vol_up, vol_down, mute; held MS (default 60)
#   pub TOPIC [JSON]           a message on the bus
#   sh COMMAND                 a shell command
#   shot NAME                  the screen as NAME.ppm next to MPY_SIM's file
# Without a script: the first pane, saved as MPY_SIM's file.
#
# The events are evdev's, as the touchscreen and gpio-keys send them, so the
# gestures are recognised by the same code (hw.Touch) as on the phone.
import json
import os
import time

import bus
import hw

SYN = (hw.EV_SYN, 0, 0)


class _Touch(hw.Touch):
    def __init__(self):
        super().__init__(None)
        self.f = "touch"
        self.path = "sim"
        self.queue = []

    def _next(self):
        return self.queue.pop(0) if self.queue else None


class _Buttons(hw.Buttons):
    def __init__(self):
        super().__init__(None)
        self.f = "buttons"
        self.path = "sim"
        self.queue = []

    def _next(self):
        return self.queue.pop(0) if self.queue else None


def _down(x, y):
    return [(hw.EV_ABS, hw.ABS_MT_SLOT, 0), (hw.EV_ABS, hw.ABS_MT_TRACKING_ID, 1),
            (hw.EV_ABS, hw.ABS_MT_POSITION_X, x), (hw.EV_ABS, hw.ABS_MT_POSITION_Y, y),
            (hw.EV_KEY, hw.BTN_TOUCH, 1), SYN]


def _move(x, y):
    return [(hw.EV_ABS, hw.ABS_MT_SLOT, 0), (hw.EV_ABS, hw.ABS_MT_POSITION_X, x),
            (hw.EV_ABS, hw.ABS_MT_POSITION_Y, y), SYN]


def _up():
    return [(hw.EV_ABS, hw.ABS_MT_SLOT, 0), (hw.EV_ABS, hw.ABS_MT_TRACKING_ID, -1),
            (hw.EV_KEY, hw.BTN_TOUCH, 0), SYN]


def _two(x, y, d, kind):
    """Two fingers side by side, d apart: kind 1 they land, 0 move, -1 leave."""
    out = []
    for slot, fx in ((0, x - d // 2), (1, x + d // 2)):
        out.append((hw.EV_ABS, hw.ABS_MT_SLOT, slot))
        if kind:
            out.append((hw.EV_ABS, hw.ABS_MT_TRACKING_ID, slot + 1 if kind > 0 else -1))
        if kind >= 0:
            out += [(hw.EV_ABS, hw.ABS_MT_POSITION_X, fx), (hw.EV_ABS, hw.ABS_MT_POSITION_Y, y)]
    if kind:
        out.append((hw.EV_KEY, hw.BTN_TOUCH, 1 if kind > 0 else 0))
    return out + [SYN]


SWIPES = {
    "left": (600, 700, 150, 700),
    "right": (150, 700, 600, 700),
    "up": (375, 1000, 375, 400),
    "down": (375, 300, 375, 900),
}
KEYS = {v: k for k, v in hw.KEY_NAMES.items()}


class Sim:
    """Stands in for select.poll(): poll() plays the script."""

    def __init__(self, out, script=None):
        self.out = out
        self.dir = out.rsplit("/", 1)[0] if "/" in out else "."
        self.touch = _Touch()
        self.buttons = _Buttons()
        self.shell = None
        self.steps = []     # (ms after the step before, what, argument)
        if script:
            with open(script) as f:
                for line in f:
                    self.add(line)
        else:
            self.steps.append((400, "shot", out))
        self.next_at = None

    def register(self, f, events):
        pass

    def unregister(self, f):
        pass

    def add(self, line):
        w = line.split("#", 1)[0].split()
        if not w:
            return
        cmd, a = w[0], w[1:]
        st = self.steps
        if cmd == "wait":
            st.append((int(a[0]), None, None))
        elif cmd == "tap":
            x, y = int(a[0]), int(a[1])
            st.append((0, "touch", _down(x, y)))
            st.append((40, "touch", _up()))
        elif cmd in ("swipe", "drag"):
            if cmd == "swipe":
                x0, y0, x1, y1 = SWIPES[a[0]]
                ms = 200
            else:
                x0, y0, x1, y1 = [int(v) for v in a[:4]]
                ms = int(a[4]) if len(a) > 4 else 200
            n = max(2, ms // 16)
            st.append((0, "touch", _down(x0, y0)))
            for i in range(1, n + 1):
                st.append((16, "touch", _move(x0 + (x1 - x0) * i // n, y0 + (y1 - y0) * i // n)))
            st.append((16, "touch", _up()))
        elif cmd == "pinch":
            x, y, d0, d1 = [int(v) for v in a[:4]]
            n = max(2, (int(a[4]) if len(a) > 4 else 300) // 16)
            st.append((0, "touch", _two(x, y, d0, 1)))
            for i in range(1, n + 1):
                st.append((16, "touch", _two(x, y, d0 + (d1 - d0) * i // n, 0)))
            st.append((16, "touch", _two(x, y, d1, -1)))
        elif cmd == "down":
            st.append((0, "touch", _down(int(a[0]), int(a[1]))))
        elif cmd == "move":
            st.append((16, "touch", _move(int(a[0]), int(a[1]))))
        elif cmd == "up":
            st.append((16, "touch", _up()))
        elif cmd == "key":
            code = KEYS[a[0]]
            st.append((0, "key", (code, 1)))
            st.append((int(a[1]) if len(a) > 1 else 60, "key", (code, 0)))
        elif cmd == "pub":
            rest = " ".join(a[1:])
            try:
                value = json.loads(rest) if rest else None
            except ValueError:
                value = rest
            st.append((0, "pub", (a[0], value)))
        elif cmd == "sh":
            st.append((0, "sh", " ".join(a)))
        elif cmd == "shot":
            st.append((0, "shot", "%s/%s.ppm" % (self.dir, a[0])))
        else:
            raise ValueError("sim: unknown step " + line)

    def poll(self, timeout):
        now = time.ticks_ms()
        if not self.steps:
            self.shell.alive = False
            return []
        if self.next_at is None:
            self.next_at = time.ticks_add(now, self.steps[0][0])
        wait = time.ticks_diff(self.next_at, now)
        if timeout >= 0 and timeout < wait:
            time.sleep_ms(timeout)
            return []
        if wait > 0:
            time.sleep_ms(wait)
        _, what, arg = self.steps.pop(0)
        self.next_at = None
        if what == "touch":
            self.touch.queue.extend(arg)
            return [(self.touch.f, 1)]
        if what == "key":
            self.buttons.queue.append((hw.EV_KEY, arg[0], arg[1]))
            return [(self.buttons.f, 1)]
        if what == "pub":
            bus.publish(arg[0], arg[1])
        elif what == "sh":
            os.system(arg)
        elif what == "shot":
            self.shell.screen.save_ppm(arg)
            print("saved", arg)
        return []
