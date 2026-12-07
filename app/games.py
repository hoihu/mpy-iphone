# The arcade page (Page 4): a menu of three games with live previews, and the
# frame loop, pause and game-over screens around whichever game runs.
#
#   NEBULA STRIKE  sci-fi shooter    (game_nebula.py)
#   PRISM BREAK    neon breakout     (game_prism.py)
#   NEON DRIVE     synthwave racer   (game_neon.py)
#
# While a game runs, main.py hands every touch to this page (no page swipes)
# and shows frames through present(), which applies the screen shake. The
# pause button (top right) leads back to the menu.
import math
import time

import gamekit
from gamekit import W, H, clamp, mix, scale, neon_text, text_center, uniform

import game_nebula
import game_prism
import game_neon

GAMES = (game_nebula, game_prism, game_neon)

BG0, BG1 = 0x05030F, 0x120626
FG = 0xF0F4FA
DIM = 0x8A84A8

CARD_X, CARD_W = 32, W - 64
CARD_Y0, CARD_H, CARD_GAP = 214, 318, 22
PREV_H = 196
PAUSE = (W - 62, 62, 40)    # pause button: centre and radius


class Kit:
    def __init__(self):
        self.touch = gamekit.Touch()
        self.buzz = gamekit.Buzz()
        self.shake = gamekit.Shake()


