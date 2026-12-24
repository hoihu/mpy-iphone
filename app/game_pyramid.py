# LOST PYRAMID: a labyrinth in a pyramid, seen through your own eyes. You have
# a good map, but it does not say where you are; every diamond found opens the
# way to a larger pyramid.
#
# The game itself is a program of its own (pyramid/, in C), because it draws
# with the phone's GPU: it lies on /data (pyramid/push.sh puts it there), and
# shows its pictures on the screen and reads the fingers directly. This module
# is its stand-in at the arcade: it starts it, tells it when to pause, plays
# its vibrations, and keeps the score.
#
#   /run/pyramid.ctl   to the game: "play" (again every second), "pause" or
#                      "quit", and the volume in percent
#   /run/pyramid.out   from the game: "level N", "score N", "buzz MS PERCENT",
#                      "bye" when it ends
import math
import os
import time

import fbdev
import soundtrack
from gamekit import W, H, text_center, neon_text

NAME = "LOST PYRAMID"
TAG = "3D labyrinth"
ACCENT = 0xFFB43C
MUSIC = "tomb"
DIR = "/data/pyramid"
CTL = "/run/pyramid.ctl"
OUT = "/run/pyramid.out"
LOG = "/run/pyramid.log"
PIC_W, PIC_H = 700, 300          # preview.raw: the title picture, small, as the screen wants it


def _there(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


class Game:
    external = True              # it draws on the screen itself

    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        self.score = 0
        self.level = 0
        self.over = False
        self.gone = False        # the program has ended: back to the menu
        self.missing = not _there(DIR + "/run.sh")
        self.state = "play"
        self.sent = None
        self.sent_at = 0
        self.rest = ""
        self.out = None
        if self.missing:
            return
        self.say("play")
        try:
            os.remove(OUT)
        except OSError:
            pass
        os.system("PYRAMID_FX=%s setsid %s/run.sh -pak %s/pyramid.pak >%s 2>&1 </dev/null &"
                  % (",".join(n[4:] if n.startswith("pyr_") else "-" if "pyr_" + n in soundtrack.FX else n
                              for n in soundtrack.FX), DIR, DIR, LOG))
        self.started = time.ticks_ms()

    def say(self, state):
        """Tell the game, and again every second as a sign of life."""
        self.state = state
        now = time.ticks_ms()
        msg = "%s %d\n" % (state, round(soundtrack.volume() * 100))
        if msg == self.sent and time.ticks_diff(now, self.sent_at) < 1000:
            return
        self.sent = msg
        self.sent_at = now
        try:
            with open(CTL + ".new", "w") as f:
                f.write(msg)
            os.rename(CTL + ".new", CTL)
        except OSError:
            pass

    def listen(self):
        if self.out is None:
            try:
                self.out = open(OUT)
            except OSError:
                if time.ticks_diff(time.ticks_ms(), self.started) > 8000:
                    self.gone = True     # it never came up: the log says why
                return
        new = self.out.read()
        if not new:
            return
        lines = (self.rest + new).split("\n")
        self.rest = lines.pop()
        for line in lines:
            w = line.split()
            if not w:
                continue
            try:
                if w[0] == "buzz":
                    self.kit.buzz.pulse(int(w[1]), int(w[2]) / 100)
                elif w[0] == "score":
                    self.score = max(self.score, int(w[1]))
                elif w[0] == "level":
                    self.level = int(w[1])
                elif w[0] == "bye":
                    self.gone = True
            except (ValueError, IndexError):
                pass

    def music(self):
        return "oasis" if self.level and self.level % 2 == 0 else MUSIC

    def step(self, dt, touch):
        if self.missing:
            return
        self.say("play")
        self.listen()

    def pause(self):
        if not self.missing and self.state != "pause":
            self.say("pause")

    def close(self):
        if not self.missing:
            self.say("quit")
        if self.out is not None:
            self.out.close()
            self.out = None

    def draw(self):
        """The card behind the arcade's pause screen, or what is wrong."""
        fb = self.fb
        preview(fb, 0, 0, W, H, 0.0)
        if self.missing:
            fb.blend(0, 0, W, H, 0x05030F, 150)
            neon_text(fb, NAME, 420, ACCENT, 7)
            text_center(fb, "THE GAME IS NOT ON THIS PHONE YET", 540, 0xF0F4FA, 2)
            text_center(fb, "PYRAMID/PUSH.SH PUTS IT THERE", 580, 0xF0F4FA, 2)


# a game left running by an app that is no more: it may go
if _there(CTL):
    try:
        with open(CTL, "w") as _f:
            _f.write("quit 0\n")
    except OSError:
        pass

_pic = None


def preview(fb, x, y, w, h, t):
    """The desert at evening: the game's own picture if it is here."""
    global _pic
    if _pic is None:
        _pic = False
        try:
            with open(DIR + "/preview.raw", "rb") as f:
                p = fbdev.FB(None, PIC_W, PIC_H)
                if f.readinto(p) == PIC_W * PIC_H * 4:
                    _pic = p
        except OSError:
            pass
    if _pic and w <= PIC_W and h <= PIC_H:
        sx = int((PIC_W - w) * (0.5 + 0.5 * math.sin(t * 0.25)))
        sy = int((PIC_H - h) * 0.42)
        fb.blit(_pic, x, y, 0, sx, sy, w, h)
        return
    g = y + int(h * 0.78)
    fb.gradient(x, y, w, g - y, 0x2A3A6E, 0xE89A4A)
    r = min(w, h) // 3
    sx = x + w * 3 // 4
    if h < 400:
        fb.disc(sx, y + h // 2, h // 9, 0xFFF0B0)
    for cx, hw, a, b in ((x + w * 4 // 5, r * 5 // 6, 0xC07838, 0x7A4420), (x + w * 2 // 5, r * 3 // 2, 0xD88C44, 0x8A4E24)):
        top = g - hw * 5 // 8
        fb.tri(cx - hw, g, cx, top, cx + hw // 4, g, a)
        fb.tri(cx + hw // 4, g, cx, top, min(cx + hw, x + w), g, b)
    fb.gradient(x, g, w, y + h - g, 0xD8A050, 0x8A5A28)
