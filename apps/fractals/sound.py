# The flights' sound, as the page sees it: it tells a program in C (src/sound.c,
# where the music is, too) once a frame where the flight is, and that composes
# and plays to it. The program starts when the page comes to the front and there is
# something to hear, and ends when it has not heard from here for a while.
import os
import select
import struct
import time

HERE = __file__.rsplit("/", 1)[0]
PLAYER = (HERE + "/bin/player", "/out/fractals/player")       # (the second: tools/sim.sh)
SPEAKER = "/dev/snd/pcmC0D0p"
RUN = "/run/fractals-sound"
SAY = "<I3i2f"
MAGIC = 0x444E4F53
OWN = 5                                 # the stage of a flight by hand; the others are main.py's
END = "\n"                              # the place at the end of a flight, whatever its name
LOOK_MS = 2000                          # so often it is looked after,
AGAIN_MS = 5000                         # and one that has died is started again after so long,
TRIES = 3                               # and not more often than this


def muted():
    """Is the switch on "silent"? The shell only hears of it when it is moved;
    where it stands since the start the kernel's list of pins tells."""
    d = "/sys/kernel/debug"
    try:
        try:
            f = open(d + "/gpio")
        except OSError:
            os.system("mount -t debugfs none %s 2>/dev/null" % d)
            f = open(d + "/gpio")
        with f:
            for line in f:
                if "Mute Switch" in line:
                    return " lo " in line       # (it pulls its pin down)
    except OSError:
        pass
    return False


def number(name):
    """A place's number for the player: 0 for none, 1 for the end of a flight."""
    if not name:
        return 0
    if name == END:
        return 1
    n = 0
    for c in name:
        n = (n * 31 + ord(c)) & 0xFFFFFF
    return n + 2


class Sound:
    def __init__(self):
        self.on = False                 # the page is in front
        self.mute = None                # the switch at the phone's side
        self.gain = 0.0
        self.f = None                   # the way to the player
        self.t = None                   # when it was started last
        self.tries = 0

    def start(self):
        if self.mute is None:
            self.mute = muted()
        self.on = True
        self.tries = 0
        self.t = None

    def stop(self):
        """It fades out and ends when nobody can write to it any more."""
        self.on = False
        self._close()

    def set_mute(self, on):
        self.mute = bool(on)

    def set_volume(self, v):
        """3 dB a step below full, as the games have it."""
        s = round(v * 10)
        self.gain = 2 ** ((s - 10) / 2) if s > 0 else 0.0

    def frame(self, n, stage, lz, name):
        if not self.on:
            return
        if self.mute or not self.gain:
            self._close()
            self.tries = 0
            self.t = None
            return
        if self.f is None and not self._open():
            return
        now = time.ticks_ms()
        if time.ticks_diff(now, self.seen) >= LOOK_MS:
            self.seen = now
            try:
                with open(RUN + "/pid") as f:
                    os.stat("/proc/" + f.read().strip())
            except OSError:
                self._close()           # the player is gone
                return
        if not self.poll.poll(0):       # (a full pipe would stop the picture)
            return
        self.f.write(struct.pack(SAY, MAGIC, n, stage, number(name), lz, self.gain))

    def _open(self):
        now = time.ticks_ms()
        if self.tries >= TRIES or self.t is not None and time.ticks_diff(now, self.t) < AGAIN_MS:
            return False
        self.t = now
        self.tries += 1
        for p in PLAYER:
            try:
                os.stat(p)
                break
            except OSError:
                pass
        else:
            self.tries = TRIES
            return False
        # A new FIFO each time: the last player may still be fading out on the old
        # one. The player starts before it is open here, or it would inherit it,
        # be a writer itself and never see that the page has gone.
        fifo = RUN + "/say"
        os.system("mkdir -p %s; rm -f %s; mkfifo -m 600 %s; setsid %s --serve %s %s >%s/log 2>&1 </dev/null & echo $! >%s/pid"
                  % (RUN, fifo, fifo, p, fifo, SPEAKER, RUN, RUN))
        self.seen = now
        self.f = open(fifo, "r+b")
        self.poll = select.poll()
        self.poll.register(self.f, select.POLLOUT)
        return True

    def _close(self):
        if self.f:
            self.f.close()
            self.f = None
