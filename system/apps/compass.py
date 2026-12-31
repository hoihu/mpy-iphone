# The Compass pane: a compass rose, the speed, the phone's own attitude as a
# small 3D model, and the gyroscope as bars and as a running graph.
#
# The speed is the topic "place" (place.py): the GPS and the motion sensors
# together. The green mark on the rose is where the phone moves to, which need not
# be where it points. A tap on the speed changes the unit, or switches the GPS on.
#
# All else comes from the topic "motion" (posture.py), which finds the phone's
# own magnets while it is turned; until it has, the rose shows how to turn it. A
# tap on the rose forgets them and starts again.
APP = {"title": "Compass", "color": 0xFF5A5F}
ICON = """
tile FF7A70 C4203F
disc 50 50 35 FFFFFF
disc 50 50 30 1A2238
line 2.5 8FA0C0 50 24 50 27
line 2.5 8FA0C0 50 73 50 76
line 2.5 8FA0C0 24 50 27 50
line 2.5 8FA0C0 73 50 76 50
poly FF5A5F 64.3 29.5 56.1 54.3 43.9 45.7
poly FFFFFF 35.7 70.5 56.1 54.3 43.9 45.7
disc 50 50 3.4 1A2238
"""

import math
import time
from array import array

import appkit
import fbdev
import motion
import posture
import settings
import switches
from ui import W, H, MARGIN, BG_TOP, BG_BOT, CARD, CARD_HI, LINE, FG, DIM, MUTED, ACCENT, GOOD, WARN, BAD, mix

RED = 0xFF4B55          # north, and the x axis
AXES = (("Tilt", RED), ("Roll", GOOD), ("Turn", ACCENT))

CX, CY, R = W // 2, 366, 250      # the rose
FACE = 0x0B1426                   # its colour
HUB = 158                         # radius of the disc with the number
DIAL = (CX - R - 34, CY - R - 34, 2 * R + 68, 2 * R + 68)      # with the glow at north
POINTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

SPEED_Y, SPEED_H = 656, 148
CARDS_Y, CARDS_H = 820, 256
HALF = (W - 2 * MARGIN - 16) // 2
X2 = MARGIN + HALF + 16
MODEL = (MARGIN + 116, CARDS_Y + 148)      # where the small phone turns
SIZE = 162                                  # pixels for 150 mm
GRAPH_Y, GRAPH_H = CARDS_Y + CARDS_H + 16, 206
PLOT = (MARGIN + 20, GRAPH_Y + 52, W - 2 * MARGIN - 40, GRAPH_H - 72)
SAMPLES = 162           # of the graph: 3 s at 50 a second, 4 pixels each
UNITS = {"km/h": 3.6, "mph": 2.23694, "kn": 1.94384}      # of one metre per second
SCALES = (30, 60, 125, 250, 500, 1000, 2000)

_RAD = math.pi / 180


def _card(fb, x, y, w, h, title, accent):
    fb.rrect(x, y, w, h, 20, CARD_HI)
    fb.rrect(x + 1, y + 1, w - 2, h - 2, 19, CARD)
    fb.rrect(x + 20, y + 16, 6, 20, 3, accent)
    fb.text(title, x + 36, y + 9, DIM, 1, None, "sans")


