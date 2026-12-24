# The arcade's sound: the loops and the effects of music.py, mixed and played
# by a process of its own, so that a game's frames never wait for the sound
# and the sound never stutters with them.
#
#   import soundtrack
#   soundtrack.play("neon")       # start the music, or keep it going: call this
#                                 # at least every two seconds while it should play
#   soundtrack.play("boss")       # another track: the one playing fades into it
#   soundtrack.fx("chime", 0.6, 7)        # an effect now: how loud (0..1), and
#                                         # how many semitones above its own pitch
#   soundtrack.loop(1, "engine", 0.3, 5)  # a sound that goes on, in slot 1..3:
#                                         # say it again (at least every 0.4 s)
#                                         # to keep it, to move its pitch and
#                                         # loudness; loudness 0 ends it
#   soundtrack.stop()             # fade out; the player process ends
#   soundtrack.volume()           # 0.0 .. 1.0 in steps of 0.1 (3 dB each; 0 is
#   soundtrack.set_volume(0.7)    # off), kept on /data
#
# Effects sound only while the music plays: they are the player's too.
#
# The player (this file run as a script) renders the track, those that go
# with it and the game's effects (music.TRACKS, music.KITS); the tracks are
# kept as 48 kHz mono samples under /data/var/cache. It writes to the
# speaker through alsa, 10 ms at a time, and follows two files:
#   CTL  the volume and the track to play, rewritten by play() as a sign of
#        life. Two seconds old, it means the game is gone (paused, left,
#        crashed): the player fades out and ends, which also frees the
#        speaker for the Sound page.
#   FXF  the effects asked for, four bytes each, appended by fx() and loop()
#        and read as they come: an effect is heard some 50 ms after its call.
#
# Two tracks of the same length are in step (the shooter's and its bosses'):
# the player fades from one into the other at the same place in the loop.
# Otherwise the one fades out before the other starts: the breakout's
# levels each have their own ("prism.heart"), loaded as its level begins;
# the game's effects stay.
import os
import sys
import time

RATE = 48000
CTL = "/run/soundtrack.ctl"       # "volume track"; its age is the game's pulse
FXF = "/run/soundtrack.fx"        # effects: (sound, loudness, pitch, slot) each
ALIVE = "/run/soundtrack.alive"   # touched by the player while it runs
LOG = "/run/soundtrack.log"
LEVEL = "/data/var/soundtrack.level"
OLD_VOL = "/data/var/soundtrack.vol"      # before the steps were 3 dB: a factor
CHUNK = 480                       # 10 ms
POLL = 10                         # chunks between looks at CTL
XFADE = 40                        # chunks from one track into the next
RAMP = 100                        # the volume's way per chunk (4096ths): 0.4 s for all of it
VOICES = 12                       # effects at a time
SLOTS = 3                         # ... and sounds that go on
# The effects, by number (music.SOUNDS makes them)
FX = ("bip", "chime", "tink", "pad", "wall", "pip", "boom", "power", "lost", "clear",
      "pew", "hit", "pop", "blast", "kaboom", "hurt", "nova", "missile", "alarm", "warp",
      "crash", "bump", "gate", "whoosh", "thunder", "engine", "skid", "siren",
      "tick", "paper", "cloth", "slide", "hop", "land", "step", "splash", "click", "bow", "thunk", "spikes",
      "swing", "chop", "pyr_flame", "rumble", "roll", "hiss", "skitter", "bite", "squish", "ouch", "dead", "gem", "eye", "won", "crackle", "pyr_coin",
      "glass", "marimba", "pluck", "vibe", "musicbox", "blip", "drop", "crack", "zap", "bumper",
      "coin", "gems", "portal", "shield", "bad", "shatter", "oneup",
      "comm", "charge", "beam", "flame", "dive", "arm", "rock", "shot", "roar", "shieldup", "sos",
      "rescue", "launch", "mult", "fanfare",
      "plop", "chomp", "spit", "splat", "hawk", "snip", "caw", "burp", "fire")
