# MicroPython API for the iPhone 6's three built-in microphones (Cirrus
# CS42L67 codec, capture device of the "iPhone 6 Speaker" sound card).
#
#   import mic
#   m = mic.Mic()                    # opens the capture stream (48 kHz, 16 bit)
#   m.gain(20)                       # analog gain in dB (-6 .. +29.5)
#   bottom, front, back = m.read(250)   # 250 ms: three bytearrays of S16_LE mono
#   m.levels(100)                    # (bottom, front, back) peak 0.0..1.0 over 100 ms
#   m.close()
#
#   mic.record_wav("/data/var/note.wav", seconds=5, which="bottom")
#
# The codec shares the speaker amplifier's 8-slot TDM bus; its stream is all
# eight slots, with the microphones in slots 4 (bottom), 5 (front), 6 (back).
import struct

try:
    import alsa
except ImportError:
    alsa = None

RATE = 48000
BUS_SLOTS = 8
SLOTS = {"bottom": 4, "front": 5, "back": 6}
NAMES = ("bottom", "front", "back")
GAIN_MIN_DB = -6.0
GAIN_MAX_DB = 29.5


def _find():
    """(card index, capture device path) of the microphones, or None."""
    try:
        with open("/proc/asound/pcm") as f:
            lines = f.read().split("\n")
    except OSError:
        return None
    for line in lines:
        if "cs42l67" in line and "capture" in line:
            card, dev = line.split(":")[0].split("-")
            return int(card), "/dev/snd/pcmC%dD%dc" % (int(card), int(dev))
    return None


def available():
    return alsa is not None and _find() is not None


def sample(raw, frame, which="bottom"):
    """One S16 sample of a microphone from a Mic.capture() buffer."""
    return struct.unpack_from("<h", raw, (frame * BUS_SLOTS + SLOTS[which]) * 2)[0]


class Mic:
    def __init__(self, gain_db=None):
        if alsa is None:
            raise OSError("alsa module not available")
        found = _find()
        if found is None:
            raise OSError("no microphone capture device")
        self.card, path = found
        if gain_db is not None:
            self.gain(gain_db)
        self.pcm = alsa.PCM(path, rate=RATE, channels=BUS_SLOTS)
        self._raw = None

    def gain(self, db=None):
        """Read or set the analog gain in dB (0.5 dB steps)."""
        if db is None:
            return alsa.ctl(self.card, "Capture Volume") / 2 + GAIN_MIN_DB
        db = min(GAIN_MAX_DB, max(GAIN_MIN_DB, db))
        alsa.ctl(self.card, "Capture Volume", int(round((db - GAIN_MIN_DB) * 2)))
        return db

    def mute(self, on=True):
        alsa.ctl(self.card, "Capture Switch", 0 if on else 1)

    def capture(self, ms):
        """Record ms milliseconds of the raw 8-slot bus stream. Returns
        (buffer, frames); read a sample with mic.sample(buffer, frame, name)."""
        return self._capture(ms)

    def _capture(self, ms):
        frames = RATE * ms // 1000
        size = frames * BUS_SLOTS * 2
        if self._raw is None or len(self._raw) != size:
            self._raw = bytearray(size)
        got = self.pcm.readinto(self._raw)
        return self._raw, got

    def read(self, ms=100, which=None):
        """Record ms milliseconds. Returns S16_LE mono samples: one bytearray
        for which="bottom"|"front"|"back", else a (bottom, front, back) tuple."""
        raw, got = self._capture(ms)
        names = (which,) if which else NAMES
        out = []
        for name in names:
            slot = SLOTS[name]
            mono = bytearray(got * 2)
            src = slot * 2
            step = BUS_SLOTS * 2
            for i in range(got):
                j = i * step + src
                mono[2 * i] = raw[j]
                mono[2 * i + 1] = raw[j + 1]
            out.append(mono)
        return out[0] if which else tuple(out)

    def levels(self, ms=50):
        """Peak level of each microphone over ms milliseconds, 0.0..1.0."""
        raw, got = self._capture(ms)
        out = []
        for name in NAMES:
            off = SLOTS[name] * 2
            peak = 0
            # every 4th frame is plenty for a level meter
            for i in range(0, got, 4):
                v = struct.unpack_from("<h", raw, i * BUS_SLOTS * 2 + off)[0]
                if v < 0:
                    v = -v
                if v > peak:
                    peak = v
            out.append(peak / 32768)
        return tuple(out)

    def close(self):
        if self.pcm:
            self.pcm.close()
            self.pcm = None


def record_wav(path, seconds=3, which="bottom", gain_db=None):
    """Record one microphone to a 16-bit mono WAV file. Returns bytes written."""
    m = Mic(gain_db)
    try:
        total = int(RATE * seconds)
        data_bytes = total * 2
        with open(path, "wb") as f:
            f.write(b"RIFF" + struct.pack("<I", 36 + data_bytes) + b"WAVEfmt ")
            f.write(struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16))
            f.write(b"data" + struct.pack("<I", data_bytes))
            done = 0
            while done < total:
                ms = min(250, (total - done) * 1000 // RATE)
                if ms <= 0:
                    break
                chunk = m.read(ms, which)
                f.write(chunk)
                done += len(chunk) // 2
        return 44 + done * 2
    finally:
        m.close()
