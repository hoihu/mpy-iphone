# Which side of the phone points up, for a picture that stands upright: prints
# "side top", "side left", "side bottom" or "side right", at the start and at
# every change. The server (src/main.c) runs it while somebody watches. It is
# a program of its own as the shell's services rest while the display is dark.
#
# The gyroscope and the accelerometer together (motion.Fusion) say where up
# is, also while the phone is moved. They are read one by one and not with
# motion.Orientation: that has the sensors to itself, and a game may want them.
import math
import sys
import time

sys.path.append(sys.argv[1] if len(sys.argv) > 1 else "/usr/share/mpy-app")
import motion

EVERY_MS = 40
FLAT = 0.3          # less of "up" along the glass (17 degrees off lying flat): no side is up
STAY = 55           # degrees off its middle until another side takes over: 45 is half way

SIDES = ("top", "right", "bottom", "left")      # clockwise


def side(up, last):
    """The side for "up" on the phone's axes; the last one where it is not clear."""
    x, y = up[0], up[1]
    if x * x + y * y < FLAT * FLAT:
        return last
    a = math.atan2(x, y) * 180 / math.pi        # 0: the top, 90: the right side
    if last is not None:
        off = (a - 90 * SIDES.index(last) + 180) % 360 - 180
        if abs(off) < STAY:
            return last
    return SIDES[int((a + 45) % 360 // 90)]


def main():
    f = motion.Fusion()
    last = None
    while True:
        t = time.ticks_us()
        g, a = motion.gyro(), motion.accel()
        if g is None and a is None:
            time.sleep(5)           # no sensors (now)
            continue
        f.feed([(t,) + a] if a else (), [(t,) + g] if g else ())
        if f.up:
            s = side(f.up, last)
            if s is not None and s != last:
                last = s
                sys.stdout.write("side %s\n" % s)
        time.sleep_ms(max(1, EVERY_MS - time.ticks_diff(time.ticks_us(), t) // 1000))


if __name__ == "__main__":
    main()
