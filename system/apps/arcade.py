# The Arcade app: a menu of the games with live previews, and the frame loop,
# pause and game-over screens around whichever game runs.
#
#   NEBULA STRIKE  sci-fi shooter    (game_nebula.py)
#   PRISM BREAK    neon breakout     (game_prism.py)
#   HIGH ROAD      mountain driving  (game_drive.py)
#   LOST PYRAMID   3D labyrinth      (game_pyramid.py)
#   FRUIT MUNCH    orchard picking   (game_orchard.py)
#
# LOST PYRAMID is a program of its own that draws on the screen by itself
# (`external`): while it plays, this app draws nothing and only talks to it.
#
# While a game runs, the app is fullscreen: every touch is the game's (no
# swipes to other panes), and frames reach the screen through present(),
# which applies the screen shake. The pause button (top right) or Home
# pauses; from there QUIT leads back to the menu and Home out of the app.
# The music plays at the system volume.
APP = {"title": "Arcade", "color": 0xFF2B8A}

import math
import time

import appkit
import fbdev
import gamekit
import soundtrack
from gamekit import W, H, clamp, mix, scale, neon_text, text_center, uniform

import game_nebula
import game_prism
import game_drive
import game_pyramid
import game_orchard

GAMES = (game_nebula, game_prism, game_drive, game_pyramid, game_orchard)

BG0, BG1 = 0x05030F, 0x120626
FG = 0xF0F4FA
DIM = 0x8A84A8

