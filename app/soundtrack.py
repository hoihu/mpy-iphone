# The arcade's soundtrack: a slow synthwave loop in D minor for NEON DRIVE,
# made on the phone and played by a process of its own, so that the game's
# frames never wait for the sound and the sound never stutters with them.
#
#   import soundtrack
#   soundtrack.play()             # start it, or keep it going: call this at
#                                 # least every two seconds while it should play
#   soundtrack.stop()             # fade out; the player process ends
#   soundtrack.volume()           # 0.0 .. 1.0, kept on /data
#   soundtrack.set_volume(0.4)
#
# The loop is 8 bars at 92 beats a minute (21 s): a pad of detuned saws, a
# rolling bass, a plucked arpeggio and a slow lead through an echo, soft
# drums. It is rendered once, in about two seconds, by @micropython.viper
# kernels (integer oscillators, one-pole filters, envelopes, a feedback
# delay), and kept as 48 kHz mono samples under /data/var/cache.
#
# The player (this file run as a script) writes the loop to the speaker
# through alsa, 50 ms at a time, and follows the file CTL: the volume to
# play at, rewritten by play() as a sign of life. A file that is two seconds
# old means the game is gone (paused, left, crashed): the player fades out
# and ends, which also frees the speaker for the Sound page.
import os
import sys
import time

import micropython

RATE = 48000
CTL = "/run/soundtrack.ctl"       # the volume asked for; its age is the game's pulse
ALIVE = "/run/soundtrack.alive"   # touched by the player while it runs
LOG = "/run/soundtrack.log"
VOL = "/data/var/soundtrack.vol"
VERSION = 1                       # of the music: a new number renders it anew

S16 = 7826                        # a sixteenth note in samples: 92 beats a minute
BAR = 16 * S16
N = 8 * BAR                       # the loop
CHUNK = 2400                      # 50 ms


# --- the synthesizer ---------------------------------------------------------
# Everything adds into buses of N 32-bit samples that wrap around, so a
# note's tail past the end of the loop sounds at its beginning. ptr32 reads
# 32 bits without sign: (v ^ 0x80000000) - 0x80000000 gives the sign back.

