# BRAMBLE DEEP's world: eight levels, 75 tiles wide and 40 high, one below the
# other in a single map. Everything is solid rock at first; each level's
# function carves it. Coordinates are tiles, x from the left, y from the
# level's top (a ladder may run on into the next level). Whatever stands on
# the ground is given by the tile it is in, not the one under it.
#
# test/solve.py plays the map without a screen and says what cannot be reached.

LW, LH, N = 75, 40, 8

AIR, ROCK, LADDER, PLAT, WATER, LAVA, SPIKES, CRUMB, SPRING, DRAFT = range(10)

# name, what the banner says under it
NAMES = (
    ("THE OLD WOOD", "THE CANARIES FLEW DOWN THE MINE"),
    ("BRAMBLE MINE", "JUMP INTO THE CART"),
    ("MUSHROOM HOLLOWS", "THE ROUND CAPS THROW YOU HIGH"),
    ("THE STILL LAKE", "DIVE"),
    ("THE WINDWELL", "THE MOUNTAIN BREATHES OUT"),
    ("EMBER HOLLOWS", "MIND THE FLOOR"),
    ("THE SUNKEN TOWN", "FOLLOW THE CURRENT"),
    ("THE MOUNTAIN'S HEART", "IT HAS BEEN WAITING"),
)
BIRDS = ("DOT", "BISCUIT", "PIP", "PEBBLE", "GUST", "CINDER", "BRINE", "QUILL")


class World:
    def __init__(self):
        self.w, self.h = LW, LH * N
        self.g = bytearray(b"\x01" * (self.w * self.h))
        self.o = 0              # the row the level being built starts at
        self.waters = []        # (x, y, w, h) in tiles, for drawing
        self.drafts = []
        self.ladders = []
        self.currents = []      # (x0, y0, x1, y1, vx, vy)
        self.gems = []          # (x, y)
        self.relics = []
        self.birds = []
        self.beacons = []
        self.lifts = []         # (x0, y0, x1, y1, width, seconds there and back, phase)
        self.carts = []         # (x0, x1, y): a mine cart stands at x0 and runs to x1, or back
        self.pods = []          # (x, y): a floating seed pod to hold on to
        self.foes = []          # (kind, x, y, a, b, phase): play.py says how each moves
        self.heart = (0, 0)
        for i, f in enumerate(LEVELS):
            self.o = i * LH
            f(self)
        for x, y0, y1 in self.ladders:      # last: a room carved later must not cut one
            for y in range(y0, y1 + 1):
                self.g[y * LW + x] = LADDER

    def at(self, x, y):
        if 0 <= x < LW and y < self.h:
            return self.g[y * LW + x] if y >= 0 else AIR        # the sky
        return ROCK

    def fill(self, x0, y0, x1, y1, v):
        for y in range(y0 + self.o, y1 + self.o + 1):
            for x in range(x0, x1 + 1):
                self.g[y * LW + x] = v

    def room(self, *r):
        self.fill(*r, AIR)

    def rock(self, *r):
        self.fill(*r, ROCK)

    def ladder(self, x, y0, y1):
        self.ladders.append((x, y0 + self.o, y1 + self.o))

    def plat(self, x0, x1, y):
        self.fill(x0, y, x1, y, PLAT)

    def crumb(self, x0, x1, y):
        self.fill(x0, y, x1, y, CRUMB)

    def spikes(self, x0, x1, y):
        self.fill(x0, y, x1, y, SPIKES)

    def pit(self, x0, x1, y):
        """A gap in the floor at row y, spikes at its bottom."""
        self.fill(x0, y, x1, y, AIR)
        self.fill(x0, y + 1, x1, y + 1, SPIKES)

    def lava(self, x0, x1, y, deep=2):
        self.fill(x0, y, x1, y + deep - 1, LAVA)

    def spring(self, x, y):
        self.fill(x, y, x, y, SPRING)

    def water(self, x0, y0, x1, y1):
        self.fill(x0, y0, x1, y1, WATER)
        self.waters.append((x0, y0 + self.o, x1 - x0 + 1, y1 - y0 + 1))

    def draft(self, x0, y0, x1, y1):
        self.fill(x0, y0, x1, y1, DRAFT)
        self.drafts.append((x0, y0 + self.o, x1 - x0 + 1, y1 - y0 + 1))

    def current(self, x0, y0, x1, y1, vx, vy):
        self.currents.append((x0, y0 + self.o, x1, y1 + self.o, vx, vy))

    def gem(self, *xy):
        for k in range(0, len(xy), 2):
            self.gems.append((xy[k], xy[k + 1] + self.o))

    def row(self, x0, x1, y, step=2):
        for x in range(x0, x1 + 1, step):
            self.gems.append((x, y + self.o))

    def relic(self, x, y):
        self.relics.append((x, y + self.o))

    def bird(self, x, y):
        self.birds.append((x, y + self.o))

    def beacon(self, x, y):
        self.beacons.append((x, y + self.o))

    def lift(self, x0, y0, x1, y1, w, secs, phase=0.0):
        self.lifts.append((x0, y0 + self.o, x1, y1 + self.o, w, secs, phase))

    def cart(self, x0, x1, y):
        self.carts.append((x0, x1, y + self.o))

    def pod(self, x, y):
        self.pods.append((x, y + self.o))

    def foe(self, kind, x, y, a=0, b=0, phase=0.0):
        self.foes.append((kind, x, y + self.o, a, b, phase))