CARD_X, CARD_W = 32, W - 64
CARD_Y0, CARD_GAP = 206, 16
CARD_H = min(318, (H - CARD_Y0 - 14) // len(GAMES) - CARD_GAP)
PREV_H = CARD_H - 122
PAUSE = (W - 62, 62, 40)    # pause button: centre and radius

# Frames cost power: a core that is busy two thirds of the time runs at its
# top clock speed and draws well over a watt. So the menu keeps what never
# changes (the sky and the big soft lights, two thirds of a frame's work) in
# a buffer of its own, stops moving when nobody has touched it for a while,
# and the pause and game-over screens are drawn once.
MENU_MS = 33                # menu frame interval (30 fps)
MENU_IDLE_S = 20            # the menu stands still after this long untouched
PULSE_MS = 150              # game over with a new best: the line pulses,
PULSE_S = 8                 # for this long


class Kit:
    def __init__(self):
        self.touch = gamekit.Touch()
        self.points = {}                # every finger on the glass: {slot: [x, y]}
        self.buzz = gamekit.Buzz()
        self.shake = gamekit.Shake()
        self.fx = soundtrack.fx         # fx(name, loud, pitch): an effect now
        self.loop = soundtrack.loop     # loop(slot, name, loud, pitch): one that goes on


class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.kit = Kit()
        self.best = self.kit.best = gamekit.Best()      # the games may keep more than a score in it
        self.mode = "menu"          # menu, play, pause, over
        self.game = None
        self.idx = 0
        self.t = 0.0
        self.last = time.ticks_ms()
        self.new_best = False
        self.loading = None         # game index being started
        self.screen = ctx.screen    # the real screen: shows the loading frame
        self.stars = [[uniform(0, W), uniform(0, H), uniform(10, 60)] for _ in range(70)]
        self.buttons = []
        self.cards = [(CARD_X, CARD_Y0 + i * (CARD_H + CARD_GAP), CARD_W, CARD_H) for i in range(len(GAMES))]
        self.backdrop = None        # the menu's sky and lights, drawn once
        self.drawn = None           # the mode of the frame in the buffer
        self.final = False          # ... and whether that frame is the last one
        self.over_at = 0            # ticks_ms when the game ended
        self.touched = time.ticks_ms()   # the menu's last sign of life
        self.music_on = None        # the track asked for
        self.music_at = 0           # ticks_ms when it last was

    # ------------------------------------------------------------ the shell
    @property
    def fullscreen(self):
        """True while touches belong to the game, not to swipes between panes."""
        return self.mode != "menu"

    @property
    def steady(self):
        """A running game draws at its own pace: a touch asks for no frame."""
        return self.mode == "play"

    @property
    def keep(self):
        return self.game is not None    # a game in progress is not unloaded

    def open(self):
        self.subscribe("volume", self.on_volume)

    def enter(self):
        self.poke()

    def close(self):
        self.leave()
        if hasattr(self.game, "close"):
            self.game.close()
        if self.backdrop is not None:
            self.backdrop.close()
            self.backdrop = None

    def wait_ms(self):
        every = self.interval()
        return 1000 if every is None else every    # a still screen waits for a touch

    def on_touch(self, touch):
        # all fingers on the glass: the game follows the one that plays
        self.kit.touch.follow(touch.points)
        self.kit.points = touch.points      # ... or all of them, for two thumbs
        self.poke()
        return False

    def on_button(self, name, kind):
        if name == "home" and self.mode == "play":
            if kind == "press":
                self.pause()            # the first Home pauses, the next leaves
                self.kit.buzz.stop()
            return True
        return False

    def on_volume(self, v):
        """The system volume is that of music and effects: ten steps of
        3 dB, 0 is off. A change sounds (the shell shows it)."""
        if round(v * 10) == round(soundtrack.volume() * 10):
            return
        soundtrack.set_volume(v)
        if self.music_on:
            soundtrack.play(self.music_on)
            self.music_at = time.ticks_ms()
            soundtrack.fx("bip", 0.5)

    # -------------------------------------------------------------- control

    @property
    def still(self):
        """True when the next tick() would draw nothing new."""
        if self.mode == "menu":
            return time.ticks_diff(time.ticks_ms(), self.touched) >= MENU_IDLE_S * 1000
        return self.final and self.drawn == self.mode

    @property
    def pulsing(self):
        return (self.mode == "over" and self.new_best
                and time.ticks_diff(time.ticks_ms(), self.over_at) < PULSE_S * 1000)

    def interval(self):
        """Milliseconds from one frame to the next; None while still."""
        if self.still:
            return None
        if self.mode == "play":
            return 25 if self.external else 16
        if self.mode == "menu":
            return MENU_MS
        return PULSE_MS if self.drawn == self.mode else 1

    def poke(self):
        """Somebody is here (a touch, the pane came into view): the menu moves."""
        self.touched = time.ticks_ms()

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

    @property
    def external(self):
        """The game running draws on the screen by itself."""
        return self.mode == "play" and getattr(self.game, "external", False) and not self.game.missing

    def pause(self):
        self.mode = "pause"
        if hasattr(self.game, "pause"):
            self.game.pause()

    def leave(self):
        """The pane is left or the display goes off: pause a running game."""
        if self.mode == "play":
            self.pause()
        self.kit.buzz.stop()
        self.music()

    def to_menu(self):
        self.mode = "menu"
        if getattr(self.game, "external", False):
            self.best.submit(GAMES[self.idx].NAME, self.game.score)    # it has no game-over screen here
        if hasattr(self.game, "close"):
            self.game.close()
        self.game = None
        self.kit.buzz.stop()
        self.kit.shake = gamekit.Shake()
        self.music()

    def music(self):
        """The soundtrack plays while a game is being played, and stops with
        it: paused, over, left. The track is the game module's MUSIC, or
        what the game's music() says at the moment."""
        track = None
        now = time.ticks_ms()
        if self.mode == "play":
            g = self.game
            track = g.music() if hasattr(g, "music") else getattr(GAMES[self.idx], "MUSIC", None)
        elif self.mode == "over" and time.ticks_diff(now, self.over_at) < 1200:
            track = self.music_on         # the last sounds ring out
        if track:
            if track != self.music_on or time.ticks_diff(now, self.music_at) >= 1000:
                self.music_at = now
                soundtrack.play(track)    # and once a second: still here
        elif self.music_on:
            soundtrack.stop()
        self.music_on = track

    def on_tap(self, x, y):
        self.poke()
        if x is None or y is None:
            return
        if self.mode == "menu":
            for i, (cx, cy, cw, ch) in enumerate(self.cards):
                if cx <= x <= cx + cw and cy <= y <= cy + ch:
                    self.start(i)
                    return
        elif self.external:
            return                      # its fingers are its own
        elif self.mode == "play":
            px, py, r = PAUSE
            if (x - px) ** 2 + (y - py) ** 2 <= (r + 26) ** 2:
                self.pause()
                self.kit.buzz.stop()
            elif hasattr(self.game, "tap"):
                self.game.tap(x, y)     # a game that is played by tapping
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
        """Advance and draw one frame. Returns False if the buffer already
        holds what there is to see (see `still`)."""
        now = time.ticks_ms()
        kit = self.kit
        kit.buzz.tick()
        self.music()
        if self.still:
            self.last = now
            return False
        # menu frames are further apart than a game's; let its motion keep up
        dt = clamp(time.ticks_diff(now, self.last) / 1000.0, 0.0, 0.05 if self.mode == "play" else 0.1)
        self.last = now
        self.t += dt
        if self.external:
            self.game.step(dt, kit.touch)
            if self.game.gone:
                self.to_menu()
            return False
        self.drawn = self.mode
        self.final = False
        if self.mode == "menu":
            self.draw_menu(dt)
            return True
        g = self.game
        if self.mode == "play":
            kit.touch.frame()
            g.step(dt, kit.touch)
            kit.shake.tick(dt)
            g.draw()
            self.draw_pause_button()
            if g.over:
                self.mode = "over"
                self.over_at = now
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
            self.final = not self.pulsing
        return True

    def present(self, screen):
        """Show the pane on the screen, shaken while a game shakes."""
        if self.external:
            return
        s = self.kit.shake
        if self.mode == "play" and (s.x or s.y):
            screen.fill(0)
            screen.blit(self.fb, s.x, s.y)
        else:
            screen.blit(self.fb, 0, 0)

    # ----------------------------------------------------------------- menu
    def draw_backdrop(self):
        bg = fbdev.FB(None, W, H)
        bg.gradient(0, 0, W, H, BG0, BG1)
        bg.glow(W // 2, 120, 330, 0x3A0A50, 130)
        # each card's light, which shows around the card and between the cards
        for (x, y, w, h), mod in zip(self.cards, GAMES):
            bg.glow(x + w // 2, y + h // 2, int(w * 0.42), scale(mod.ACCENT, 0.3), 85)
        return bg

    def draw_menu(self, dt):
        fb = self.fb
        t = self.t
        if self.backdrop is None:
            self.backdrop = self.draw_backdrop()
        fb.blit(self.backdrop, 0, 0)
        for s in self.stars:
            s[1] += s[2] * dt
            if s[1] > H:
                s[1] = 0
                s[0] = uniform(0, W)
            b = int(60 + s[2] * 2)
            fb.rect(int(s[0]), int(s[1]), 2, 2, (b << 16) | (b << 8) | min(255, b + 50))
        # title, its colour drifting between two of the games' accents
        k = (math.sin(t * 0.8) + 1) / 2
        col = mix(0xFF2B8A, 0x22E1FF, k)
        neon_text(fb, "ARCADE", 64, col, 11)
        text_center(fb, "%d GAMES IN YOUR POCKET" % len(GAMES), 168, DIM, 2)
        for i, mod in enumerate(GAMES):
            self.draw_card(fb, i, mod, t)

    def draw_card(self, fb, i, mod, t):
        x, y, w, h = self.cards[i]
        acc = mod.ACCENT
        # the card's rim breathes (its light behind is part of the backdrop)
        pulse = 0.5 + 0.5 * math.sin(t * 2 + i * 2.1)
        fb.rrect(x, y, w, h, 30, mix(acc, 0x000000, 0.7 - 0.3 * pulse))
        fb.rrect(x + 3, y + 3, w - 6, h - 6, 27, 0x0C0A1C)
        # live preview, inset
        px, py, pw, ph = x + 14, y + 14, w - 28, PREV_H
        mod.preview(fb, px, py, pw, ph, t + i * 1.7)
        fb.frame(px, py, pw, ph, scale(acc, 0.6), 2)
        # name, tagline, best score, play pill
        fb.text(mod.NAME, x + 26, y + PREV_H + 26, FG, 4)
        fb.text(mod.TAG.upper(), x + 28, y + PREV_H + 68, scale(acc, 0.9), 2)
        best = self.best.get(mod.NAME)
        if best:
            fb.text("BEST %d" % best, x + 28, y + PREV_H + 90, DIM, 2)
        bx, by = x + w - 150, y + PREV_H + 32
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
            k = 0.6 + 0.4 * math.sin(self.t * 6) if self.pulsing else 1.0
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
