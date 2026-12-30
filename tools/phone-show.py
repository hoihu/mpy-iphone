# On the phone, for tools/phone.sh show: phone-show.py NUMBER SECONDS puts the
# number on the glass, as large as it goes, and the old picture back after it.
# The app must stand still meanwhile.
import fbdev
import os
import sys
import time

FB0 = "/sys/class/graphics/fb0/"
W, H = 750, 1334


def read(path):
    with open(path) as f:
        return f.read().strip()


def draw(text):
    fb = fbdev.FB(None, W, H)
    fb.fill(0x0B3D91)
    size = min(80, W // (8 * len(text)))
    fb.text(text, (W - 8 * size * len(text)) // 2 + size // 2, (H - 8 * size) // 2, 0xFFFFFF, size)
    return fb


def main():
    fb = draw(sys.argv[1])
    if len(sys.argv) > 3:               # a picture to look at, no phone needed
        fb.save_ppm(sys.argv[3])
        return
    time.sleep_ms(50)                   # a page turn under way comes to its end
    # the memory holds two screens; pan says which of them the glass shows
    stride = int(read(FB0 + "stride"))
    at = int(read(FB0 + "pan").split(",")[1]) * stride
    new, rows = bytearray(stride * H), memoryview(fb)
    for y in range(H):                  # a row there is a little longer than here
        new[y * stride:y * stride + 4 * W] = rows[y * fb.stride:y * fb.stride + 4 * W]
    light = "/sys/class/backlight/" + os.listdir("/sys/class/backlight")[0] + "/"
    was, full = read(light + "brightness"), int(read(light + "max_brightness"))
    with open("/dev/fb0", "r+b") as f:
        f.seek(at)
        old = f.read(len(new))
        if len(old) != len(new):
            sys.exit("the screen's memory cannot be read")
        try:
            f.seek(at)
            f.write(new)
            f.flush()
            if int(was) < full // 4:
                with open(light + "brightness", "w") as b:
                    b.write(str(full // 2))
            time.sleep(float(sys.argv[2]))
        finally:
            f.seek(at)
            f.write(old)
            f.flush()
            with open(light + "brightness", "w") as b:
                b.write(was)


main()