# foes, and what a and b are (play.py):
ROLLER, PUFFER, RAY, DRIP, SAW, LEAPER, WISP, LURKER = range(8)
#   ROLLER  a rolling beetle: from x to a, in b seconds there and back
#   PUFFER  a pod that swells every a seconds
#   RAY     glides from x to a, in b seconds, bobbing
#   DRIP    falls from y to row a, every b seconds
#   SAW     from x to a on its rail, in b seconds; quicker than a beetle
#   LEAPER  out of the lava or the water by a tiles, every b seconds
#   WISP    around x, y at a tiles, once in b seconds
#   LURKER  sits, then darts to a and back, every b seconds


def wood(w):
    w.room(1, 0, 73, 7)                     # the wood
    w.rock(14, 6, 18, 7)
    w.rock(16, 5, 17, 5)
    w.rock(28, 6, 31, 7)
    w.rock(62, 4, 64, 7)
    w.rock(65, 6, 66, 7)
    w.plat(58, 60, 6)
    w.pod(24, 4)
    w.gem(26, 2, 28, 2)
    w.beacon(9, 7)
    w.gem(14, 5, 16, 4, 17, 4, 21, 7, 23, 7, 28, 5, 31, 5, 59, 5)
    w.relic(72, 7)
    w.room(50, 8, 55, 10)                   # the old shaft
    w.room(3, 11, 71, 17)
    w.ladder(40, 8, 17)
    w.plat(52, 53, 8)
    w.gem(51, 9, 53, 11, 52, 13, 53, 15)
    w.pit(20, 22, 18)
    w.pit(46, 48, 18)
    w.plat(26, 30, 15)
    w.row(26, 30, 14)
    w.foe(ROLLER, 25, 17, 38, 7)
    w.foe(DRIP, 14, 11, 17, 2.6)
    w.foe(DRIP, 59, 11, 17, 2.2)
    w.gem(21, 15, 47, 15, 10, 17, 12, 17)
    w.beacon(43, 17)
    w.ladder(69, 18, 25)                    # a side room
    w.room(60, 21, 72, 25)
    w.pit(64, 66, 26)
    w.relic(61, 25)
    w.gem(65, 23)
    w.ladder(5, 18, 27)
    w.room(3, 21, 56, 27)
    w.beacon(8, 27)
    w.rock(15, 26, 18, 27)
    w.pit(24, 26, 28)
    w.rock(32, 26, 34, 27)
    w.rock(35, 24, 38, 27)
    w.pit(43, 45, 28)
    w.foe(ROLLER, 19, 27, 23, 3.6)
    w.foe(ROLLER, 46, 27, 51, 4)
    w.foe(DRIP, 29, 21, 27, 2.4)
    w.gem(16, 25, 17, 25, 25, 25, 33, 25, 36, 23, 37, 23, 44, 25)
    w.ladder(54, 28, 36)
    w.room(3, 31, 71, 36)
    w.beacon(50, 36)
    w.pit(38, 40, 37)
    w.pit(27, 29, 37)
    w.pit(12, 14, 37)
    w.foe(ROLLER, 31, 36, 36, 4)
    w.foe(DRIP, 21, 31, 36, 2.0)
    w.foe(ROLLER, 16, 36, 25, 5)
    w.bird(70, 36)
    w.foe(ROLLER, 57, 36, 65, 5)
    w.gem(7, 36, 9, 36, 13, 34, 28, 34, 39, 34, 58, 36, 60, 36, 62, 36)
    w.ladder(5, 37, 48)


