# The Arcade app: a menu of the installed games with live previews, and the
# frame loop, pause and game-over screens around whichever game runs.
#
# The games are packages (packages.py, kind "game"): what is in /data/apps is
# in the menu. docs/games.md says what a game has to have. One that fails, in
# its preview or in play, loses its own card and nothing else: the card says
# what happened, and a tap on it tries again.
#
# A game may be a program of its own that draws on the screen by itself
# (`external`): while it plays, this app draws nothing and only talks to it.
#
# While a game runs, the app is fullscreen: every touch is the game's (no
# swipes to other panes), and frames reach the screen through present(),
# which applies the screen shake. The pause button (top right) or Home
# pauses; from there QUIT leads back to the menu and Home out of the app.
# The music plays at the system volume.
APP = {"title": "Arcade", "color": 0xFF2B8A}
ICON = """
tile FF5CA4 A0126E
line 7 FFD0E4 50 64 50 36
box 21 61 58 20 7 FFFFFF
box 38 56 24 8 4 FFFFFF
disc 50 32 14 FFE04A
disc 45.5 27.5 3.6 FFF8D0
disc 68 71 4 E0307F
"""

import gc
import math
import sys
import time

import appkit
import fbdev
import gamekit
import packages
import soundtrack
from gamekit import W, H, clamp, mix, scale, neon_text, text_center, uniform

BG0, BG1 = 0x05030F, 0x120626
FG = 0xF0F4FA
DIM = 0x8A84A8

CARD_X, CARD_W = 32, W - 64
CARD_Y0, CARD_H, CARD_GAP = 206, 296, 18
PREV_W, PREV_H = CARD_W - 28, 174
FOOT = 60                   # below the last card: the page dots
PAUSE = (W - 62, 62, 40)    # pause button: centre and radius