def _soft_line(fb, x0, y0, x1, y1, color, width, alpha=255):
    """A line with soft edges: the plain one has steps where it is slanted."""
    fb.line(x0, y0, x1, y1, color, width + 1.4, alpha * 90 // 255)
    fb.line(x0, y0, x1, y1, color, width, alpha)


def _soft_ring(fb, x, y, r, t, color, alpha=255):
    fb.ring(x, y, r + 0.7, t + 1.4, color, alpha * 90 // 255)
    fb.ring(x, y, r, t, color, alpha)


FAR = 420                # mm from the eye to the small phone


class _Phone:
    """The iPhone 6 as a mesh, 67 x 138 x 7 mm; x right, y to the top, z out of
    the glass, as in motion.py."""

    def __init__(self):
        hw, hh, hz, r = 33.5, 69.0, 3.5, 9.0
        rim = []
        for cx, cy, a0 in ((hw - r, hh - r, 0), (r - hw, hh - r, 90), (r - hw, r - hh, 180), (hw - r, r - hh, 270)):
            for i in range(5):
                a = (a0 + i * 22.5) * _RAD
                rim.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        n = len(rim)
        v, f, c, fl = [], [], [], []
        for z in (hz, -hz):
            for x, y in rim:
                v += (x, y, z)
        for i in range(n):                          # the edge
            j = (i + 1) % n
            f += (i, j, n + j, n + i)
            c.append(0xAEB9CC)
            fl.append(0)
        for i in range(1, n - 1, 2):                # glass and back, as fans
            f += (0, min(i + 2, n - 1), i + 1, i)
            c.append(0x222C40)
            fl.append(0)
            f += (n, n + i, n + i + 1, n + min(i + 2, n - 1))
            c.append(0x8592AB)
            fl.append(0)
        self.body = self._mesh(v, f, c, fl)
        # what is on the glass: the screen in stripes (a gradient)
        v, f, c, fl = [], [], [], []
        rows = 10
        for i in range(rows + 1):
            y = 52 - 104 * i / rows
            v += (-29.3, y, hz, 29.3, y, hz)
        for i in range(rows):
            k = i * 2
            f += (k, k + 1, k + 3, k + 2)
            c.append(mix(0x5CC8FF, 0x5B3FE0, i / (rows - 1)))
            fl.append(1)
        for i in range(12):                         # the Home button, as anchors
            a = i * 30 * _RAD
            v += (5.2 * math.cos(a), -60.5 + 5.2 * math.sin(a), hz)
        self.home = 2 * (rows + 1)
        v += (-6, 60.5, hz, 6, 60.5, hz)            # the earpiece
        self.glass = self._mesh(v, f, c, fl)
        v = []                                      # the camera on the back, as anchors
        for i in range(12):
            a = i * 30 * _RAD
            v += (24.5 + 4.2 * math.cos(a), 60.5 + 4.2 * math.sin(a), -hz)
        v += (14.5, 60.5, -hz, 0, 28, -hz)          # the flash, and a mark
        self.lens = self._mesh(v, [], [], [])
        self.mat = array("f", [0.0] * 12)
        self.light = array("f", (-0.35, 0.75, -0.56, 0.38))

    @staticmethod
    def _mesh(v, f, c, fl):
        n = len(v) // 3
        return (array("f", v), bytes(n), array("H", f), array("I", c), bytes(fl), array("f", [0.0] * (n * 3)))

    def draw(self, fb, x, y, size, east, north, up):
        """The phone as one sees it looking north and down by 38 degrees; the
        three directions are on its own axes."""
        rx, ry, rz = east
        ax, ay, az = north
        ux, uy, uz = up
        cp, sp = 0.788, 0.616
        m = self.mat
        for i, v in enumerate((rx, ry, rz, 0,
                               ux * cp + ax * sp, uy * cp + ay * sp, uz * cp + az * sp, 0,
                               ax * cp - ux * sp, ay * cp - uy * sp, az * cp - uz * sp, FAR)):
            m[i] = v
        cam = array("f", (size * FAR / 150, x, y, 10))
        for v, g, f, col, fl, out in (self.body, self.glass):
            seen = fb.mesh(v, g, m, f, col, fl, self.light, cam, out)
        if not seen:                # its back does
            v, g, f, col, fl, out = self.lens
            fb.mesh(v, g, m, f, col, fl, self.light, cam, out)
            for i in range(1, 11):
                fb.tri(out[0], out[1], out[i * 3], out[i * 3 + 1], out[i * 3 + 3], out[i * 3 + 4], 0x141B2A)
            fb.disc(out[36], out[37], 2.2, 0xF6E7B8)
            fb.disc(out[39], out[40], 7, 0x6B7890)
        else:                       # the glass faces us
            p = [out[(self.home + i // 2) * 3 + i % 2] for i in range(24)]
            for i in range(12):
                j = (i + 1) % 12
                _soft_line(fb, p[2 * i], p[2 * i + 1], p[2 * j], p[2 * j + 1], 0x7F8DA8, 1.2)
            e = (self.home + 12) * 3
            _soft_line(fb, out[e], out[e + 1], out[e + 3], out[e + 4], 0x7F8DA8, 2)


class Main(appkit.App):
    def open(self):
        self.m = None           # what the topic "motion" said last, while the pane is up
        self.error = None
        self.fresh = False
        self.phone = _Phone()
        self.trace = [(0.0, 0.0, 0.0)] * SAMPLES
        self.rates = [0.0, 0.0, 0.0]
        self.scale = SCALES[0]
        self.pill = None
        self.place = None       # what the topic "place" said last
        self.speed = None       # the speed as shown, m/s: a little calmer
        self.speed_t = 0
        self.said = None        # the speed's card as it was drawn last
        self.static = fbdev.FB(None, W, H)
        self._draw_static(self.static)
        self.fb.blit(self.static, 0, 0)
        self._draw()
        self.subscribe("motion", self.on_motion)
        self.subscribe("place", self.on_place)
        self.subscribe("setting/net.speed", self.on_unit)

    def close(self):
        self.static = None

    def leave(self):
        self.m = self.place = self.speed = None

    def preview(self):
        pass                    # the picture of last time: no sensors for a peek

    def on_tap(self, x, y):
        if x is not None and SPEED_Y <= y < SPEED_Y + SPEED_H:
            if self.place and self.place["state"] == "off":
                switches.set("gps", True)
            else:
                units = list(UNITS)
                settings.set("net.speed", units[(units.index(settings.get("net.speed")) + 1) % len(units)])
        elif self.m and x is not None and (x - CX) ** 2 + (y - CY) ** 2 < R * R:
            posture.relearn()

    def on_motion(self, m):
        self.m = m
        self.error = None if m else "No sensors"
        if m:
            self.trace += [r[1:] for r in m["samples"]]
            if len(self.trace) > SAMPLES:
                self.trace = self.trace[-SAMPLES:]
            for i in range(3):
                self.rates[i] += 0.4 * (m["rate"][i] - self.rates[i])
        self.fresh = True

    def on_place(self, p):
        self.place = p
        v = p["speed"] if p else None
        now = time.ticks_ms()
        if v is None or self.speed is None or v == 0:
            self.speed = v
        else:
            self.speed += min(1.0, time.ticks_diff(now, self.speed_t) / 500) * (v - self.speed)
        self.speed_t = now
        self.fresh = True

    def on_unit(self, unit):
        self.said = None
        self.fresh = True

    def tick(self):
        if not self.fresh:
            return False
        self.fresh = False      # (several messages, one picture)
        self._draw()
        return True

    # --- drawing --------------------------------------------------------------
    def _draw_static(self, fb):
        fb.gradient(0, 0, W, H, BG_TOP, BG_BOT)
        fb.rect(0, 0, W, 3, APP["color"])
        fb.text("Compass", MARGIN, 28, FG, 1, None, "sans_lg")
        # the rose's bezel
        fb.glow(CX, CY, R + 90, 0x16305C, 150)
        fb.disc(CX, CY, R + 6, 0x24365A)
        fb.disc(CX, CY, R + 3, 0x0A1120)
        fb.disc(CX, CY, R, FACE)
        fb.ring(CX, CY, HUB + 2, 2, 0x1D2C4A)
        fb.disc(CX, CY, HUB, 0x0E1930)
        _card(fb, MARGIN, SPEED_Y, W - 2 * MARGIN, SPEED_H, "SPEED", GOOD)
        _card(fb, MARGIN, CARDS_Y, HALF, CARDS_H, "ATTITUDE", 0xA78BFA)
        fb.glow(MODEL[0], MODEL[1], 98, 0x2A2360, 130)
        _card(fb, X2, CARDS_Y, HALF, CARDS_H, "GYROSCOPE", WARN)
        _card(fb, MARGIN, GRAPH_Y, W - 2 * MARGIN, GRAPH_H, "ROTATION", ACCENT)
        for i, (name, color) in enumerate(AXES):
            y = CARDS_Y + 56 + i * 64
            fb.text(name, X2 + 20, y, FG, 1, None, "sans")
            fb.rrect(X2 + 20, y + 40, HALF - 40, 8, 4, LINE)
        x, y, w, h = PLOT
        for k in (0, 1, 2):
            fb.rect(x, y + k * h // 2, w, 1, 0x2A3957 if k == 1 else 0x1B2740)

    def _back(self, x, y, w, h):
        """Put the empty pane back there."""
        self.fb.blit(self.static, x, y, 0, x, y, w, h)

    def _draw(self):
        self._draw_pill()
        self._draw_dial()
        self._draw_speed()
        self._draw_attitude()
        self._draw_rates()
        self._draw_graph()

    def _draw_pill(self):
        m = self.m
        if m is None:
            text, color = self.error or "", MUTED
        elif m["state"] == "ok":
            text, color = "%d uT" % round(m["strength"] or m["field"]), GOOD
        elif m["state"] == "disturbed":
            text, color = "Magnet nearby", WARN
        else:
            text, color = "Calibrating", WARN
        if (text, color) == self.pill:
            return
        self.pill = (text, color)
        fb = self.fb
        self._back(W - MARGIN - 300, 24, 300, 48)
        if not text:
            return
        tw, _ = fb.measure(text, "sans")
        w = tw + 56
        x = W - MARGIN - w
        fb.rrect(x, 26, w, 44, 22, CARD_HI)
        fb.rrect(x + 1, 27, w - 2, 42, 21, CARD)
        fb.disc(x + 24, 48, 6, color)
        fb.text(text, x + 38, 30, FG, 1, None, "sans")

    def _draw_dial(self):
        fb = self.fb
        self._back(*DIAL)
        m = self.m
        heading = m["heading"] if m else None
        known = heading is not None and m["state"] == "ok"
        self._draw_rose(heading or 0.0, 255 if known else 70)
        p = self.place
        if known and p and p["course"] is not None:         # where it moves to
            a = (p["course"] - heading) * _RAD
            s, c = math.sin(a), -math.cos(a)
            x, y = CX + (R + 17) * s, CY + (R + 17) * c
            fb.disc(x, y, 14, BG_TOP)
            fb.disc(x, y, 10, GOOD)
        # the mark at the top: where the phone points
        color = FG if known else MUTED
        fb.tri(CX - 15, CY - R - 20, CX + 15, CY - R - 20, CX, CY - R + 8, BG_TOP)
        fb.tri(CX - 11, CY - R - 18, CX + 11, CY - R - 18, CX, CY - R + 3, color)
        if m is None:
            self._center(self.error or "", CY - 26, DIM, "sans_lg")
        elif heading is None:
            if m["state"] == "learning":
                self._draw_lesson(m["progress"])
            elif m["state"] == "disturbed":     # and has been from the start
                self._center("Lift me up", CY - 30, FG, "sans")
                self._center("too magnetic here", CY + 4, DIM, "sans")
        else:
            deg = int(heading + 0.5) % 360
            text = "%d" % deg
            tw, _ = fb.measure(text, "clock")
            fb.text(text, CX - tw // 2 - 10, CY - 112, color, 1, None, "clock")
            _soft_ring(fb, CX + tw // 2, CY - 66, 9, 3.5, color)
            self._center(POINTS[int(heading / 45 + 0.5) % 8], CY + 58, RED if known else MUTED, "sans_lg")

    def _draw_speed(self):
        p = self.place
        state = p["state"] if p else "none"
        unit = settings.get("net.speed")
        v, number = self.speed, None
        if v is not None:
            v *= UNITS[unit]
            number = "0" if v < 0.05 else "%.1f" % v if v < 9.95 else "%d" % round(v)
        if state == "fix":
            about, color = "GPS, within %d m" % round(p["accuracy"]), DIM
            if number is None:
                about = "Measuring..."
        elif state == "guess":
            about, color = "No GPS, estimated", WARN
        elif state == "searching":
            about, color = "Looking for satellites", WARN
            if p["sats"]:
                about = "%d satellite%s so far" % (p["sats"], "" if p["sats"] == 1 else "s")
        elif state == "off":
            about, color = "GPS is off. Tap to switch it on", DIM
        else:
            about, color = "No GPS" if p else "", MUTED
        where = ""
        if p and p["lat"] is not None:
            where = "%.4f %s %.4f %s" % (abs(p["lat"]), "N" if p["lat"] >= 0 else "S", abs(p["lon"]), "E" if p["lon"] >= 0 else "W")
        elif state == "searching":
            where = "Best outside, or at a window"
        now = time.ticks_ms()
        said = number, unit, about, where
        # (four times a second is as fast as one reads a number)
        if said == self.said or (self.said and number and self.said[0] and time.ticks_diff(now, self.said_t) < 250):
            return
        self.said, self.said_t = said, now
        fb = self.fb
        self._back(MARGIN + 2, SPEED_Y + 46, W - 2 * MARGIN - 4, SPEED_H - 48)
        self._back(MARGIN + 160, SPEED_Y + 4, W - 2 * MARGIN - 184, 44)
        fb.text(about, MARGIN + 20, SPEED_Y + 58, color, 1, None, "sans")
        fb.text(where, MARGIN + 20, SPEED_Y + 98, MUTED if not (p and p["lat"]) else DIM, 1, None, "mono")
        if state in ("off", "none"):
            return
        right = W - MARGIN - 24
        tw, _ = fb.measure(unit, "sans")
        fb.text(unit, right - tw, SPEED_Y + 92, DIM, 1, None, "sans")
        right -= tw + 14
        if number is None:
            for i in (0, 1):
                fb.rrect(right - 34 - i * 46, SPEED_Y + 82, 32, 8, 4, MUTED)
            return
        tw, _ = fb.measure(number, "clock")
        fb.text(number, right - tw, SPEED_Y - 13, FG if state == "fix" else WARN, 1, None, "clock")

    said_t = 0

    def _center(self, text, y, color, font):
        tw, _ = self.fb.measure(text, font)
        self.fb.text(text, CX - tw // 2, y, color, 1, None, font)

    def _draw_rose(self, heading, alpha):
        fb = self.fb
        for d in range(0, 360, 5):
            a = (d - heading) * _RAD
            s, c = math.sin(a), -math.cos(a)
            if d % 30 == 0:
                r0, color, width = R - 34, FG, 3.2
            elif d % 10 == 0:
                r0, color, width = R - 26, DIM, 2.2
            else:
                r0, color, width = R - 20, MUTED, 1.6
            if d == 0:
                color = RED
            _soft_line(fb, CX + r0 * s, CY + r0 * c, CX + (R - 12) * s, CY + (R - 12) * c, color, width, alpha)
            if d % 30:
                continue
            if d % 90 == 0:
                text, font, r = "NESW"[d // 90], "sans_lg", R - 66
                color = RED if d == 0 else FG
            else:
                text, font, r = "%d" % d, "mono", R - 60
                color = DIM
            tw, th = fb.measure(text, font)
            if alpha < 255:
                color = mix(FACE, color, alpha / 255)
            fb.text(text, int(CX + r * s - tw / 2 + 0.5), int(CY + r * c - th / 2 + 0.5), color, 1, None, font)
        if alpha == 255:
            a = -heading * _RAD
            fb.glow(CX + (R - 40) * math.sin(a), CY - (R - 40) * math.cos(a), 74, RED, 70)

    def _draw_lesson(self, progress):
        """How to turn the phone, and how far along it is."""
        fb = self.fb
        t = time.ticks_ms() / 1000
        n = 48
        pts = []
        for i in range(n + 1):
            a = i * 2 * math.pi / n
            k = 78 / (1 + math.sin(a) ** 2)
            pts.append((CX + k * math.cos(a), CY - 38 + 1.25 * k * math.sin(a) * math.cos(a)))
        for i in range(n):
            _soft_line(fb, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], CARD_HI, 5)
        head = t * 16 % n
        for i in range(14):                 # the running dot and its tail
            p = pts[int(head - i) % n]
            fb.disc(p[0], p[1], 7 - i * 0.35, WARN, 255 - i * 18)
        self._center("Turn me", CY + 26, FG, "sans")
        self._center("every way", CY + 58, DIM, "sans")
        # progress, around the hub
        steps = 60
        lit = int(progress * steps + 0.5)
        for i in range(steps):
            a = i * 6 * _RAD
            s, c = math.sin(a), -math.cos(a)
            fb.line(CX + (HUB - 16) * s, CY + (HUB - 16) * c, CX + (HUB - 7) * s, CY + (HUB - 7) * c,
                    WARN if i < lit else CARD_HI, 4)

    def _draw_attitude(self):
        fb = self.fb
        x, y, w, h = MARGIN + 2, CARDS_Y + 48, HALF - 4, CARDS_H - 50
        self._back(x, y, w, h)
        m = self.m
        up = m["up"] if m else None
        self._draw_floor(m is not None and m["heading"] is not None)
        if up is None:
            self.phone.draw(fb, MODEL[0], MODEL[1], SIZE, (1, 0, 0), (0, 0.954, -0.3), (0, 0.3, 0.954))
            return
        self.phone.draw(fb, MODEL[0], MODEL[1], SIZE, *[motion.to_phone(m["q"], v) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1))])
        # both from the level: steady in every attitude, unlike motion.tilt()
        for i, (name, v) in enumerate((("pitch", up[1]), ("roll", up[0]))):
            ty = y + 26 + i * 82
            text = "%d" % round(math.asin(max(-1, min(1, v))) / _RAD)
            right = x + w - 34
            tw, _ = fb.measure(text, "sans_lg")
            fb.text(text, right - tw, ty, FG, 1, None, "sans_lg")
            _soft_ring(fb, right + 9, ty + 14, 5, 2, FG)
            tw, _ = fb.measure(name, "mono")
            fb.text(name, right - tw, ty + 46, DIM, 1, None, "mono")

    def _draw_floor(self, known):
        """A ring on the ground around the small phone, north at the far side."""
        fb = self.fb
        k = SIZE / 150 * FAR

        def at(r, a):
            x, y = r * math.sin(a), r * math.cos(a)
            d = k / (FAR + y * 0.788)
            return MODEL[0] + x * d, MODEL[1] - y * 0.616 * d

        last = at(84, 0)
        for i in range(1, 49):
            p = at(84, i * math.pi / 24)
            _soft_line(fb, last[0], last[1], p[0], p[1], 0x33476E, 1.6)
            last = p
        if not known:
            return              # this north is a guess
        for i in range(4):
            a, b = at(78, i * math.pi / 2), at(90, i * math.pi / 2)
            _soft_line(fb, a[0], a[1], b[0], b[1], MUTED if i else RED, 3)
        x, y = at(108, 0)
        tw, th = fb.measure("N", "mono")
        fb.text("N", int(x - tw / 2), int(y - th / 2), RED, 1, None, "mono")

    def _draw_rates(self):
        fb = self.fb
        x, w = X2 + 20, HALF - 40
        for i, (name, color) in enumerate(AXES):
            y = CARDS_Y + 56 + i * 64
            self._back(x + 80, y, w - 80, 36)
            self._back(x, y + 36, w, 16)
            v = self.rates[i]
            text = "%+d" % round(v) if abs(v) >= 0.5 else "0"
            unit, _ = fb.measure("/s", "mono")
            tw, _ = fb.measure(text, "sans_lg")
            tx = x + w - unit - 18
            fb.text(text, tx - tw, y - 10, FG if self.m else MUTED, 1, None, "sans_lg")
            _soft_ring(fb, tx + 8, y + 8, 4, 1.8, DIM)
            fb.text("/s", x + w - unit, y + 4, DIM, 1, None, "mono")
            # from the middle, growing fast at first: a gentle turn shows too
            part = min(1.0, math.sqrt(abs(v) / 500)) * w / 2
            if part >= 4:
                mid = x + w // 2
                fb.rrect(int(mid if v > 0 else mid - part), y + 40, int(part), 8, 4, color)
            fb.rect(x + w // 2 - 1, y + 37, 2, 14, DIM)

    def _draw_graph(self):
        fb = self.fb
        x, y, w, h = PLOT
        self._back(x, y - 4, w, h + 8)
        self._back(W - MARGIN - 220, GRAPH_Y + 8, 200, 38)
        peak = max(max(abs(v) for v in p) for p in self.trace)
        want = SCALES[-1]
        for s in SCALES:
            if peak <= s * 0.95:
                want = s
                break
        # up at once, down only when there is room to spare
        if want > self.scale or peak < self.scale * 0.35:
            self.scale = want
        text = "%d" % self.scale
        tw, _ = fb.measure(text, "mono")
        ux = W - MARGIN - 20 - fb.measure("/s", "mono")[0]
        fb.text("/s", ux, GRAPH_Y + 13, MUTED, 1, None, "mono")
        _soft_ring(fb, ux - 8, GRAPH_Y + 19, 4, 1.8, MUTED)
        fb.text(text, ux - 18 - tw, GRAPH_Y + 13, MUTED, 1, None, "mono")
        mid, k = y + h / 2, h / 2 / self.scale
        step = w / (SAMPLES - 1)
        n = len(self.trace)
        for i, (_, color) in enumerate(AXES):
            px, py = x, mid - self.trace[0][i] * k
            for j in range(2, n, 2):
                qx = x + j * step
                qy = mid - max(-self.scale, min(self.scale, self.trace[j][i])) * k
                fb.line(px, py, qx, qy, color, 4.4, 70)
                fb.line(px, py, qx, qy, color, 2.4)
                px, py = qx, qy
            fb.disc(px - 2, py, 5, color)