def mine(w):
    w.room(2, 2, 30, 8)
    w.ladder(5, -3, 8)
    w.beacon(9, 8)
    w.foe(SAW, 14, 8, 26, 4.4)
    w.rock(19, 7, 21, 8)
    w.row(15, 25, 6, 2)
    w.room(31, 2, 44, 36)                   # the great shaft
    w.spikes(31, 44, 37)
    w.lift(32, 9, 32, 34, 3, 16)
    w.lift(41, 10, 41, 34, 3, 16, 8)
    w.plat(36, 39, 16)
    w.plat(36, 39, 22)
    w.plat(36, 39, 29)
    w.gem(37, 15, 38, 15, 37, 21, 38, 21, 37, 28, 38, 28)
    w.foe(SAW, 36, 25, 39, 3)
    w.room(3, 14, 30, 19)                   # the cart tunnel, west of the shaft
    w.cart(28, 6, 19)
    w.pit(20, 24, 20)
    w.pit(10, 15, 20)
    w.row(20, 24, 17)
    w.row(11, 15, 17)
    w.relic(3, 19)
    w.room(45, 4, 60, 9)                    # the upper room
    w.relic(59, 9)
    w.foe(SAW, 49, 9, 56, 3.4)
    w.row(48, 56, 7)
    w.room(45, 17, 72, 23)                  # the middle one
    w.beacon(48, 23)
    w.pit(54, 63, 24)
    w.lift(54, 24, 61, 24, 3, 7)
    w.foe(SAW, 56, 19, 62, 2.6)
    w.gem(56, 22, 58, 22, 60, 22, 66, 23, 68, 23)
    w.foe(SAW, 65, 23, 69, 3.0)
    w.relic(72, 23)
    w.room(3, 28, 30, 34)                   # lower left
    w.pit(20, 26, 35)
    w.crumb(22, 23, 34)
    w.foe(SAW, 9, 34, 18, 3.6)
    w.rock(13, 33, 14, 34)
    w.gem(22, 33, 24, 32, 11, 32, 16, 32)
    w.bird(4, 34)
    w.beacon(28, 34)
    w.room(45, 28, 72, 34)                  # lower right, the way on
    w.beacon(47, 34)
    w.foe(SAW, 51, 34, 59, 3.6)
    w.rock(55, 32, 56, 34)
    w.plat(52, 53, 33)
    w.pit(61, 63, 35)
    w.foe(DRIP, 66, 28, 34, 1.8)
    w.gem(55, 31, 56, 31, 62, 32, 68, 34)
    w.ladder(70, 35, 48)


