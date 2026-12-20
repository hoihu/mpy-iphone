# Checks modules/v4l2/nv12.c on the build machine: a test picture goes through
# the JPEG writer and the screen conversion at every turn, and comes back
# through Pillow to be compared with the picture turned by Pillow.
import os
import subprocess
import sys

from PIL import Image, ImageDraw

tool, tmp = sys.argv[1], sys.argv[2]


def picture(w, h):
    """Smooth colour fields with a few sharp marks that tell every turn apart."""
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = (x * 255 // w, y * 255 // h, (x + y) * 255 // (w + h))
    d = ImageDraw.Draw(img)
    d.rectangle((16, 16, w // 4, h // 4), fill=(255, 255, 255))     # top left: white
    d.rectangle((w - w // 4, 16, w - 16, h // 6), fill=(255, 0, 0))  # top right: red
    d.ellipse((w // 2 - 60, h // 2 - 60, w // 2 + 60, h // 2 + 60), fill=(0, 0, 0))
    return img


def to_nv12(img, stride):
    w, h = img.size
    y, cb, cr = img.convert("YCbCr").split()  # full range BT.601, as JPEG
    cb = cb.resize((w // 2, h // 2), Image.BOX)
    cr = cr.resize((w // 2, h // 2), Image.BOX)
    out = bytearray(stride * h * 3 // 2)
    yb, cbb, crb = y.tobytes(), cb.tobytes(), cr.tobytes()
    for r in range(h):
        out[r * stride:r * stride + w] = yb[r * w:(r + 1) * w]
    base = stride * h
    for r in range(h // 2):
        row = bytearray(w)
        row[0::2] = cbb[r * (w // 2):(r + 1) * (w // 2)]
        row[1::2] = crb[r * (w // 2):(r + 1) * (w // 2)]
        out[base + r * stride:base + r * stride + w] = row
    return bytes(out)


def turned(img, rot, mirror):
    out = img.rotate(-rot, expand=True) if rot else img  # Pillow turns anticlockwise
    return out.transpose(Image.FLIP_LEFT_RIGHT) if mirror else out


def mean_error(a, b):
    """Mean absolute difference per channel; chroma edges are soft in 4:2:0."""
    ab, bb = a.tobytes(), b.tobytes()
    return sum(abs(x - y) for x, y in zip(ab[::7], bb[::7])) / len(ab[::7])


failed = 0
for w, h, stride in ((640, 360, 640), (328, 248, 384), (1280, 720, 1280)):
    src = picture(w, h)
    raw = os.path.join(tmp, "in.nv12")
    with open(raw, "wb") as f:
        f.write(to_nv12(src, stride))
    for rot in (0, 90, 180, 270):
        for mirror in (0, 1):
            want = turned(src, rot, mirror)
            jpg = os.path.join(tmp, "out.jpg")
            subprocess.run([tool, "jpeg", raw, str(w), str(h), str(stride), str(rot), str(mirror), "92", jpg], check=True, stdout=subprocess.DEVNULL)
            got = Image.open(jpg).convert("RGB")
            e_jpeg = mean_error(got, want) if got.size == want.size else 999
            out = os.path.join(tmp, "out.xrgb")
            subprocess.run([tool, "xrgb", raw, str(w), str(h), str(stride), str(rot), str(mirror), str(want.size[0]), str(want.size[1]), out], check=True)
            with open(out, "rb") as f:
                got = Image.frombuffer("RGBA", want.size, f.read(), "raw", "BGRA", 0, 1).convert("RGB")
            e_rgb = mean_error(got, want)
            ok = e_jpeg < 2.5 and e_rgb < 2.5
            failed += not ok
            print("%4dx%-4d stride %4d rot %3d mirror %d  jpeg %.2f  screen %.2f  %s" % (w, h, stride, rot, mirror, e_jpeg, e_rgb, "ok" if ok else "FAILED"))
    if w == 1280:
        # filling a 750x1334 screen from a 1280x720 frame turned upright
        out = os.path.join(tmp, "fill.xrgb")
        subprocess.run([tool, "xrgb", raw, str(w), str(h), str(stride), "90", "0", "750", "1334", out], check=True)
        with open(out, "rb") as f:
            got = Image.frombuffer("RGBA", (750, 1334), f.read(), "raw", "BGRA", 0, 1).convert("RGB")
        t = turned(src, 90, 0)  # 720x1280: the scale is 1334/1280, the sides cropped
        cw = round(750 * 1280 / 1334)
        want = t.crop(((720 - cw) // 2, 0, (720 - cw) // 2 + cw, 1280)).resize((750, 1334), Image.NEAREST)
        e = mean_error(got, want)
        ok = e < 3.0
        failed += not ok
        print("fill 750x1334 from 1280x720 turned 90: %.2f  %s" % (e, "ok" if ok else "FAILED"))
        # zoom 2x: the middle half, as a smaller JPEG and filling the same rectangle
        for rot, mirror in ((0, 0), (90, 0), (270, 1)):
            t = turned(src, rot, mirror)
            tw, th = t.size
            mid = t.crop((tw // 4, th // 4, tw // 4 + tw // 2, th // 4 + th // 2))
            jpg = os.path.join(tmp, "zoom.jpg")
            subprocess.run([tool, "jpeg", raw, str(w), str(h), str(stride), str(rot), str(mirror), "92", jpg, "512"], check=True, stdout=subprocess.DEVNULL)
            got = Image.open(jpg).convert("RGB")
            e_jpeg = mean_error(got, mid) if got.size == mid.size else 999
            out = os.path.join(tmp, "zoom.xrgb")
            subprocess.run([tool, "xrgb", raw, str(w), str(h), str(stride), str(rot), str(mirror), str(tw), str(th), out, "512"], check=True)
            with open(out, "rb") as f:
                got = Image.frombuffer("RGBA", (tw, th), f.read(), "raw", "BGRA", 0, 1).convert("RGB")
            e_rgb = mean_error(got, mid.resize((tw, th), Image.NEAREST))
            ok = e_jpeg < 2.5 and e_rgb < 3.0
            failed += not ok
            print("zoom 2x rot %3d mirror %d  jpeg %.2f (%dx%d)  screen %.2f  %s" % (rot, mirror, e_jpeg, mid.size[0], mid.size[1], e_rgb, "ok" if ok else "FAILED"))
sys.exit(1 if failed else 0)