_IDS = {}
for _i, _n in enumerate(FX):
    _IDS[_n] = _i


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


_step = None                      # the volume: 0 (off) .. 10
_spawned = -1e9
_on = False                       # the music is asked for: effects go out
_fxf = None
_rec = bytearray(4)
_sent = [None] * (SLOTS + 1)      # per slot: what loop() said last, and when
_sent_at = [0] * (SLOTS + 1)


def _level():
    global _step
    if _step is None:
        try:
            _step = int(_read(LEVEL))
        except (TypeError, ValueError):
            try:
                # the factor it used to be, as the step that is as loud
                import math
                v = float(_read(OLD_VOL))
                _step = int(10.5 + 6.64 * math.log10(v)) if v > 0 else 0
            except (TypeError, ValueError):
                _step = 8
        _step = min(10, max(0, _step))
    return _step


def volume():
    return _level() / 10


def set_volume(v):
    global _step
    _step = min(10, max(0, round(v * 10)))
    try:
        with open(LEVEL, "w") as f:
            f.write("%d\n" % _step)
    except OSError:
        pass
    return _step / 10


def gain():
    """The volume as a factor in 4096ths: 3 dB a step below full."""
    s = _level()
    return int(4096 * 2 ** ((s - 10) / 2)) if s > 0 else 0


def playing():
    """A player process is alive."""
    a = _age(ALIVE)
    return a is not None and a < 3


def play(track="neon"):
    """Start the music, keep it going (call at least every two seconds), or
    change the track."""
    global _spawned, _on
    g = gain()
    with open(CTL, "w") as f:
        f.write("%d %s\n" % (g, track))
    _on = g > 0
    now = time.time()
    if g <= 0 or playing() or now - _spawned < 2:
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
    # ahead of the rest, as far as the system lets it: it has 10 ms at a time
    os.system("setsid sh -c 'renice -n -10 -p $$ >/dev/null 2>&1; exec micropython -X heapsize=40M %s run' "
              ">>%s 2>&1 </dev/null &" % (script, LOG))


def stop():
    """Fade the music out."""
    global _on
    _on = False
    try:
        os.remove(CTL)
    except OSError:
        pass


def _send(i, loud, pitch, slot):
    global _fxf
    r = _rec
    g = int(loud * 255)
    p = 128 + round(pitch * 4)
    r[0] = i
    r[1] = 255 if g > 255 else 0 if g < 0 else g
    r[2] = 255 if p > 255 else 0 if p < 0 else p
    r[3] = slot
    try:
        if _fxf is None:
            _fxf = open(FXF, "ab")
        _fxf.write(r)
    except OSError:
        _fxf = None


def fx(name, loud=1.0, pitch=0.0):
    """Play an effect now: loud 0..1, pitch in semitones from its own (up
    to 32 either way, in quarters)."""
    if _on:
        _send(_IDS[name], loud, pitch, 0)


def loop(slot, name, loud, pitch=0.0):
    """A sound that goes on, in slot 1..SLOTS: call this every frame with
    what it should be like now (it is passed on when that changes, and a
    few times a second anyway). Without news for 0.6 s, or at loud 0, the
    sound fades."""
    if not _on:
        return
    key = _IDS[name] << 16
    g = int(loud * 255)
    if g > 0:
        key |= (min(255, g) << 8) | min(255, max(0, 128 + round(pitch * 4)))
    now = time.ticks_ms()
    if key != _sent[slot] or time.ticks_diff(now, _sent_at[slot]) >= 200:
        _sent[slot] = key
        _sent_at[slot] = now
        _send(_IDS[name], loud, pitch, slot)


# --- the player --------------------------------------------------------------

def _touch(path):
    with open(path, "w") as f:
        f.write("%d\n" % time.time())


def _cache_dir():
    d = "/data/var/cache" if (_read("/run/storage.state") or "").strip() == "ready" else "/run"
    try:
        os.mkdir(d)
    except OSError:
        pass
    return d


