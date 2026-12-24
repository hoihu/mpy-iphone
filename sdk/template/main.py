# @TITLE@: catch what falls. A place to start from; docs/games.md says what
# each part is for.
from gamekit import W, H, Particles, clamp, scale, text_center, uniform

MUSIC = "main"          # the track that plays (sound.py)
COLOR = 0x4FB3FF
PAD_Y = H - 220


class Game:
    def __init__(self, fb, kit):
        self.fb = fb            # 750 x 1334, draw() fills all of it
        self.kit = kit          # touch, fx(), loop(), buzz, shake, best
        self.score = 0
        self.over = False       # True ends the game: the arcade takes over
        self.x = W / 2
        self.coin = [W / 2, -40.0]
        self.speed = 420.0
        self.lives = 3
        self.parts = Particles(120)

    def step(self, dt, touch):
        """A frame's worth of game: dt is in seconds."""
        self.parts.tick(dt)
        if touch.down:
            self.x += (clamp(touch.x, 90, W - 90) - self.x) * min(1.0, dt * 18)
        c = self.coin
        c[1] += self.speed * dt
        if PAD_Y - 20 < c[1] < PAD_Y + 30 and abs(c[0] - self.x) < 100:
            self.score += 10
            self.speed += 12
            self.kit.fx("coin", 0.5)
            self.kit.buzz.pulse(12, 0.5)
            self.parts.burst(c[0], PAD_Y, 0xFFD23F, 14, 300, 0.5, 4)
            self.next()
        elif c[1] > H + 40:
            self.lives -= 1
            self.kit.fx("lost", 0.5)
            self.over = self.lives == 0
            self.next()

    def next(self):
        self.coin = [uniform(60, W - 60), -40.0]

    def draw(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, 0x0A1020, 0x182848)
        fb.glow(self.coin[0], self.coin[1], 60, 0xFFD23F, 120)
        fb.disc(self.coin[0], self.coin[1], 24, 0xFFD23F)
        fb.rrect(int(self.x) - 90, PAD_Y, 180, 26, 13, COLOR)
        self.parts.draw(fb)
        text_center(fb, "%d" % self.score, 60, 0xFFFFFF, 6)
        for i in range(self.lives):
            fb.disc(50 + i * 36, 80, 12, 0xFF5A6E)


def preview(fb, x, y, w, h, t):
    """The game on its card in the arcade's menu; t runs on, in seconds."""
    fb.gradient(x, y, w, h, 0x0A1020, 0x182848)
    for i in range(3):
        u = (t * 0.4 + i / 3) % 1.0
        fb.disc(x + w * (i + 1) // 4, y + int(u * h), 14, scale(0xFFD23F, 1 - u * 0.5))
    fb.rrect(x + w // 2 - 50, y + h - 30, 100, 14, 7, COLOR)