def hollows(w):
    w.room(40, 1, 72, 8)
    w.ladder(70, -3, 8)
    w.beacon(63, 8)
    w.foe(PUFFER, 56, 8, 3.2)
    w.foe(PUFFER, 48, 8, 3.0, 0, 1.2)
    w.row(50, 54, 7)
    w.room(4, 4, 38, 24)                    # the great cave
    w.room(39, 5, 39, 8)
    w.rock(33, 9, 38, 11)
    w.spring(14, 24)
    w.plat(17, 21, 19)
    w.spring(19, 18)
    w.plat(9, 15, 13)
    w.spring(11, 12)
    w.plat(4, 8, 8)
    w.bird(5, 7)
    w.rock(4, 18, 8, 19)
    w.relic(5, 17)
    w.gem(14, 21, 14, 19, 19, 15, 19, 13, 11, 9, 11, 7, 14, 12, 8, 17)
    w.plat(24, 28, 15)
    w.row(24, 28, 14)
    w.pod(31, 21)
    w.plat(18, 22, 8)
    w.relic(20, 7)
    w.gem(30, 14, 28, 11, 25, 8)
    w.foe(PUFFER, 23, 24, 3.4)
    w.foe(PUFFER, 30, 24, 3.0, 0, 0.8)
    w.foe(RAY, 10, 21, 30, 9)
    w.room(39, 21, 72, 24)
    w.beacon(41, 24)
    w.foe(PUFFER, 48, 24, 3.0)
    w.foe(PUFFER, 56, 24, 2.8, 0, 1.4)
    w.row(50, 54, 23)
    w.room(60, 13, 72, 20)
    w.spring(64, 24)
    w.rock(67, 18, 72, 20)
    w.relic(71, 17)
    w.gem(64, 21, 64, 19, 64, 17, 69, 17)
    w.ladder(70, 25, 36)
    w.room(3, 28, 72, 36)
    w.beacon(65, 36)
    w.lava(48, 58, 37)                      # glowing sap, as bad as lava
    w.plat(54, 56, 35)
    w.plat(49, 51, 35)
    w.foe(LEAPER, 53, 37, 4, 3.0)
    w.gem(55, 33, 50, 33)
    w.beacon(45, 36)
    w.foe(PUFFER, 41, 36, 3.0)
    w.lava(24, 35, 37)
    w.crumb(31, 32, 35)
    w.crumb(26, 27, 35)
    w.gem(31, 34, 27, 34)
    w.spring(38, 36)
    w.plat(35, 40, 31)
    w.relic(36, 30)
    w.foe(PUFFER, 15, 36, 3.0)
    w.foe(ROLLER, 9, 36, 13, 4)
    w.gem(18, 36, 20, 36, 11, 36)
    w.ladder(6, 37, 47)