def _track(music, name):
    """A track's samples: from the cache, or rendered and kept there."""
    n = music.length(name)
    d = _cache_dir()
    stem = "soundtrack-%s-" % name
    path = "%s/%s%d.s16" % (d, stem, music.TRACKS[name][3])
    try:
        if os.stat(path)[6] == 2 * n:
            with open(path, "rb") as f:
                buf = bytearray(2 * n)
                f.readinto(buf)
                return buf
    except OSError:
        pass
    t0 = time.ticks_ms()
    buf = music.render(name, lambda: _touch(ALIVE))
    print("soundtrack: %s rendered in %d ms" % (name, time.ticks_diff(time.ticks_ms(), t0)))
    try:
        # in memory (no /data) only one of a game's levels is kept
        level = "soundtrack-%s." % name.split(".")[0] if d == "/run" else stem
        for old in os.listdir(d):
            if old.startswith(stem) or old.startswith(level):
                os.remove(d + "/" + old)      # an earlier version of it
        with open(path + ".part", "wb") as f:
            f.write(buf)
        os.rename(path + ".part", path)
    except OSError as e:
        print("soundtrack: %s not cached: %s" % (name, e))
    return buf


def _wanted():
    """(volume in 4096ths, track) as asked for, (0, None) if nobody asks
    any more, None if the file is just being written."""
    a = _age(CTL)
    if a is None or a >= 2.5:
        return 0, None
    try:
        v, name = _read(CTL).split()
        return int(v), name
    except (AttributeError, ValueError):
        return None


