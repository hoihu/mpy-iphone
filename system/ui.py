# Shared look of the system panes (home, status shade, launcher) and of the
# shell itself: the palette and a few widgets on top of fbdev.
W, H = 750, 1334
MARGIN = 32
BG_TOP = 0x050914
BG_MID = 0x0A1326
BG_BOT = 0x0D1930
CARD = 0x121B2E
CARD_HI = 0x243454
LINE = 0x1E2A42
FG = 0xF2F6FC
DIM = 0x7D8DA8
MUTED = 0x4A5A78
ACCENT = 0x4FB3FF
GOOD = 0x3DDC84
WARN = 0xFFB020
BAD = 0xFF5A5F


class Label:
    """Anti-aliased text field inside a solid-background rectangle."""

    def __init__(self, fb, x, y, w, h, font, bg, align="left"):
        self.fb, self.x, self.y, self.w, self.h = fb, x, y, w, h
        self.font, self.bg, self.align = font, bg, align
        self.shown = None

    def set(self, text, color=FG):
        """Draw the text; returns True if it differs from what was there."""
        text = str(text)
        if (text, color) == self.shown:
            return False
        self.shown = (text, color)
        if self.bg is not None:
            self.fb.rect(self.x, self.y, self.w, self.h, self.bg)
        if not text:
            return True
        tw, th = self.fb.measure(text, self.font)
        if self.align == "center":
            tx = self.x + (self.w - tw) // 2
        elif self.align == "right":
            tx = self.x + self.w - tw
        else:
            tx = self.x
        ty = self.y + (self.h - th) // 2
        self.fb.text(text, tx, ty, color, 1, None, self.font)
        return True


class PillBar:
    """Rounded horizontal progress bar, 0..1."""

    def __init__(self, fb, x, y, w, h, bg=CARD):
        self.fb, self.x, self.y, self.w, self.h, self.bg = fb, x, y, w, h, bg
        self.shown = None

    def set(self, frac, color):
        filled = 0 if frac is None else int(self.w * min(1.0, max(0.0, frac)))
        if (filled, color) == self.shown:
            return False
        self.shown = (filled, color)
        r = self.h // 2
        self.fb.rect(self.x, self.y, self.w, self.h, self.bg)
        self.fb.rrect(self.x, self.y, self.w, self.h, r, LINE)
        if filled >= self.h:
            self.fb.rrect(self.x, self.y, filled, self.h, r, color)
        elif filled > 0:
            self.fb.rrect(self.x, self.y, self.h, self.h, r, color)
        return True


def rcard(fb, y, h, title, accent=ACCENT):
    """A titled card across the screen; returns its content's x, y, width.
    The title's line has room on the right for a state (see card_state)."""
    x = MARGIN
    w = W - 2 * MARGIN
    fb.rrect(x, y, w, h, 20, CARD_HI)
    fb.rrect(x + 1, y + 1, w - 2, h - 2, 19, CARD)
    fb.rrect(x + 20, y + 16, 6, 20, 3, accent)
    fb.text(title, x + 36, y + 9, DIM, 1, None, "sans")
    return x + 20, y + 46, w - 40


def card_state(fb, y, font="sans", switch=False):
    """The Label at the right end of a card's title line, left of its switch."""
    return Label(fb, W // 2, y + 8, W // 2 - MARGIN - 20 - (Switch.W + 16 if switch else 0), 36, font, CARD, "right")


class Switch:
    """An on/off switch at the right end of a card's title line."""
    W, H = 60, 32

    def __init__(self, fb, y, color=GOOD):
        self.fb, self.x, self.y, self.color = fb, W - MARGIN - 20 - self.W, y + 10, color
        self.on = None

    def set(self, on):
        if on == self.on:
            return
        self.on = on
        fb, x, y, w, h = self.fb, self.x, self.y, self.W, self.H
        fb.rect(x, y, w, h, CARD)
        fb.rrect(x, y, w, h, h // 2, self.color if on else CARD_HI)
        d = h - 8
        fb.rrect(x + w - d - 4 if on else x + 4, y + 4, d, d, d // 2, FG if on else DIM)

    def hit(self, x, y):
        """Whether a tap means it: a finger is wider than the switch."""
        return self.x - 40 <= x and self.y - 14 <= y < self.y + self.H + 24


def text_center(fb, text, y, color, font="sans", x=W // 2):
    tw, _ = fb.measure(text, font)
    fb.text(text, x - tw // 2, y, color, 1, None, font)


def mix(c0, c1, t):
    """The colour t of the way from c0 to c1."""
    r = int(((c0 >> 16) & 255) * (1 - t) + ((c1 >> 16) & 255) * t)
    g = int(((c0 >> 8) & 255) * (1 - t) + ((c1 >> 8) & 255) * t)
    b = int((c0 & 255) * (1 - t) + (c1 & 255) * t)
    return (r << 16) | (g << 8) | b


def icon(fb, x, y, size, color, title, dim=False):
    """An app's icon: a tile in its colour with its initial."""
    r = size * 2 // 9
    edge = mix(color, 0x000000, 0.55 if dim else 0.15)
    body = mix(color, 0x0A1020, 0.86 if dim else 0.68)
    fb.rrect(x, y, size, size, r, edge)
    fb.rrect(x + 3, y + 3, size - 6, size - 6, r - 3, body)
    letter = title[:1].upper()
    font = "sans_lg" if size >= 96 else "sans"
    tw, th = fb.measure(letter, font)
    fb.text(letter, x + (size - tw) // 2, y + (size - th) // 2, MUTED if dim else FG, 1, None, font)