def lake(w):
    w.room(2, 1, 73, 7)
    w.ladder(6, -3, 7)
    w.beacon(9, 7)
    w.water(13, 8, 58, 24)
    w.rock(26, 8, 31, 10)
    w.gem(27, 7, 30, 7)
    w.rock(42, 8, 46, 9)
    w.gem(44, 7)
    w.rock(19, 13, 34, 14)
    w.rock(41, 12, 52, 13)
    w.rock(25, 18, 45, 19)
    w.foe(RAY, 15, 11, 56, 15)
    w.foe(RAY, 15, 16, 56, 13, 4)
    w.foe(RAY, 15, 21, 56, 14, 8)
    w.row(20, 34, 12)
    w.row(42, 52, 11)
    w.row(27, 45, 22)
    w.relic(72, 7)
    w.foe(DRIP, 65, 1, 7, 2.0)
    w.foe(DRIP, 68, 1, 7, 2.0, 0.9)
    w.water(3, 20, 12, 23)                  # the west tunnel, and who is in it
    w.foe(WISP, 9, 21, 1.4, 4)
    w.bird(4, 23)
    w.water(59, 20, 66, 24)                 # the east tunnel, up to a dry shore
    w.room(61, 15, 72, 18)
    w.water(61, 19, 66, 19)
    w.beacon(69, 18)
    w.ladder(71, 19, 31)
    w.room(4, 27, 72, 31)
    w.water(48, 32, 55, 35)
    w.foe(LEAPER, 50, 32, 3.4, 2.6)
    w.foe(LEAPER, 53, 32, 3.4, 2.6, 1.3)
    w.rock(48, 34, 49, 35)
    w.gem(50, 34, 52, 35, 54, 34)
    w.beacon(44, 31)
    w.ladder(65, 32, 37)
    w.room(58, 35, 72, 37)
    w.foe(ROLLER, 60, 37, 63, 3.4)
    w.relic(58, 37)
    w.gem(66, 37, 68, 37)
    w.ladder(70, 38, 48)
    w.water(30, 32, 38, 37)                 # the under-lake
    w.water(12, 35, 29, 37)
    w.foe(RAY, 14, 36, 28, 7)
    w.relic(12, 37)
    w.row(16, 28, 35, 3)
    w.foe(LEAPER, 34, 32, 3.4, 3)
    w.foe(ROLLER, 14, 31, 26, 7)
    w.foe(DRIP, 11, 27, 31, 2.2)
    w.row(16, 24, 30)
    w.gem(5, 31, 7, 31)


def windwell(w):
    w.room(50, 2, 73, 8)
    w.ladder(70, -3, 8)
    w.beacon(66, 8)
    w.pit(57, 59, 9)
    w.foe(RAY, 52, 6, 64, 6)
    w.gem(58, 6, 53, 8, 55, 8)
    w.room(20, 2, 49, 37)                   # the well
    w.draft(24, 6, 27, 37)
    w.draft(42, 4, 45, 37)
    w.plat(30, 38, 12)
    w.plat(31, 37, 20)
    w.plat(30, 38, 29)
    w.spikes(30, 39, 37)
    w.row(31, 37, 11)
    w.row(32, 36, 19)
    w.row(31, 37, 28)
    w.gem(25, 10, 26, 15, 25, 22, 26, 29, 43, 9, 44, 14, 43, 20, 44, 27)
    w.foe(RAY, 22, 15, 47, 9)
    w.foe(RAY, 22, 24, 47, 8, 3)
    w.foe(RAY, 22, 33, 47, 10, 6)
    w.pod(34, 27)
    w.pod(34, 17)
    w.room(3, 4, 19, 9)
    w.rock(20, 10, 22, 10)
    w.foe(LURKER, 8, 9, 15, 4)
    w.bird(4, 9)
    w.beacon(18, 9)
    w.room(3, 18, 19, 23)
    w.foe(ROLLER, 8, 23, 15, 5)
    w.relic(4, 23)
    w.gem(7, 23, 12, 21)
    w.room(50, 16, 72, 22)
    w.foe(DRIP, 56, 16, 22, 1.9)
    w.foe(DRIP, 59, 16, 22, 1.9, 0.6)
    w.foe(DRIP, 62, 16, 22, 1.9, 1.2)
    w.pit(65, 67, 23)
    w.relic(71, 22)
    w.gem(52, 22, 66, 20)
    w.room(3, 31, 19, 37)
    w.relic(4, 37)
    w.foe(WISP, 12, 35, 2.2, 3.6)
    w.beacon(48, 37)
    w.room(50, 31, 73, 37)
    w.foe(LURKER, 53, 37, 61, 4.4)
    w.foe(RAY, 60, 34, 70, 5)
    w.gem(55, 35, 58, 35, 64, 37, 66, 37)
    w.ladder(71, 38, 48)