@micropython.viper
def voice(out, n: int, start: int, length: int, inc: int, det: int, wave: int, amp: int,
          attack: int, release: int, dk: int, cut: int, cutenv: int, vib: int):
    """One note: two oscillators `det` apart (wave 0 saws, 1 triangles)
    through a one-pole low-pass at `cut` (plus `cutenv` with the envelope),
    with a linear attack and release and, if dk, a decay between them (a
    pluck). vib: vibrato depth. inc: frequency * 2^32 / RATE; amp in 4096ths."""
    o = ptr32(out)
    ph1 = 0
    ph2 = 0x55555555
    lfo = 0
    y = 0
    e = 0                     # the envelope, Q20
    total = length + release
    a_step = (1 << 20) // attack
    r_step = 0
    idx = start % n
    i = 0
    while i < total:
        f = inc
        if vib:
            lfo = (lfo + 520000) & 0xFFFFFFFF      # 5.8 Hz
            t = lfo >> 16
            if t >= 32768:
                t = 65535 - t
            f = inc + (((inc >> 10) * vib * (t - 16384)) >> 14)
        ph1 = (ph1 + f) & 0xFFFFFFFF
        ph2 = (ph2 + f + det) & 0xFFFFFFFF
        a = ph1 >> 16
        b = ph2 >> 16
        if wave == 1:
            if a >= 32768:
                a = 65535 - a
            if b >= 32768:
                b = 65535 - b
            s = (a + b) * 2 - 65536
        else:
            s = a + b - 65536
        if i < attack:
            e += a_step
        elif i >= length:
            if i == length:
                r_step = e // release + 1
            e -= r_step
            if e < 0:
                e = 0
        elif dk and (i & 15) == 0:
            e -= e >> dk
        g = e >> 8            # Q12
        c = cut + ((cutenv * g) >> 12)
        y += ((s - y) * c) >> 12
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((y * g) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1


@micropython.viper
def kick(out, n: int, start: int, amp: int):
    """A kick drum: a sine falling from 300 to 80 Hz, dying away."""
    o = ptr32(out)
    inc = 26800000
    ph = 0
    e = 1 << 20
    idx = start % n
    i = 0
    while i < 12000:
        inc -= (inc - 7160000) >> 10
        ph = (ph + inc) & 0xFFFFFFFF
        x = (ph >> 16) - 32768
        ax = x
        if ax < 0:
            ax = 0 - ax
        s = (x * (32768 - ax)) >> 13      # a parabola for a sine
        if (i & 15) == 0:
            e -= e >> 7
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((s * (e >> 8)) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1


@micropython.viper
def noise(out, n: int, start: int, length: int, amp: int, dk: int, hp: int, seed: int) -> int:
    """A burst of noise dying away: a snare (hp 0, the top tamed) or a hi-hat
    (hp 1, only the top). Returns the generator's state for the next call."""
    o = ptr32(out)
    e = 1 << 20
    lp = 0
    idx = start % n
    i = 0
    while i < length:
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        s = (seed >> 16) - 32768
        if hp:
            lp += (s - lp) >> 2
            s = s - lp
        else:
            lp += (s - lp) >> 1
            s = lp
        if (i & 15) == 0:
            e -= e >> dk
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((s * (e >> 8)) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1
    return seed


@micropython.viper
def echo(dry, wet, n: int, delay: int, fb: int):
    """wet = the echoes of dry: each `delay` samples after the last and `fb`
    (4096ths) as loud. One pass takes the echoes that come round the end of
    the loop from the pass before, so three passes settle it."""
    d = ptr32(dry)
    w = ptr32(wet)
    j = n - delay
    i = 0
    while i < n:
        a = d[j]
        a = (a ^ 0x80000000) - 0x80000000
        b = w[j]
        b = (b ^ 0x80000000) - 0x80000000
        w[i] = ((a + b) * fb) >> 12
        j += 1
        if j >= n:
            j = 0
        i += 1


@micropython.viper
def add(dst, src, n: int, gain: int) -> int:
    """dst += src * gain / 4096; returns dst's peak."""
    d = ptr32(dst)
    s = ptr32(src)
    peak = 0
    i = 0
    while i < n:
        a = d[i]
        a = (a ^ 0x80000000) - 0x80000000
        b = s[i]
        b = (b ^ 0x80000000) - 0x80000000
        a += (b * gain) >> 12
        d[i] = a
        if a < 0:
            a = 0 - a
        if a > peak:
            peak = a
        i += 1
    return peak


@micropython.viper
def to_s16(src, dst, n: int, gain: int):
    """dst (16 bit) = src * gain / 65536, the loudest peaks rounded off."""
    s = ptr32(src)
    d = ptr16(dst)
    i = 0
    while i < n:
        v = s[i]
        v = (((v ^ 0x80000000) - 0x80000000) * gain) >> 16
        if v > 24000:
            v = 24000 + ((v - 24000) >> 2)
            if v > 32767:
                v = 32767
        elif v < -24000:
            v = -24000 + ((v + 24000) >> 2)
            if v < -32767:
                v = -32767
        d[i] = v
        i += 1


# --- the music ---------------------------------------------------------------

def _inc(midi):
    return int(440.0 * 2 ** ((midi - 69) / 12) * 4294967296 / RATE)


# Two bars each: Dm9, Bbmaj7, Fmaj7, Cadd9. The pad's notes, and the bass's.
CHORDS = (((62, 65, 69, 76), 50), ((58, 62, 65, 69), 46), ((65, 69, 72, 76), 41), ((60, 64, 67, 74), 48))
BASS = (0, 0, 12, 0, 0, 0, 12, 0, 0, 0, 12, 0, 0, 12, 0, 12)      # sixteenths: octave jumps
ARP = (0, 1, 2, 3, 2, 1, 2, 3)                                     # eighths: chord notes, an octave up
# The lead: (note, sixteenth it starts on, sixteenths long)
LEAD = ((81, 0, 6), (79, 6, 2), (77, 8, 8), (76, 24, 8),
        (74, 32, 6), (77, 38, 2), (81, 40, 12), (79, 56, 4), (77, 60, 4),
        (84, 64, 6), (81, 70, 2), (79, 72, 8), (76, 88, 8),
        (74, 96, 6), (76, 102, 2), (79, 104, 10), (76, 116, 4), (74, 120, 6))


def render(progress=None):
    """The loop as a bytearray of N 16-bit samples."""
    def tell():
        if progress:
            progress()

    master = bytearray(4 * N)           # 32-bit samples
    fx = bytearray(4 * N)               # what goes through the echo
    for ci, (notes, root) in enumerate(CHORDS):
        t0 = ci * 2 * BAR
        for m in notes:
            # the pad: slow in, held for two bars, out under the next chord
            inc = _inc(m)
            voice(master, N, t0, 2 * BAR - 12000, inc, inc >> 8, 0, 620, 20000, 30000, 0, 420, 260, 0)
        tell()
        for k in range(32):
            # the bass: a pluck on every sixteenth, its filter closing as it dies
            inc = _inc(root + BASS[k % 16])
            voice(master, N, t0 + k * S16, 5200, inc, inc >> 9, 0, 1500, 150, 1800, 8, 180, 1300, 0)
        for k in range(16):
            # the arpeggio, on the eighths
            inc = _inc(notes[ARP[k % 8]] + 12)
            voice(fx, N, t0 + k * 2 * S16, 5000, inc, inc >> 8, 0, 520, 100, 9000, 9, 500, 2600, 0)
        tell()
    for m, at, ln in LEAD:
        inc = _inc(m)
        voice(fx, N, at * S16, ln * S16 - 2000, inc, inc >> 9, 1, 1250, 2500, 10000, 0, 2200, 0, 5)
    tell()
    seed = 0x1234ABCD
    for bar in range(8):
        t0 = bar * BAR
        for k in (0, 8):
            kick(master, N, t0 + k * S16, 3000)
        if bar % 2:
            kick(master, N, t0 + 14 * S16, 2000)
        for k in (4, 12):
            # the snare: noise with a body under it
            seed = noise(master, N, t0 + k * S16, 9000, 1300, 9, 0, seed)
            voice(master, N, t0 + k * S16, 700, _inc(55), 0, 1, 900, 30, 2200, 0, 3000, 0, 0)
        for k in range(0, 16, 2):
            seed = noise(master, N, t0 + k * S16, 1600, 800 if k % 4 else 450, 6, 1, seed)
    tell()
    wet = bytearray(4 * N)
    for _ in range(3):
        echo(fx, wet, N, 3 * S16, 1750)     # a dotted eighth later, 0.43 as loud
    tell()
    add(master, fx, N, 4096)
    peak = add(master, wet, N, 2700)
    fx = wet = None
    out = bytearray(2 * N)
    to_s16(master, out, N, 26000 * 65536 // max(1, peak))
    return out


# --- for the game ------------------------------------------------------------

def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def _age(path):
    """Seconds since a file was written, or None."""
    try:
        return time.time() - os.stat(path)[8]
    except OSError:
        return None


_vol = None
_spawned = -1e9


def volume():
    global _vol
    if _vol is None:
        try:
            _vol = min(1.0, max(0.0, float(_read(VOL))))
        except (TypeError, ValueError):
            _vol = 0.5
    return _vol


def set_volume(v):
    global _vol
    _vol = min(1.0, max(0.0, v))
    try:
        with open(VOL, "w") as f:
            f.write("%.2f\n" % _vol)
    except OSError:
        pass
    return _vol


def playing():
    """A player process is alive."""
    a = _age(ALIVE)
    return a is not None and a < 3


def play():
    """Start the music, or keep it going (call at least every two seconds)."""
    global _spawned
    with open(CTL, "w") as f:
        f.write("%.2f\n" % volume())
    now = time.time()
    if volume() <= 0 or playing() or now - _spawned < 2:
        return
    _spawned = now
    script = __file__
    if not script.startswith("/"):
        for d in sys.path:
            try:
                os.stat((d or ".") + "/soundtrack.py")
                script = (d or ".") + "/soundtrack.py"
                break
            except OSError:
                pass
    os.system("setsid micropython -X heapsize=24M %s run >>%s 2>&1 </dev/null &" % (script, LOG))


def stop():
    """Fade the music out."""
    try:
        os.remove(CTL)
    except OSError:
        pass


# --- the player --------------------------------------------------------------

def _touch(path):
    with open(path, "w") as f:
        f.write("%d\n" % time.time())


def _cache():
    d = "/data/var/cache" if (_read("/run/storage.state") or "").strip() == "ready" else "/run"
    try:
        os.mkdir(d)
    except OSError:
        pass
    return "%s/soundtrack-neon-%d.s16" % (d, VERSION)


def _loop():
    path = _cache()
    try:
        if os.stat(path)[6] == 2 * N:
            with open(path, "rb") as f:
                buf = bytearray(2 * N)
                f.readinto(buf)
                return buf
    except OSError:
        pass
    t0 = time.ticks_ms()
    buf = render(lambda: _touch(ALIVE))
    print("soundtrack: rendered in %d ms" % time.ticks_diff(time.ticks_ms(), t0))
    try:
        with open(path + ".part", "wb") as f:
            f.write(buf)
        os.rename(path + ".part", path)
    except OSError as e:
        print("soundtrack: not cached:", e)
    return buf


def _run():
    import alsa
    a = _age(ALIVE)
    if a is not None and a < 2:
        return 0                      # another player is at it
    _touch(ALIVE)
    mv = memoryview(_loop())
    pcm = None
    gain = 0.0
    pos = 0
    mark = 0
    while True:
        a = _age(CTL)
        want = 0.0
        if a is not None and a < 2.5:
            try:
                want = float(_read(CTL))
            except (TypeError, ValueError):
                pass
        if want <= 0 and gain <= 0:
            break
        # 0.4 s from silence to full and back
        gain = min(want, gain + 0.12) if want > gain else max(want, gain - 0.12)
        if pcm is None:
            try:
                pcm = alsa.PCM("/dev/snd/pcmC0D0p", rate=RATE, channels=2)
            except OSError:
                time.sleep_ms(200)    # the speaker is somebody else's for now
                gain = 0.0
                continue
        end = min(N, pos + CHUNK)
        pcm.write_mono(mv[2 * pos:2 * end], gain)
        pos = 0 if end >= N else end
        now = int(time.time())
        if now != mark:
            mark = now
            _touch(ALIVE)
    if pcm is not None:
        pcm.close()
    try:
        os.remove(ALIVE)
    except OSError:
        pass
    return 0


if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "run":
    sys.exit(_run())