def _run():
    import gc
    import alsa
    import music
    a = _age(ALIVE)
    if a is not None and a < 2:
        return 0                      # another player is at it
    _touch(ALIVE)
    open(FXF, "wb").close()           # what was asked of the last player is stale
    fxf = open(FXF, "rb")
    ev = bytearray(4 * 64)
    mix = bytearray(4 * CHUNK)        # a chunk in the making, 32 bit
    out = bytearray(2 * CHUNK)        # ... and as it leaves
    one = 1.0
    steps = [int(4096 * 2 ** ((p - 128) / 48)) for p in range(256)]    # pitch byte to strike()'s step
    ns = len(FX)
    sounds = [None] * ns              # the effects of the game being played
    slens = [0] * ns
    v_id = [0] * VOICES               # effects sounding: which, where in it (-1: free),
    v_pos = [-1] * VOICES             # its pitch, loudness and when it began
    v_step = [0] * VOICES
    v_gain = [0] * VOICES
    v_at = [0] * VOICES
    l_id = [-1] * SLOTS               # the same for the sounds that go on, with
    l_pos = [0] * SLOTS               # the loudness they are heading for and
    l_step = [0] * SLOTS              # when they were last heard of
    l_gain = [0] * SLOTS
    l_to = [0] * SLOTS
    l_at = [0] * SLOTS
    tracks = {}                       # name: samples, of the tracks loaded
    kit = None                        # the game whose effects are made
    cur = None                        # the one playing
    nxt = None                        # the one fading in over it
    xf = 0                            # ... and how far, in chunks
    pcm = None
    vol = 0                           # the volume now, in 4096ths
    pos = 0
    mark = 0
    tick = 0
    got = 0                           # bytes of FXF read
    want, name = 0, None
    while True:
        if tick % POLL == 0:
            w = _wanted()
            if w is not None:
                want, name = w
            if name not in music.TRACKS:
                want = 0
            now = int(time.time())
            if now != mark:
                mark = now
                _touch(ALIVE)
        tick += 1
        if want <= 0 and vol <= 0:
            break
        to = want
        if want > 0 and nxt is None and name != cur:
            if cur is not None and name in tracks and len(tracks[name]) == len(tracks[cur]):
                nxt = name            # in step: fade across
                xf = 0
            elif vol > 0:
                to = 0                # down first
            else:
                if name not in tracks:
                    tracks = None
                    game = music.kit(name)
                    if game != kit:               # another game: other effects
                        for i in range(ns):
                            sounds[i] = None
                        for i in range(VOICES):
                            v_pos[i] = -1
                        for i in range(SLOTS):
                            l_id[i] = -1
                            l_gain[i] = 0
                    gc.collect()
                    tracks = {}
                    for t in music.TRACKS[name][4]:
                        tracks[t] = memoryview(_track(music, t))
                        _touch(ALIVE)
                        gc.collect()
                    if game != kit:
                        kit = game
                        t0 = time.ticks_ms()
                        for s in music.KITS[game]:
                            i = _IDS[s]
                            sounds[i] = music.sound(s)
                            slens[i] = len(sounds[i]) // 2
                        gc.collect()
                        print("soundtrack: %s, its effects made in %d ms"
                              % (name, time.ticks_diff(time.ticks_ms(), t0)))
                    while fxf.readinto(ev):
                        pass          # asked for meanwhile: too late now
                cur = name
                pos = 0
                continue
        v0 = vol
        vol = min(to, vol + RAMP) if to > vol else max(to, vol - RAMP)
        if pcm is None:
            try:
                pcm = alsa.PCM("/dev/snd/pcmC0D0p", rate=RATE, channels=2, period=256)
            except OSError:
                time.sleep_ms(200)    # the speaker is somebody else's for now
                vol = 0
                continue

        # the music
        buf = tracks[cur]
        n = len(buf) // 2
        if nxt is None:
            music.put(mix, CHUNK, buf, pos, n)
        else:
            music.cross(mix, CHUNK, buf, tracks[nxt], pos, n, xf * 4096 // XFADE, (xf + 1) * 4096 // XFADE)
            xf += 1
            if xf >= XFADE:
                cur = nxt
                nxt = None
        pos = (pos + CHUNK) % n

        # what the game asks for
        k = fxf.readinto(ev)
        got += k
        if got > 200000 and k == 0:
            open(FXF, "wb").close()       # read to its end: start it over
            fxf.seek(0)
            got = 0
        j = 0
        while j + 3 < k:
            i = ev[j]
            g = ev[j + 1] * 16
            st = steps[ev[j + 2]]
            slot = ev[j + 3]
            j += 4
            if i >= ns or sounds[i] is None:
                continue
            if slot == 0:
                # a voice that is free, or else the one longest at it
                v = 0
                for c in range(VOICES):
                    if v_pos[c] < 0:
                        v = c
                        break
                    if v_at[c] < v_at[v]:
                        v = c
                v_id[v] = i
                v_pos[v] = 0
                v_step[v] = st
                v_gain[v] = g
                v_at[v] = tick
            elif slot <= SLOTS:
                slot -= 1
                if l_id[slot] != i:
                    l_id[slot] = i
                    l_pos[slot] = 0
                l_step[slot] = st
                l_to[slot] = g
                l_at[slot] = tick

        # the effects on top
        for v in range(VOICES):
            if v_pos[v] >= 0:
                i = v_id[v]
                v_pos[v] = music.strike(mix, CHUNK, sounds[i], slens[i], v_pos[v], v_step[v], v_gain[v], v_gain[v], 0)
        for v in range(SLOTS):
            i = l_id[v]
            if i >= 0:
                if tick - l_at[v] > 60:
                    l_to[v] = 0       # nothing heard of it for 0.6 s
                g0 = l_gain[v]
                g = l_to[v]
                g = min(g, g0 + 256) if g > g0 else max(g, g0 - 256)
                if g0 or g:
                    l_pos[v] = music.strike(mix, CHUNK, sounds[i], slens[i], l_pos[v], l_step[v], g0, g, 1)
                l_gain[v] = g

        music.master(mix, out, CHUNK, v0, vol)
        pcm.write_mono(out, one)
    if pcm is not None:
        pcm.close()
    try:
        os.remove(ALIVE)
    except OSError:
        pass
    return 0


if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "run":
    sys.exit(_run())