def ember(w):
    w.room(3, 2, 73, 8)
    w.ladder(71, -2, 8)
    w.beacon(67, 8)
    w.cart(63, 9, 8)                        # the long ride
    w.lava(53, 57, 9)
    w.row(53, 57, 6)
    w.lava(43, 48, 9)
    w.row(44, 48, 5)
    w.rock(36, 8, 37, 8)
    w.gem(36, 6, 37, 6)
    w.lava(26, 31, 9)
    w.row(27, 31, 5)
    w.rock(22, 8, 22, 8)
    w.lava(13, 18, 9)
    w.row(14, 18, 5)
    w.beacon(7, 8)
    w.ladder(5, 9, 20)
    w.room(3, 13, 60, 20)
    w.beacon(9, 20)
    w.lava(13, 49, 21)
    w.plat(15, 17, 19)
    w.plat(20, 22, 18)
    w.crumb(25, 26, 18)
    w.rock(29, 19, 32, 22)
    w.plat(35, 37, 18)
    w.crumb(40, 41, 17)
    w.plat(44, 46, 19)
    w.foe(LEAPER, 18, 21, 5, 3)
    w.foe(LEAPER, 23, 21, 5.4, 3, 1)
    w.foe(LEAPER, 33, 21, 5, 2.6)
    w.foe(LEAPER, 38, 21, 5.4, 3, 2)
    w.foe(LEAPER, 42, 21, 6, 3, 1)
    w.gem(16, 18, 21, 17, 25, 16, 30, 18, 31, 18, 36, 17, 40, 15, 45, 18)
    w.beacon(53, 20)
    w.room(61, 17, 61, 20)
    w.room(62, 13, 73, 20)
    w.foe(ROLLER, 62, 20, 70, 4.4)
    w.foe(DRIP, 66, 13, 20, 2)
    w.bird(73, 20)
    w.ladder(57, 21, 34)
    w.room(3, 26, 73, 34)
    w.beacon(60, 34)
    w.lava(41, 52, 35)
    w.plat(49, 50, 33)
    w.plat(45, 46, 32)
    w.plat(42, 42, 33)
    w.foe(LEAPER, 47, 35, 5.4, 2.8)
    w.gem(49, 32, 45, 31)
    w.foe(DRIP, 36, 26, 34, 1.8)
    w.foe(DRIP, 33, 26, 34, 1.8, 0.7)
    w.lava(20, 29, 35)
    w.lift(20, 34, 27, 33, 3, 8)
    w.foe(ROLLER, 9, 34, 17, 4.6)
    w.gem(22, 32, 25, 31, 28, 31, 13, 32)
    w.relic(4, 34)
    w.pit(64, 66, 35)
    w.foe(ROLLER, 67, 34, 69, 2.6)
    w.gem(65, 32)
    w.ladder(71, 35, 47)


def city(w):
    w.room(3, 1, 73, 7)
    w.ladder(71, -3, 7)
    w.beacon(67, 7)
    w.rock(3, 6, 5, 7)
    w.relic(3, 5)
    w.water(6, 8, 62, 36)
    w.rock(20, 8, 24, 9)
    w.rock(38, 8, 42, 9)
    w.gem(22, 7, 40, 7)
    w.rock(6, 14, 50, 15)                   # its streets, one below the other
    w.rock(18, 20, 62, 21)
    w.rock(6, 26, 50, 27)
    w.rock(18, 32, 56, 33)
    for x, y in ((14, 11), (30, 11), (46, 11), (24, 18), (36, 18), (48, 18), (22, 24), (34, 24), (44, 24),
                 (24, 30), (36, 30), (48, 30)):
        w.rock(x, y, x, y + (2 if y == 11 else 1))
    w.current(51, 9, 62, 19, 0, 60)
    w.current(6, 16, 50, 19, -90, 0)
    w.current(6, 22, 50, 25, 70, 0)
    w.current(6, 28, 17, 36, 0, 50)
    w.foe(RAY, 10, 10, 58, 12)
    w.foe(LURKER, 49, 18, 38, 4)
    w.foe(WISP, 30, 17, 1.8, 3.6)
    w.foe(RAY, 8, 22, 46, 11)
    w.foe(WISP, 56, 24, 2.4, 4.4)
    w.foe(LURKER, 26, 30, 34, 4)
    w.foe(WISP, 42, 29, 1.8, 3.4)
    w.foe(RAY, 18, 35, 56, 10)
    w.row(16, 44, 12, 4)
    w.row(20, 46, 16, 4)
    w.row(20, 46, 22, 4)
    w.row(20, 46, 28, 4)
    w.row(20, 54, 34, 4)
    w.beacon(47, 13)
    w.beacon(12, 25)
    w.beacon(54, 31)
    w.water(63, 23, 72, 26)                 # the vault in the east
    w.bird(72, 26)
    w.foe(WISP, 66, 24, 1.2, 3)
    w.water(3, 17, 5, 19)
    w.relic(3, 19)
    w.beacon(8, 36)
    w.water(63, 33, 67, 36)
    w.water(57, 34, 62, 36)
    w.room(64, 28, 73, 32)
    w.ladder(71, 33, 48)
    w.beacon(69, 32)


