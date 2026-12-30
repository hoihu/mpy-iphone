# An on-screen keyboard, for the pane that wants one: it draws itself at the
# bottom and says what was typed.
#
#   kb = keyboard.Keyboard(self.fb)
#   kb.draw()                       # the whole of it: kb.y is its upper edge
#   kb.press(x, y)                  # a finger came down: "a", "back", "done",
#                                   # " ", or None beside the keys
#   kb.release()                    # it is up: True if a key looks different now
from ui import W, H, CARD, CARD_HI, FG, DIM, ACCENT, BG_TOP

ROWS = ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm")
KH, GAP = 82, 8             # a row's height, and the gaps between keys
KW = (W - 11 * GAP) // 10
PAD = 14


class Keyboard:
    def __init__(self, fb, done="Done"):
        self.fb = fb
        self.done = done
        self.y = H - (len(ROWS) + 1) * KH - 2 * PAD - 24
        self.down = None
        self.keys = []          # (what it types, x, y, w)
        for r, row in enumerate(ROWS):
            y = self.y + PAD + r * KH
            x = (W - len(row) * (KW + GAP) + GAP) // 2
            if row[0] == "z":
                x -= (KW + GAP) // 2
            for c in row:
                self.keys.append((c, x, y, KW))
                x += KW + GAP
            if row[0] == "z":
                self.keys.append(("back", x, y, W - GAP - x))
        y = self.y + PAD + len(ROWS) * KH
        self.keys.append((" ", GAP + 100, y, 420))
        self.keys.append(("done", GAP + 100 + 420 + GAP, y, W - GAP - (GAP + 100 + 420 + GAP)))

    def _key(self, k):
        what, x, y, w = k
        fb, on = self.fb, self.down == what
        special = what in ("back", "done")
        fb.rrect(x, y, w, KH - GAP, 12, ACCENT if on else CARD if special else CARD_HI)
        text = {"back": "Delete", "done": self.done, " ": "space"}.get(what, what)
        font = "sans" if len(text) > 1 else "sans_lg"
        tw, th = fb.measure(text, font)
        fb.text(text, x + (w - tw) // 2, y + (KH - GAP - th) // 2, BG_TOP if on else DIM if what == " " else FG, 1, None, font)

    def draw(self):
        self.fb.rect(0, self.y, W, H - self.y, 0x0A1222)
        self.fb.rect(0, self.y, W, 2, CARD_HI)
        for k in self.keys:
            self._key(k)

    def press(self, x, y):
        """The key nearest to the finger, if it is on the keyboard at all."""
        if y < self.y:
            return None
        best = min(self.keys, key=lambda k: max(k[1] - x, 0, x - k[1] - k[3]) + 2 * max(k[2] - y, 0, y - k[2] - KH + GAP))
        self.down = best[0]
        self._key(best)
        return best[0]

    def release(self):
        was, self.down = self.down, None
        for k in self.keys:
            if k[0] == was:
                self._key(k)
        return was is not None
