# @TITLE@'s music and sounds (soundtrack.py plays them; how they are made:
# sdk/music.py).
from music import bell, note, voice

CHORDS = ((45, 57, 60, 64), (41, 57, 60, 65), (48, 55, 60, 64), (43, 55, 59, 62))     # Am, F, C, G


def _main(master, fx, n, s16, tell):
    bar = 16 * s16
    for ci, (root, *notes) in enumerate(CHORDS):
        t0 = ci * bar
        for m in notes:                     # the pad
            inc = note(m)
            voice(master, n, t0, bar - 8000, inc, inc >> 8, 0, 700, 9000, 20000, 0, 500, 300, 0)
        for k in range(8):                  # the bass, on the eighths
            inc = note(root + (12 if k % 4 == 3 else 0))
            voice(master, n, t0 + 2 * k * s16, 6000, inc, inc >> 9, 0, 1500, 150, 1800, 8, 200, 1200, 0)
            bell(fx, n, t0 + 2 * k * s16, notes[k % 3] + 24, 700, 9000)
        tell()
    return 3, 1500, 1800                    # the echo


# name: (a sixteenth in samples, bars, the peak to aim for, its version (a new
# number renders it anew), the tracks loaded along with it, its function)
TRACKS = {
    "main": (6000, 4, 22000, 1, ("main",), _main),
}

# name: (samples long, loops, its function): see sdk/music.py for examples
SOUNDS = {
}