def heart(w):
    w.room(2, 1, 73, 8)
    w.ladder(71, -3, 8)
    w.beacon(66, 8)
    w.pit(46, 60, 9)
    w.lift(56, 9, 58, 9, 3, 4)
    w.crumb(52, 53, 8)
    w.crumb(48, 49, 7)
    w.foe(WISP, 55, 5, 1.6, 3)
    w.gem(57, 7, 52, 6, 48, 5)
    w.beacon(43, 8)
    w.foe(LURKER, 28, 8, 38, 4)
    w.foe(PUFFER, 24, 8, 3)
    w.pit(14, 19, 9)
    w.plat(16, 17, 7)
    w.foe(SAW, 14, 5, 20, 2.6)
    w.gem(16, 6, 17, 6, 33, 6, 35, 6)
    w.ladder(4, 9, 20)
    w.room(2, 13, 24, 20)
    w.beacon(7, 20)
    w.spring(20, 20)
    w.plat(22, 24, 15)
    w.relic(24, 14)
    w.foe(ROLLER, 9, 20, 17, 4.6)
    w.gem(20, 18, 20, 16)
    w.ladder(69, 9, 20)                     # the other way: the last bird
    w.room(34, 13, 73, 20)
    w.foe(RAY, 55, 17, 66, 5)
    w.lava(54, 64, 21)
    w.plat(61, 62, 19)
    w.plat(56, 58, 19)
    w.foe(LEAPER, 60, 21, 5.4, 2.8)
    w.beacon(51, 20)
    w.foe(LURKER, 40, 20, 48, 3.6)
    w.foe(DRIP, 38, 13, 20, 1.8)
    w.bird(35, 20)
    w.gem(61, 17, 57, 16, 44, 18, 46, 18)
    w.ladder(3, 21, 35)
    w.room(2, 27, 26, 35)
    w.lava(8, 20, 36)
    w.plat(10, 11, 34)
    w.crumb(14, 15, 33)
    w.plat(18, 18, 34)
    w.foe(LEAPER, 12, 36, 5, 2.8)
    w.foe(LEAPER, 16, 36, 5.4, 2.8, 1.4)
    w.gem(10, 32, 14, 31, 18, 32)
    w.beacon(24, 35)
    w.room(27, 23, 62, 35)                  # where it sleeps
    w.rock(43, 34, 47, 35)
    w.rock(41, 35, 49, 35)
    w.foe(WISP, 45, 26, 3.4, 6)
    w.foe(WISP, 45, 26, 3.4, 6, 3)
    w.pod(35, 32)
    w.pod(55, 32)
    w.gem(32, 33, 36, 33, 54, 33, 58, 33)
    w.relic(61, 35)
    w.heart = (45, 26 + w.o)


LEVELS = (wood, mine, hollows, lake, windwell, ember, city, heart)
