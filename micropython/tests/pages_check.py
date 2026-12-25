# What tools/test-pages.sh runs: fbdev's pages on a screen that is a file
# (fakefb.h). argv[1] names the case, FAKEFB_* in the environment made it so.
import os
import sys
import time

import fbdev

W, H, STRIDE = 750, 1334, 3008
FB = "fb"
LOG = "fb.log"


def log():
    try:
        with open(LOG) as f:
            return [(int(a), b, int(c)) for a, b, c in (l.split() for l in f)]
    except OSError:
        return []


def glass():
    """The page the panel shows, by the log."""
    p = 0
    for _, what, n in log():
        if what == "glass":
            p = n
    return p


def pixel(page, x, y):
    with open(FB, "rb") as f:
        f.seek((page * H + y) * STRIDE + x * 4)
        b = f.read(4)
    return b[2] << 16 | b[1] << 8 | b[0]


def check(what, got, want):
    if got != want:
        print("FAILED", case, what, "got", got, "want", want)
        sys.exit(1)


def seen(fb, what, points):
    fb.wait()
    p = glass()
    for x, y, c in points:
        check("%s at %d,%d on page %d" % (what, x, y, p), pixel(p, x, y), c)


R, G, B, GREY = 0xFF0000, 0x00FF00, 0x0000FF, 0x404040
case = sys.argv[1]
fb = fbdev.FB(FB)
two = case == "two"
check("what was on the screen stays", pixel(0, 5, 5), 0x111111)

# changes only, frame after frame: each has all the ones before it
fb.rect(0, 0, 100, 100, R)
fb.show()
seen(fb, "first", ((5, 5, R), (300, 300, 0x111111), (749, 1333, 0x111111)))
fb.rect(200, 200, 50, 50, G)
fb.show()
seen(fb, "second", ((5, 5, R), (210, 210, G), (749, 1333, 0x111111)))
fb.rect(400, 1300, 350, 34, B)
fb.show()
seen(fb, "third", ((5, 5, R), (210, 210, G), (749, 1333, B), (300, 300, 0x111111)))
fb.rect(0, 0, 10, 10, G)
fb.show()
seen(fb, "fourth", ((5, 5, G), (50, 50, R), (210, 210, G), (749, 1333, B)))
n = len(log())
fb.show()
fb.wait()
check("nothing new, no turn", len(log()), n)

# whole frames, straight into the hidden page
pane = fbdev.FB(None, W, H)
for i, c in enumerate((R, G, B, GREY, R)):
    pane.fill(c)
    fb.begin()
    before = pixel(glass(), 300, 300)
    fb.blit(pane, 0, 0)
    fb.rect(740, 0, 300, 20, c ^ 0xFFFFFF)      # over the edge
    if i:
        check("not seen before it is shown", pixel(glass(), 300, 300), before)
    fb.show()
    seen(fb, "whole %d" % i, ((0, 0, c), (749, 1333, c), (739, 5, c), (745, 5, c ^ 0xFFFFFF)))
    fb.rect(300, 300, 10, 10, 0)                # (and drawn over: not a frame yet)

# back to changes: a whole frame first, as begin() asks
fb.blit(pane, 0, 0)
fb.show()
fb.rect(1, 1, 5, 5, B)
fb.show()
seen(fb, "after whole frames", ((2, 2, B), (300, 300, R), (749, 1333, R)))

# time: a frame a refresh, and a slow one does not lose a second refresh
def pace(work_ms, frames=30):
    fb.begin(); fb.blit(pane, 0, 0); fb.show(); fb.wait()
    t0 = time.ticks_us()
    for _ in range(frames):
        time.sleep_ms(work_ms)
        fb.begin()
        fb.blit(pane, 0, 0)
        fb.show()
    fb.wait()
    return time.ticks_diff(time.ticks_us(), t0) / 1000 / frames

fast, slow = pace(4), pace(21)
print("%s: synced %s, a frame with 4 ms of work every %.1f ms, with 21 ms every %.1f ms" % (case, fb.synced, fast, slow))
check("synced", fb.synced, case != "nosync")
if case != "nosync":
    check("a frame a refresh", 16 <= fast <= 18.5, True)
check("a slow frame is not held to the next but one", slow < 29, True)

# lent to another program: the first page, whatever was in front (or the one
# that would not turn away: the program asks the kernel which it is)
for c in (G, B, R):
    pane.fill(c)
    fb.begin(); fb.blit(pane, 0, 0); fb.show()
    fb.lend()
    p = glass()
    if case != "fails-later":
        check("the first page is lent", p, 0)
    check("with the picture", (pixel(p, 0, 0), pixel(p, 749, 1333)), (c, c))
    m = len(log())
    fb.lend()
    check("lent already", len(log()), m)
fb.begin()
fb.lend()
check("a frame begun and lent", pixel(glass(), 9, 9), R)
fb.fill(GREY)
fb.show()
seen(fb, "taken back", ((0, 0, GREY), (749, 1333, GREY)))

turns = [x for x in log() if x[1] == "turn"]
if two:
    check("the pages take turns", any(p == 1 for _, _, p in turns), True)
elif case == "one" or case == "nosync":
    check("one page never turns", turns, [])

# a new start goes on from the page in front, and the last frame is shown
fb.begin(); fb.blit(pane, 0, 0); fb.show()
fb.close()
fb = fbdev.FB(FB)
fb.rect(0, 0, 4, 4, G)
fb.show()
seen(fb, "after a restart", ((1, 1, G), (300, 300, R), (749, 1333, R)))
fb.close()
fb.close()
print(case, "ok")
