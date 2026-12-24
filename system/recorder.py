# Background sound recorder: a separate process that writes one microphone to
# a WAV file on internal flash while the UI does something else (or nothing).
#
#   import recorder
#   recorder.start()                 # -> path, /data/var/recordings/rec-<date>-<time>.wav
#   recorder.status()                # {"state": "recording", "seconds": 12.5, "peak": 0.03, "file": ...}
#   recorder.stop()                  # -> final status ("done")
#   recorder.latest()                # newest recording's path, or None
#
# The samples reach the kernel's ring buffer by DMA (SmartIO); the process
# only wakes four times a second to move them to the file, so it costs very
# little CPU. The WAV header is brought up to date every second: a recording
# cut short by a crash or a flat battery is still a valid file.
#
# Only one process can have the microphones: while this runs, mic.Mic() in
# another process fails with EBUSY. The phone does not suspend while a
# recording runs (see shell.py).
import json
import os
import struct
import sys
import time

STATUS = "/run/recorder.json"
STOP = "/run/recorder.stop"
LOG = "/run/recorder.log"
DIR = "/data/var/recordings"
DIR_RAM = "/run/recordings"   # when /data is not mounted; lost on reboot
RATE = 48000
CHUNK_MS = 250
MAX_S = 3600


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def status():
    """The recorder's last report, or None if it never ran."""
    try:
        return json.loads(_read(STATUS) or "")
    except ValueError:
        return None


def running():
    """True while a recorder process is alive and recording."""
    s = status()
    # the process reports at least once a second; older means it died
    return bool(s and s.get("state") == "recording" and time.time() - s.get("updated", 0) < 3)


def _dir():
    d = DIR if (_read("/run/storage.state") or "").strip() == "ready" else DIR_RAM
    path = ""
    for part in d.split("/")[1:]:
        path += "/" + part
        try:
            os.mkdir(path)
        except OSError:
            pass
    return d


def recordings():
    """Paths of all recordings, oldest first."""
    out = []
    for d in (DIR, DIR_RAM):
        try:
            out += [d + "/" + n for n in os.listdir(d) if n.endswith(".wav")]
        except OSError:
            pass
    out.sort(key=lambda p: p.rsplit("/", 1)[1])
    return out


def latest():
    r = recordings()
    return r[-1] if r else None


def start(path=None, which="bottom", max_s=MAX_S):
    """Start recording in the background. Returns the file's path."""
    if running():
        return status()["file"]
    if path is None:
        t = time.localtime()
        path = "%s/rec-%04d%02d%02d-%02d%02d%02d.wav" % ((_dir(),) + tuple(t[:6]))
    for p in (STOP, STATUS):
        try:
            os.remove(p)
        except OSError:
            pass
    # Report at once, so running() holds while the process starts up. If it
    # never does, the report goes stale and running() turns false.
    _report("recording", path, 0, 0, which)
    script = __file__
    if not script.startswith("/"):
        for d in sys.path:
            try:
                os.stat((d or ".") + "/recorder.py")
                script = (d or ".") + "/recorder.py"
                break
            except OSError:
                pass
    os.system("setsid micropython -X heapsize=2M %s run %s %s %d >>%s 2>&1 </dev/null &"
              % (script, path, which, max_s, LOG))
    return path


def stop(wait_ms=2000):
    """Stop the recording; returns the final status."""
    if running():
        with open(STOP, "w") as f:
            f.write("stop\n")
        deadline = time.ticks_add(time.ticks_ms(), wait_ms)
        while time.ticks_diff(deadline, time.ticks_ms()) > 0:
            s = status()
            if s and s.get("state") != "recording":
                break
            time.sleep_ms(50)
    return status()


def wav_header(samples):
    data = samples * 2
    return (b"RIFF" + struct.pack("<I", 36 + data) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16)
            + b"data" + struct.pack("<I", data))


def _report(state, path, samples, peak, which, error=None):
    out = {"state": state, "file": path, "seconds": samples / RATE,
           "peak": peak / 32768, "which": which, "updated": time.time()}
    if error:
        out["error"] = error
    with open(STATUS + ".tmp", "w") as f:
        json.dump(out, f)
    os.rename(STATUS + ".tmp", STATUS)


def _run(path, which, max_s):
    import alsa
    import mic

    try:
        m = mic.Mic()
    except OSError as e:
        _report("error", path, 0, 0, which, "microphones: %s" % e)
        return 1
    slot = mic.SLOTS[which]
    mono = bytearray(RATE * CHUNK_MS // 1000 * 2)
    view = memoryview(mono)
    total = 0
    peak = 0        # of the whole recording
    chunks = 0
    state = "done"
    error = None
    try:
        with open(path, "wb") as f:
            f.write(wav_header(0))
            _report("recording", path, 0, 0, which)
            while total < max_s * RATE:
                raw, got = m.capture(CHUNK_MS)
                n = alsa.channel(raw, mic.BUS_SLOTS, slot, mono, got)
                f.write(view[:n * 2])
                total += n
                # every 16th sample is plenty for a level
                for i in range(0, n * 2, 32):
                    v = mono[i] | (mono[i + 1] << 8)
                    if v & 0x8000:
                        v = 65536 - v
                    if v > peak:
                        peak = v
                chunks += 1
                if chunks % 4 == 0:
                    f.seek(0)
                    f.write(wav_header(total))
                    f.seek(0, 2)
                    f.flush()
                    _report("recording", path, total, peak, which)
                try:
                    os.stat(STOP)
                    break
                except OSError:
                    pass
            f.seek(0)
            f.write(wav_header(total))
    except OSError as e:
        state = "error"
        error = str(e)
    m.close()
    try:
        os.remove(STOP)
    except OSError:
        pass
    _report(state, path, total, peak, which, error)
    return 0 if state == "done" else 1


if __name__ == "__main__" and len(sys.argv) >= 3 and sys.argv[1] == "run":
    sys.exit(_run(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "bottom",
                  int(sys.argv[4]) if len(sys.argv) > 4 else MAX_S))
