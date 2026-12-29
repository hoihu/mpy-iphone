# Checks modules/v4l2/photo.c on the build machine: a burst of a made-up
# scene, shaken, noisy, with something moving through it, must come out as
# one clean picture of the reference frame. No camera needed.
import os
import random
import subprocess
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

tool, tmp = sys.argv[1], sys.argv[2]
W, H, PAD = 800, 608, 48
PLAIN = (1, 0, 0, 1, 0, 1, 0, 0)
random.seed(4)


def scene():
    """A larger picture than the frame, so that the frame can move over it."""
    w, h = W + 2 * PAD, H + 2 * PAD
    img = Image.new("L", (w, h))
    img.putdata([60 + 90 * x // w + 40 * y // h for y in range(h) for x in range(w)])
    d = ImageDraw.Draw(img)
    for i in range(260):
        x, y, s = random.randrange(w), random.randrange(h), random.randrange(6, 60)
        shade = random.randrange(20, 235)
        if i % 2:
            d.ellipse((x, y, x + s, y + s), fill=shade)
        else:
            d.line((x, y, x + s, y + random.randrange(-60, 60)), fill=shade, width=random.randrange(1, 5))
    return img.filter(ImageFilter.GaussianBlur(0.7))


def noisy(img, sigma):
    """Gaussian noise of a given strength."""
    n = Image.effect_noise(img.size, sigma)      # around 128
    return ImageChops.add(img, n, 1, -128)


def nv12(y, cb=118, cr=140):
    return y.tobytes() + bytes((cb, cr)) * (W * H // 4)


def develop(frames, look, name="burst", threads=2):
    src, out = os.path.join(tmp, name), os.path.join(tmp, name + ".out")
    with open(src, "wb") as f:
        for y in frames:
            f.write(nv12(y))
    said = subprocess.run([tool, "photo", src, str(W), str(H), str(W), str(len(frames))]
                          + [str(v) for v in look] + [str(threads), out],
                          check=True, capture_output=True, text=True).stdout.split()
    with open(out, "rb") as f:
        raw = f.read()
    return Image.frombytes("L", (W, H), raw[:W * H]), raw[W * H:], dict(zip(said[::2], map(float, said[1::2])))


def rms(a, b, box=None):
    d = ImageChops.difference(a, b)
    return ImageStat.Stat(d.crop(box) if box else d).rms[0]


failed = 0


def check(what, value, ok):
    global failed
    failed += not ok
    print("%-52s %7.2f  %s" % (what, value, "ok" if ok else "FAILED"))


big = scene()
at = lambda dx, dy: big.crop((PAD + dx, PAD + dy, PAD + dx + W, PAD + dy + H))
clean = at(0, 0)
SIGMA = 8
one = rms(noisy(clean, SIGMA), clean)

# held still
got, uv, st = develop([noisy(clean, SIGMA) for _ in range(8)], PLAIN)
check("still, 8 frames: noise left of %.1f" % one, rms(got, clean), rms(got, clean) < one * 0.45)
check("still: frames merged", st["merged"], st["merged"] > 7)
check("still: noise measured (%d put in)" % SIGMA, st["noise"], 0.75 * SIGMA < st["noise"] < 1.35 * SIGMA)
check("still: colour kept", abs(uv[0] - 118) + abs(uv[1] - 140), abs(uv[0] - 118) + abs(uv[1] - 140) <= 1)

# shaken: up to 40 pixels between frames
moves = [(0, 0), (3, -2), (9, 5), (17, 12), (-25, 20), (40, -33), (-11, -38)]
got, uv, st = develop([noisy(at(*m), SIGMA) for m in moves], PLAIN)
want = at(*moves[int(st["reference"])])
check("shaken, 7 frames: noise left", rms(got, want), rms(got, want) < one * 0.6)
check("shaken: frames merged", st["merged"], st["merged"] > 5.5)

# smooth, dim, and the light fades a little: no reason to think it moved
slope = Image.new("L", (W, H))
slope.putdata([24 + 60 * x // W + 40 * y // H for y in range(H) for x in range(W)])
fading = [slope.point(lambda v, i=i: v - i) for i in range(8)]
got, uv, st = develop([noisy(f, 6) for f in fading], PLAIN)
want = fading[int(st["reference"])]
check("fading: how far it seems to have moved", st["shift"], st["shift"] < 8)
edge = max(rms(got, want, b) for b in ((0, 0, W, 60), (0, 0, 60, H), (W - 60, 0, W, H), (0, H - 60, W, H)))
check("fading: noise left at the edges of %.1f" % one, edge, edge < 6 * 0.75)

# moved by a lot: what a frame does not show has to come from the others
wide = scene().resize((2 * W, 2 * H))
far = [wide.crop((300 + d, 200 + d // 2, 300 + d + W, 200 + d // 2 + H)) for d in (0, 0, 96, -96)]
got, uv, st = develop([noisy(f, 4) for f in far], PLAIN)
want = far[int(st["reference"])]
edge = max(rms(got, want, b) for b in ((0, 0, W, 48), (0, 0, 96, H), (W - 96, 0, W, H), (0, H - 48, W, H)))
check("far apart: noise left at the edges", edge, edge < 4.4)

# something bright walks through a still scene: it must show once, whole
frames = []
for i in range(6):
    f = clean.copy()
    ImageDraw.Draw(f).rectangle((100 + 70 * i, 200, 160 + 70 * i, 330), fill=240)
    frames.append(f)
got, uv, st = develop([noisy(f, 4) for f in frames], PLAIN)
want = frames[int(st["reference"])]
check("walker: worst of the places it was at", max(rms(got, want, (100 + 70 * i, 200, 160 + 70 * i, 330)) for i in range(6)),
      max(rms(got, want, (100 + 70 * i, 200, 160 + 70 * i, 330)) for i in range(6)) < 6)

# one frame, nothing asked for: the picture as it was; two threads as one
got, uv, st = develop([clean], PLAIN)
check("one frame, plain look: change", rms(got, clean), rms(got, clean) < 1.6)
look = (0, 0.6, 0.15, 1.2, 0.8, 1.1, 0, 0)
burst = [noisy(at(i, -i), 5) for i in range(4)]
a, b = develop(burst, look, threads=1), develop(burst, look, threads=2)
check("one thread and two agree", rms(a[0], b[0]), a[0].tobytes() == b[0].tobytes() and a[1] == b[1])

# a dark picture is brightened; one that is bright already is left alone
dark = clean.point(lambda v: v // 4)
got, uv, st = develop([dark], look)
check("dark: mean brightness from %.0f" % ImageStat.Stat(dark).mean[0], ImageStat.Stat(got).mean[0],
      ImageStat.Stat(got).mean[0] > 1.7 * ImageStat.Stat(dark).mean[0])
bright = clean.point(lambda v: 150 + v * 100 // 255)
got, uv, st = develop([bright], look)
check("bright: brightened by", st["gain"], st["gain"] < 1.05)
sys.exit(1 if failed else 0)