# Frames cost power: a core that is busy two thirds of the time runs at its
# top clock speed and draws well over a watt. So the menu keeps what never
# changes (the sky and the big soft lights, two thirds of a frame's work) in
# a buffer of its own, stops moving when nobody has touched it for a while,
# and the pause and game-over screens are drawn once.
MENU_MS = 33                # menu frame interval (30 fps)
SCROLL_MS = 16              # ... while it scrolls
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
        self.games = []             # the packages, a card each
        self.mods = {}              # name: its module, once loaded
        self.failed = {}            # name: what went wrong
        self.current = None         # the package being played
        self.played = None          # the last one started: its module is full of art
        self.t = 0.0
        self.last = time.ticks_ms()
        self.new_best = False
        self.screen = ctx.screen    # the real screen: shows the loading frame
        self.stars = [[uniform(0, W), uniform(0, H), uniform(10, 60)] for _ in range(70)]
        self.buttons = []
        self.scroll = 0.0           # how far down the menu is
        self.speed = 0.0            # ... and how fast it runs on, px/s
        self.scrolled = time.ticks_add(time.ticks_ms(), -10000)     # when it last moved
        self.grab = None            # a finger on the menu: [y, the scroll then, it scrolls, last y, when]
        self.backdrop = None        # the menu's sky and lights, drawn once
        self.stage = None           # a preview is drawn here, then put on its card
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
    def busy(self):
        """A game may be steered by tilting alone: the display stays on."""
        return self.mode == "play"

    @property
    def keep(self):
        return self.game is not None    # a game in progress is not unloaded

    def open(self):
        self.look()
        self.subscribe("volume", self.on_volume)
        self.subscribe("packages", self.on_packages)

    # ------------------------------------------------------------ the games
    def look(self):
        """The games there are now."""
        games = sorted(packages.installed("game"), key=lambda p: p.title)
        if games == self.games:
            return
        for p in self.games:
            if p not in games:          # gone, or installed anew
                self.mods.pop(p.name, None)
                self.failed.pop(p.name, None)
        self.games = games
        self.scroll = min(self.scroll, self.depth)
        if self.backdrop is not None:
            self.backdrop.close()
            self.backdrop = None
        self.poke()

    def on_packages(self, n):
        if self.game is None:
            self.look()                 # else when the game is over

    @property
    def depth(self):
        """How far the menu can scroll."""
        return max(0, CARD_Y0 + len(self.games) * (CARD_H + CARD_GAP) + FOOT - H)

    def card_y(self, i):
        return CARD_Y0 + i * (CARD_H + CARD_GAP) - int(self.scroll)

    def module(self, p):
        """A game's module, or None if it does not load."""
        mod = self.mods.get(p.name)
        if mod is None and p.name not in self.failed and not p.error:
            try:
                mod = self.mods[p.name] = packages.load(p)
            except Exception as e:
                self.fail(p, e)
        return mod

    def spare(self):
        if self.game is None and self.played:
            self.let_go(self.played)
            self.played = None

    def let_go(self, name):
        self.mods.pop(name, None)
        packages.forget(name)
        gc.collect()

    def fail(self, p, e):
        print("game %s failed:" % p.name)
        sys.print_exception(e)
        self.failed[p.name] = ("%s: %s" % (type(e).__name__, e)).upper()
        self.mods.pop(p.name, None)
        packages.forget(p.name)         # the next try reads it again

    def enter(self):
        self.poke()

    def close(self):
        self.leave()
        self.end_game()
        for name in list(self.mods):
            self.let_go(name)
        for name in ("backdrop", "stage"):
            fb = getattr(self, name)
            if fb is not None:
                fb.close()
                setattr(self, name, None)

    def wait_ms(self):
        every = self.interval()
        return 1000 if every is None else every    # a still screen waits for a touch

    def on_touch(self, touch):
        # all fingers on the glass: the game follows the one that plays
        self.kit.touch.follow(touch.points)
        self.kit.points = touch.points      # ... or all of them, for two thumbs
        self.poke()
        return self.mode == "menu" and self.drag(touch)

    def drag(self, touch):
        """A finger on the menu. True once it scrolls: the swipe is ours."""
        now = time.ticks_ms()
        g = self.grab
        if not touch.down or touch.y is None:
            self.grab = None
            if g is None or not g[2]:
                return False
            if time.ticks_diff(now, g[4]) > 80:
                self.speed = 0.0        # it rested before it left
            return True
        y = touch.y
        if g is None:
            self.grab = [y, self.scroll, False, y, now, touch.x]
            self.speed = 0.0
            return False
        dy = y - g[0]
        if not g[2]:
            # the edges' panes keep their swipes: from the very top and
            # bottom, and where the menu has no way to go
            if abs(dy) < 12 or abs(dy) <= abs(touch.x - g[5]) or not CARD_Y0 - 60 < g[0] < H - 70:
                return False
            end = (dy > 0 and g[1] <= 0) or (dy < 0 and g[1] >= self.depth)
            if end and time.ticks_diff(now, self.scrolled) > 700:
                return False                # (but a hurried scroll that is at its end opens nothing)
            g[2] = True
        dt = time.ticks_diff(now, g[4])
        if dt > 0 and y != g[3]:
            self.speed = 0.6 * self.speed + 0.4 * (g[3] - y) * 1000 / dt
            g[3], g[4] = y, now
        self.scroll = clamp(g[1] - dy, 0, self.depth)
        self.scrolled = now
        return True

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
            return SCROLL_MS if self.speed or (self.grab and self.grab[2]) else MENU_MS
        return PULSE_MS if self.drawn == self.mode else 1

    def poke(self):
        """Somebody is here (a touch, the pane came into view): the menu moves."""
        self.touched = time.ticks_ms()

    def start(self, p):
        self.current = p
        # the first start renders the game's art: show a frame that says so
        self.draw_loading()
        if self.screen is not None:
            self.screen.begin()
            self.screen.blit(self.fb, 0, 0)
            self.screen.show()
        self.end_game()
        if self.played not in (None, p.name):
            self.let_go(self.played)    # its art takes megabytes of the heap
        self.played = p.name
        self.failed.pop(p.name, None)
        mod = self.module(p)
        if mod is None:
            self.to_menu()
            return
        soundtrack.use(p.name, p.info.get("sounds", ()))
        self.ctx.cpu(p.info.get("cpu"))
        if self.screen is not None and getattr(mod.Game, "external", False):
            self.screen.lend()          # its program looks where to draw as it starts
        try:
            self.game = mod.Game(self.fb, self.kit)
        except Exception as e:
            self.fail(p, e)
            self.to_menu()
            return
        self.mode = "play"
        self.new_best = False
        self.kit.touch = gamekit.Touch()
        self.kit.shake = gamekit.Shake()
        self.last = time.ticks_ms()

    def end_game(self):
        g, self.game = self.game, None
        if hasattr(g, "close"):
            try:
                g.close()
            except Exception as e:
                sys.print_exception(e)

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
        self.spare()

    def to_menu(self):
        self.mode = "menu"
        self.ctx.cpu()
        if getattr(self.game, "external", False):
            self.best.submit(self.current.title, self.game.score)    # it has no game-over screen here
        self.end_game()
        self.kit.buzz.stop()
        self.kit.shake = gamekit.Shake()
        self.music()
        self.look()

    def music(self):
        """The soundtrack plays while a game is being played, and stops with
        it: paused, over, left. The track is the game module's MUSIC, or
        what the game's music() says at the moment."""
        track = None
        now = time.ticks_ms()
        if self.mode == "play":
            g = self.game
            track = g.music() if hasattr(g, "music") else getattr(self.mods.get(self.current.name), "MUSIC", None)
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
            for i, p in enumerate(self.games):
                if CARD_X <= x <= CARD_X + CARD_W and 0 <= y - self.card_y(i) <= CARD_H and not p.error:
                    self.start(p)
                    return
        elif self.external:
            return                      # its fingers are its own
        elif self.mode == "play":
            px, py, r = PAUSE
            if (x - px) ** 2 + (y - py) ** 2 <= (r + 26) ** 2:
                self.pause()
                self.kit.buzz.stop()
            elif hasattr(self.game, "tap"):
                try:
                    self.game.tap(x, y)     # a game that is played by tapping
                except Exception as e:
                    self.fail(self.current, e)
                    self.to_menu()
        else:
            for bx, by, bw, bh, act in self.buttons:
                if bx <= x <= bx + bw and by <= y <= by + bh:
                    if act == "resume":
                        self.mode = "play"
                        self.last = time.ticks_ms()
                        if self.external:
                            self.screen.lend()  # it goes on drawing where it began
                    elif act == "retry":
                        self.start(self.current)
                    else:
                        self.to_menu()
                    return

    # ---------------------------------------------------------------- frame
    def tick(self):
        """Advance and draw one frame. Returns False if the buffer already
        holds what there is to see (see `still`)."""
        try:
            return self.frame()
        except Exception as e:
            if self.game is None:
                raise                   # not a game's doing
            self.fail(self.current, e)
            self.to_menu()
            return False

    def frame(self):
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
                self.new_best = self.best.submit(self.current.title, g.score)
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
        """As high as the menu is long: it scrolls with the cards."""
        h = H + self.depth
        bg = fbdev.FB(None, W, h)
        bg.gradient(0, 0, W, h, BG0, BG1)
        bg.glow(W // 2, 120, 330, 0x3A0A50, 130)
        # each card's light, which shows around the card and between the cards
        for i, p in enumerate(self.games):
            y = CARD_Y0 + i * (CARD_H + CARD_GAP)
            bg.glow(CARD_X + CARD_W // 2, y + CARD_H // 2, int(CARD_W * 0.42), scale(p.color, 0.3), 85)
        return bg

    def draw_menu(self, dt):
        fb = self.fb
        t = self.t
        if self.speed and not self.grab:
            self.scroll = clamp(self.scroll + self.speed * dt, 0, self.depth)
            self.scrolled = time.ticks_ms()
            self.speed *= math.exp(-3.5 * dt)
            if abs(self.speed) < 20 or self.scroll in (0, self.depth):
                self.speed = 0.0
        if self.backdrop is None:
            self.backdrop = self.draw_backdrop()
            self.stage = self.stage or fbdev.FB(None, PREV_W, PREV_H)
        top = int(self.scroll)
        fb.blit(self.backdrop, 0, 0, 0, 0, top, W, H)
        for s in self.stars:
            s[1] += s[2] * dt
            if s[1] > H:
                s[1] = 0
                s[0] = uniform(0, W)
            b = int(60 + s[2] * 2)
            fb.rect(int(s[0]), int(s[1]), 2, 2, (b << 16) | (b << 8) | min(255, b + 50))
        if top < 200:
            # title, its colour drifting between two of the games' accents
            k = (math.sin(t * 0.8) + 1) / 2
            col = mix(0xFF2B8A, 0x22E1FF, k)
            neon_text(fb, "ARCADE", 64 - top, col, 11)
            n = len(self.games)
            text_center(fb, "%d GAMES IN YOUR POCKET" % n if n > 1 else "ONE GAME IN YOUR POCKET" if n else
                        "NO GAMES YET", 168 - top, DIM, 2)
        if not self.games:
            text_center(fb, "TOOLS/APP.SH INSTALL PUTS THEM HERE", 620, DIM, 2)
        room = True                     # one module a frame: the first frame is up at once
        for i, p in enumerate(self.games):
            y = self.card_y(i)
            if y > H or y + CARD_H < 0:
                continue
            if room and p.name not in self.mods and p.name not in self.failed and not p.error:
                room = False
                self.module(p)
            self.draw_card(fb, i, p, y, t)

    def draw_card(self, fb, i, p, y, t):
        x, w, h = CARD_X, CARD_W, CARD_H
        acc = p.color
        wrong = p.error or self.failed.get(p.name)
        mod = self.mods.get(p.name)
        # the card's rim breathes (its light behind is part of the backdrop)
        pulse = 0.5 + 0.5 * math.sin(t * 2 + i * 2.1)
        fb.rrect(x, y, w, h, 30, mix(acc, 0x000000, 0.7 - 0.3 * pulse))
        fb.rrect(x + 3, y + 3, w - 6, h - 6, 27, 0x0C0A1C)
        # live preview, inset
        px, py = x + 14, y + 14
        stage = self.stage
        stage.fill(0x05030F)
        if mod is not None and not wrong:
            try:
                mod.preview(stage, 0, 0, PREV_W, PREV_H, t + i * 1.7)
            except Exception as e:
                self.fail(p, e)
        elif wrong:
            text_center(stage, "THIS GAME IS BROKEN" if not p.error else "THIS GAME CANNOT RUN HERE",
                        PREV_H // 2 - 40, 0xFF5A6E, 3, PREV_W // 2)
            for k in range(2):
                text_center(stage, wrong[k * 40:k * 40 + 40], PREV_H // 2 + 6 + k * 26, DIM, 2, PREV_W // 2)
        fb.blit(stage, px, py)
        fb.frame(px, py, PREV_W, PREV_H, scale(acc, 0.6), 2)
        # name, tagline, best score, play pill
        fb.text(p.title, x + 26, y + PREV_H + 32, FG, 4)
        fb.text(p.info.get("tag", "").upper(), x + 28, y + PREV_H + 74, scale(acc, 0.9), 2)
        best = self.best.get(p.title)
        if best:
            fb.text("BEST %d" % best, x + 28, y + PREV_H + 96, DIM, 2)
        if p.error:
            return
        bx, by = x + w - 150, y + PREV_H + 36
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
        acc = self.current.color
        neon_text(fb, "PAUSED", 430, acc, 9)
        text_center(fb, "SCORE %d" % self.game.score, 540, DIM, 3)
        self.buttons = []
        self.button("RESUME", 660, acc, "resume")
        self.button("QUIT", 800, 0x5A5470, "menu")

    def draw_over(self):
        fb = self.fb
        fb.blend(0, 0, W, H, 0x05030F, 190)
        p = self.current
        neon_text(fb, "GAME OVER", 330, 0xFF2B5A, 8)
        text_center(fb, p.title, 430, DIM, 3)
        neon_text(fb, "%d" % self.game.score, 500, FG, 8, glow=False)
        if self.new_best:
            k = 0.6 + 0.4 * math.sin(self.t * 6) if self.pulsing else 1.0
            neon_text(fb, "NEW BEST!", 600, scale(0xFFD23F, k), 5)
        else:
            text_center(fb, "BEST %d" % self.best.get(p.title), 610, DIM, 3)
        self.buttons = []
        self.button("PLAY AGAIN", 720, p.color, "retry")
        self.button("MENU", 860, 0x5A5470, "menu")

    def draw_loading(self):
        fb = self.fb
        p = self.current
        fb.gradient(0, 0, W, H, BG0, BG1)
        neon_text(fb, p.title, H // 2 - 60, p.color, 5)
        text_center(fb, "LOADING", H // 2 + 20, DIM, 3)