class ArcadeScreen:
    def __init__(self, fb):
        self.fb = fb
        self.kit = Kit()
        self.best = gamekit.Best()
        self.mode = "menu"          # menu, play, pause, over
        self.game = None
        self.idx = 0
        self.t = 0.0
        self.last = time.ticks_ms()
        self.new_best = False
        self.loading = None         # game index being started
        self.screen = None          # set by main.py: shows the loading frame
        self.stars = [[uniform(0, W), uniform(0, H), uniform(10, 60)] for _ in range(70)]
        self.buttons = []
        self.cards = [(CARD_X, CARD_Y0 + i * (CARD_H + CARD_GAP), CARD_W, CARD_H) for i in range(len(GAMES))]

    # -------------------------------------------------------------- control
    @property
    def capturing(self):
        """True while touches belong to the game, not to page swipes."""
        return self.mode != "menu"

    @property
    def active(self):
        return self.mode == "play"

    def set_touch(self, down, x, y):
        self.kit.touch.update(down, x, y)

    def start(self, i):
        self.idx = i
        mod = GAMES[i]
        # the first start renders the game's art: show a frame that says so
        self.loading = i
        self.draw_loading()
        if self.screen is not None:
            self.screen.blit(self.fb, 0, 0)
            self.screen.show()
        self.game = mod.Game(self.fb, self.kit)
        self.loading = None
        self.mode = "play"
        self.new_best = False
        self.kit.touch = gamekit.Touch()
        self.kit.shake = gamekit.Shake()
        self.last = time.ticks_ms()

    def leave(self):
        """The page is left or the display goes off: pause a running game."""
        if self.mode == "play":
            self.mode = "pause"
        self.kit.buzz.stop()

    def to_menu(self):
        self.mode = "menu"
        self.game = None
        self.kit.buzz.stop()
        self.kit.shake = gamekit.Shake()

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        if self.mode == "menu":
            for i, (cx, cy, cw, ch) in enumerate(self.cards):
                if cx <= x <= cx + cw and cy <= y <= cy + ch:
                    self.start(i)
                    return
        elif self.mode == "play":
            px, py, r = PAUSE
            if (x - px) ** 2 + (y - py) ** 2 <= (r + 26) ** 2:
                self.mode = "pause"
                self.kit.buzz.stop()
        else:
            for bx, by, bw, bh, act in self.buttons:
                if bx <= x <= bx + bw and by <= y <= by + bh:
                    if act == "resume":
                        self.mode = "play"
                        self.last = time.ticks_ms()
                    elif act == "retry":
                        self.start(self.idx)
                    else:
                        self.to_menu()
                    return

    # ---------------------------------------------------------------- frame
    def tick(self):
        now = time.ticks_ms()
        dt = clamp(time.ticks_diff(now, self.last) / 1000.0, 0.0, 0.05)
        self.last = now
        self.t += dt
        kit = self.kit
        kit.buzz.tick()
        if self.mode == "menu":
            self.draw_menu(dt)
            return
        g = self.game
        if self.mode == "play":
            kit.touch.frame()
            g.step(dt, kit.touch)
            kit.shake.tick(dt)
            g.draw()
            self.draw_pause_button()
            if g.over:
                self.mode = "over"
                if hasattr(g, "banner"):
                    g.banner = 0.0
                self.new_best = self.best.submit(GAMES[self.idx].NAME, g.score)
                kit.buzz.stop()
        else:
            kit.shake = gamekit.Shake()
            g.draw()
            if self.mode == "pause":
                if hasattr(g, "banner"):
                    g.banner = 0.0
                self.draw_pause()
            else:
                self.draw_over()

    def present(self, screen):
        """Show the page buffer on the screen, shaken while a game shakes."""
        s = self.kit.shake
        if self.mode == "play" and (s.x or s.y):
            screen.fill(0)
            screen.blit(self.fb, s.x, s.y)
        else:
            screen.blit(self.fb, 0, 0)

    # ----------------------------------------------------------------- menu
    def draw_menu(self, dt):
        fb = self.fb
        t = self.t
        fb.gradient(0, 0, W, H, BG0, BG1)
        fb.glow(W // 2, 120, 330, 0x3A0A50, 130)
        for s in self.stars:
            s[1] += s[2] * dt
            if s[1] > H:
                s[1] = 0
                s[0] = uniform(0, W)
            b = int(60 + s[2] * 2)
            fb.rect(int(s[0]), int(s[1]), 2, 2, (b << 16) | (b << 8) | min(255, b + 50))
        # title, its colour drifting through the three games' accents
        k = (math.sin(t * 0.8) + 1) / 2
        col = mix(0xFF2B8A, 0x22E1FF, k)
        neon_text(fb, "ARCADE", 64, col, 11)
        text_center(fb, "THREE GAMES - ONE FINGER", 168, DIM, 2)
        for i, mod in enumerate(GAMES):
            self.draw_card(fb, i, mod, t)

    def draw_card(self, fb, i, mod, t):
        x, y, w, h = self.cards[i]
        acc = mod.ACCENT
        pulse = 0.5 + 0.5 * math.sin(t * 2 + i * 2.1)
        fb.glow(x + w // 2, y + h // 2, int(w * 0.42), scale(acc, 0.3), int(60 + 50 * pulse))
        fb.rrect(x, y, w, h, 30, mix(acc, 0x000000, 0.55))
        fb.rrect(x + 3, y + 3, w - 6, h - 6, 27, 0x0C0A1C)
        # live preview, inset
        px, py, pw, ph = x + 14, y + 14, w - 28, PREV_H
        mod.preview(fb, px, py, pw, ph, t + i * 1.7)
        fb.frame(px, py, pw, ph, scale(acc, 0.6), 2)
        # name, tagline, best score, play pill
        fb.text(mod.NAME, x + 26, y + PREV_H + 34, FG, 4)
        fb.text(mod.TAG.upper(), x + 28, y + PREV_H + 78, scale(acc, 0.9), 2)
        best = self.best.get(mod.NAME)
        if best:
            fb.text("BEST %d" % best, x + 28, y + PREV_H + 102, DIM, 2)
        bx, by = x + w - 150, y + PREV_H + 40
        fb.rrect(bx, by, 124, 58, 29, acc)
        fb.rrect(bx + 3, by + 3, 118, 52, 26, mix(acc, 0x000000, 0.25))
        fb.tri(bx + 50, by + 15, bx + 50, by + 43, bx + 76, by + 29, FG)

    # ------------------------------------------------------------- overlays
    def draw_pause_button(self):
        fb = self.fb
        x, y, r = PAUSE
        fb.disc(x, y, r, 0x000000, 120)
        fb.ring(x, y, r, 3, 0xFFFFFF, 140)
        fb.rect(x - 12, y - 14, 8, 28, 0xFFFFFF)
        fb.rect(x + 4, y - 14, 8, 28, 0xFFFFFF)

    def button(self, label, y, color, act):
        fb = self.fb
        bw, bh = 420, 104
        bx = (W - bw) // 2
        fb.rrect(bx, y, bw, bh, 52, color)
        fb.rrect(bx + 4, y + 4, bw - 8, bh - 8, 48, mix(color, 0x000000, 0.6))
        text_center(fb, label, y + 36, FG, 4)
        self.buttons.append((bx, y, bw, bh, act))

    def draw_pause(self):
        fb = self.fb
        fb.blend(0, 0, W, H, 0x05030F, 175)
        acc = GAMES[self.idx].ACCENT
        neon_text(fb, "PAUSED", 430, acc, 9)
        text_center(fb, "SCORE %d" % self.game.score, 540, DIM, 3)
        self.buttons = []
        self.button("RESUME", 660, acc, "resume")
        self.button("QUIT", 800, 0x5A5470, "menu")

    def draw_over(self):
        fb = self.fb
        fb.blend(0, 0, W, H, 0x05030F, 190)
        mod = GAMES[self.idx]
        neon_text(fb, "GAME OVER", 330, 0xFF2B5A, 8)
        text_center(fb, mod.NAME, 430, DIM, 3)
        neon_text(fb, "%d" % self.game.score, 500, FG, 8, glow=False)
        if self.new_best:
            k = 0.6 + 0.4 * math.sin(self.t * 6)
            neon_text(fb, "NEW BEST!", 600, scale(0xFFD23F, k), 5)
        else:
            text_center(fb, "BEST %d" % self.best.get(mod.NAME), 610, DIM, 3)
        self.buttons = []
        self.button("PLAY AGAIN", 720, mod.ACCENT, "retry")
        self.button("MENU", 860, 0x5A5470, "menu")

    def draw_loading(self):
        fb = self.fb
        mod = GAMES[self.loading]
        fb.gradient(0, 0, W, H, BG0, BG1)
        neon_text(fb, mod.NAME, H // 2 - 60, mod.ACCENT, 5)
        text_center(fb, "LOADING", H // 2 + 20, DIM, 3)
