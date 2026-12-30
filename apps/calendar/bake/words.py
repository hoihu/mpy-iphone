#!/usr/bin/env python3
"""bake/words.py: draws what the system's fonts have no size for, into words.bin
(which is in the repository; run this only to change it): the seven weekdays in
large letters, and the numbers 1 to 31 in small ones for the page of a year.
Needs Pillow; the font is the system's, Nunito Sans.

words.bin: eight pictures, Monday to Sunday and then the numbers side by side,
each in a cell of 28 pixels. Of each, its width and height (2 bytes each, low
byte first), the length of what follows (2 bytes), and one byte of coverage a
pixel, compressed (zlib)."""
import importlib.util
import os
import struct
import zlib

from PIL import Image, ImageDraw, ImageFont

here = os.path.dirname(os.path.abspath(__file__)) + "/.."
spec = importlib.util.spec_from_file_location("gen_fonts", here + "/../../micropython/modules/fbdev/gen_fonts.py")
fonts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fonts)
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
SIZE, HEIGHT, WIDEST = 80, 76, 450      # 76: from the top of a d to the bottom of a y

font = ImageFont.truetype(fonts.fetch(fonts.NUNITO), SIZE)
font.set_variation_by_axes([850, 100, 12, 500])
top = min(font.getbbox(d)[1] for d in DAYS)
out = b""
for d in DAYS:
    x0, _, x1, y1 = font.getbbox(d)
    w = x1 - x0
    assert w <= WIDEST and y1 - top <= HEIGHT, (d, w, y1 - top)
    img = Image.new("L", (w, HEIGHT), 0)
    ImageDraw.Draw(img).text((-x0, -top), d, fill=255, font=font)
    z = zlib.compress(img.tobytes(), 9)
    out += struct.pack("<HHH", w, HEIGHT, len(z)) + z
    print(d, w, y1 - top, len(z))
CELL, TALL = 28, 20
small = ImageFont.truetype(fonts.fetch(fonts.NUNITO), 19)
small.set_variation_by_axes([700, 100, 12, 500])
img = Image.new("L", (31 * CELL, TALL), 0)
for n in range(1, 32):
    x0, _, x1, _ = small.getbbox("%d" % n)
    ImageDraw.Draw(img).text(((n - 1) * CELL + (CELL - x1 - x0) // 2, 16), "%d" % n, fill=255, font=small, anchor="ls")
z = zlib.compress(img.tobytes(), 9)
out += struct.pack("<HHH", img.width, TALL, len(z)) + z
with open(here + "/words.bin", "wb") as f:
    f.write(out)
