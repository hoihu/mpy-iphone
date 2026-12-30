#!/usr/bin/env python3
"""Draw the home screen's lettering: system/fonts/*.fnt, read by
system/letters.py. Needs Pillow; the fonts are fetched once into build/fonts.

A .fnt is a line of JSON, {"size", "up", "down", "glyphs": {char: [advance,
left, top, width, height, where]}}, all from the baseline, and after it the
glyphs' pixels, a byte each (0..255 how much ink)."""
import hashlib
import json
import os
import urllib.request

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "../../system/fonts")
CACHE = os.path.join(HERE, "../../build/fonts")
REPO = "https://raw.githubusercontent.com/google/fonts/"
NEW = "4024282d9b0cffcdb8e3024560862746178d741f/ofl/"

NUNITO = ("NunitoSans-pinned.ttf", "8b0a1d0f5983c89bc2b93f1b5fb55f9e252744b5/ofl/nunitosans/NunitoSans%5BYTLC%2Copsz%2Cwdth%2Cwght%5D.ttf",
          "f934d7142fb4784bf828da485b7dcbd90c0c80d514e9d49a5da0ed3a1ae2491d")
FIGTREE = ("Figtree.ttf", NEW + "figtree/Figtree%5Bwght%5D.ttf",
           "26ad3db9b31ff7dde67a91ff515d022d2f495cd506590699cf264f0bfe6fb714")
FRAUNCES = ("Fraunces.ttf", NEW + "fraunces/Fraunces%5BSOFT%2CWONK%2Copsz%2Cwght%5D.ttf",
            "177ff6c0f14e5550a3c624247cd1189611d4eb65d000b14944c63d967958abbb")

TEXT = [chr(c) for c in range(32, 127)] + [chr(c) for c in range(0xA1, 0x100) if c != 0xAD] + list("–—‘’“”„…€•ŒœŠšŽžŸ")
DIGITS = list("0123456789:")
WORDS = [chr(c) for c in range(97, 123)] + list(" ’-")

# name: font, size, its axes, letters, whether all digits are as wide as the widest
FONTS = {
    "small": (NUNITO, 26, (680, 100, 12, 500), TEXT, False),
    "label": (NUNITO, 30, (760, 100, 12, 500), TEXT, False),
    "text": (NUNITO, 33, (560, 100, 12, 500), TEXT, False),
    "date": (NUNITO, 42, (720, 100, 12, 500), TEXT, False),
    "list": (NUNITO, 42, (620, 100, 12, 500), TEXT, False),
    "title": (NUNITO, 60, (700, 100, 12, 500), TEXT, False),
    "digits": (FIGTREE, 182, (480,), DIGITS, True),
    "thin": (FIGTREE, 190, (300,), DIGITS, True),
    "serif": (FRAUNCES, 180, (144, 380, 60, 0), DIGITS, True),
    "tall": (FIGTREE, 228, (760,), DIGITS, True),
    "words": (FRAUNCES, 92, (100, 420, 70, 0), WORDS, False),
}


def fetch(font):
    name, url, sha = font
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        with open(path, "wb") as f:
            f.write(urllib.request.urlopen(REPO + url).read())
    if hashlib.sha256(open(path, "rb").read()).hexdigest() != sha:
        raise SystemExit("%s is not the file it was" % path)
    return path


def main():
    os.makedirs(OUT, exist_ok=True)
    total = 0
    for name, (font, size, axes, chars, even) in FONTS.items():
        ft = ImageFont.truetype(fetch(font), size)
        ft.set_variation_by_axes(list(axes))
        wide = max(ft.getlength(c) for c in DIGITS[:10])
        glyphs, ink, up, down = {}, bytearray(), 0, 0
        for c in chars:
            adv, left = ft.getlength(c), 0.0
            if even and c.isdigit():
                left = (wide - adv) / 2
                adv = wide
            x0, y0, x1, y1 = ft.getbbox(c, anchor="ls")
            x0, y0, x1, y1 = int(x0) - 1, int(y0) - 1, int(x1) + 2, int(y1) + 1
            im = Image.new("L", (x1 - x0, y1 - y0), 0)
            ImageDraw.Draw(im).text((-x0, -y0), c, 255, ft, anchor="ls")
            box = im.getbbox()
            if box is None:
                glyphs[c] = [round(adv), 0, 0, 0, 0, 0]
                continue
            im = im.crop(box)
            top = y0 + box[1]
            glyphs[c] = [round(adv), round(x0 + box[0] + left), top, im.width, im.height, len(ink)]
            ink += im.tobytes()
            if c.isalnum() and ord(c) < 128:
                up, down = max(up, -top), max(down, top + im.height)
        head = {"size": size, "up": up, "down": down, "glyphs": glyphs}
        with open(os.path.join(OUT, name + ".fnt"), "wb") as f:
            f.write(json.dumps(head, separators=(",", ":")).encode() + b"\n" + ink)
        total += len(ink)
        print("%-7s %3d letters, %3d kB" % (name, len(glyphs), len(ink) // 1024))
    lic = ["The letters in this directory are drawn from three fonts (tools/letters/make.py),\nall under the SIL Open Font License 1.1:\n"]
    for who, where in (("Nunito Sans", "8b0a1d0f5983c89bc2b93f1b5fb55f9e252744b5/ofl/nunitosans/OFL.txt"),
                       ("Figtree", NEW + "figtree/OFL.txt"), ("Fraunces", NEW + "fraunces/OFL.txt")):
        path = os.path.join(CACHE, who.replace(" ", "") + "-OFL.txt")
        if not os.path.exists(path):
            with open(path, "wb") as f:
                f.write(urllib.request.urlopen(REPO + where).read())
        text = open(path, encoding="utf-8").read()
        lic.append("==== %s ====\n\n%s" % (who, text if len(lic) == 1 else text.split("This license is copied below")[0].strip() + "\n(The licence itself is above.)\n"))
    with open(os.path.join(OUT, "LICENSE.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lic))
    print("%d kB" % (total // 1024))


if __name__ == "__main__":
    main()
