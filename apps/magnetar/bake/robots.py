"""The machines, the gun, and what flies about. Each is one or more rigid
parts; the game moves them. Facing +z, metres. PARTS: name -> Mesh.
A paint with gloss above 1.5 glows: gloss - 1.5 is how strongly."""
import math, random
from kit import Mesh, V, rot, move, size, unit

STEEL, DARK, GUN = (.56, .57, .60), (.075, .08, .09), (.17, .18, .20)
ORANGE, WHITE, RED = (.80, .24, .03), (.74, .74, .72), (.50, .045, .03)
PARTS = {}


def part(f):
    m = Mesh(); f(m); PARTS[f.__name__] = m
    return f


def bolts(m, r, y, n, s=.012, a0=0):
    for i in range(n):
        a = a0 + 6.28318 * i / n
        with m.push(move(math.sin(a) * r, y, math.cos(a) * r)):
            m.lathe([(s, 0), (s, s), (s * .6, s * 1.4), (.001, s * 1.4)], "hull", 6, crease=50)


@part
def wasp(m):
    """a watcher: an armoured pod under two ducted fans"""
    m.paint(WHITE, 0, .85)
    m.loft([(-.40, .05, .05, 0, .02, 2.5), (-.36, .13, .10, 0, .02, 3), (-.18, .20, .155, 0, .01, 3.2), (.06, .215, .17, 0, 0, 3.2), (.22, .19, .145, 0, -.01, 3), (.27, .165, .125, 0, -.01, 3)], "hull", 20, crease=(4,))
    m.paint(DARK, .6, .8)
    m.loft([(.26, .15, .11, 0, -.01, 2.4), (.33, .125, .095, 0, -.012, 2.2), (.35, .10, .08, 0, -.012, 2)], "hull", 18)
    m.paint((1, .20, .04), 0, 5.5)
    with m.push(move(0, -.012, .345), rot("x", 90)): m.lathe([(.062, 0), (.056, .012), (.035, .024), (.001, .03)], "hull", 14)
    m.paint(STEEL, 1, .7)
    with m.push(move(0, -.012, .34), rot("x", 90)): m.lathe([(.062, 0), (.062, .02), (.078, .02), (.082, 0)], "hull", 16, crease=40)
    m.paint(ORANGE, 0, .8)
    m.box(-.05, .150, -.24, .05, .182, .12, "hull", .012)
    for s in (-1, 1):
        # arms and fans
        m.paint(DARK, .7, .9)
        m.loft([(-.06, .05, .025, 0, 0), (.06, .05, .025, 0, 0)], "hull", 8) if False else None
        m.box(min(s * .17, s * .32), .02, -.10, max(s * .17, s * .32), .075, .04, "hull", .015, skip="xX")
        with m.push(move(s * .47, .05, -.03)):
            m.paint(WHITE, 0, .8)
            m.lathe([(.150, -.05), (.172, -.055), (.185, -.03), (.185, .035), (.172, .058), (.155, .05)], "hull", 20, crease=50)
            m.paint(DARK, .5, 1)
            m.lathe([(.155, .05), (.146, .0), (.150, -.05)], "hull", 20)
            m.paint(STEEL, 1, .6)
            m.lathe([(.001, -.05), (.035, -.04), (.04, .02), (.025, .05), (.001, .058)], "hull", 10)
            for k in range(5):
                with m.push(rot("y", k * 72), rot("x", 0)):
                    m.quad((-.018, -.012, .03), (.018, .016, .03), (.024, .012, .148), (-.024, -.010, .148), "hull"); m.quad((-.024, -.012, .148), (.024, .010, .148), (.018, .014, .03), (-.018, -.014, .03), "hull")
            m.paint((.25, .75, 1), 0, 3.6); m.torus(.148, .006, "hull", 20, 4); m.g[-1]["p"][..., 1] -= .052
    # the gun under the chin, aerials
    m.paint(GUN, .9, .8)
    m.box(-.045, -.225, -.10, .045, -.13, .16, "hull", .018)
    m.pipe((0, -.18, .14), (0, -.18, .46), .021, "hull", 10); m.pipe((0, -.18, .40), (0, -.18, .47), .031, "hull", 10)
    m.paint(STEEL, 1, .6)
    for s in (-1, 1): m.pipe((s * .09, .12, -.30), (s * .13, .34, -.42), .005, "hull", 4)


@part
def strider_body(m):
    """a walker: hull on four legs, an eye and two barrels in front"""
    m.paint(GUN, .85, .9)
    m.lathe([(.16, -.36), (.34, -.30), (.42, -.20), (.42, -.12)], "hull", 16, crease=30, caps=True)
    m.paint(ORANGE, 0, .85)
    m.loft([(-.62, .22, .16, 0, .10, 3), (-.55, .34, .24, 0, .10, 3.6), (-.20, .43, .30, 0, .08, 4), (.22, .42, .28, 0, .05, 4), (.44, .33, .22, 0, .02, 3.5), (.50, .29, .19, 0, .01, 3.2)], "hull", 24, crease=(1, 4))
    m.paint(DARK, .5, .9)
    m.loft([(.48, .26, .165, 0, .01, 3), (.60, .23, .14, 0, 0, 3), (.63, .20, .12, 0, 0, 3)], "hull", 20, crease=(1,))
    m.paint((1, .16, .03), 0, 6.5)
    m.box(-.15, .015, .60, .15, .055, .645, "hull", .008, skip="z")
    m.paint(STEEL, 1, .55)
    for s in (-1, 1):
        m.pipe((s * .10, -.075, .55), (s * .10, -.075, .98), .034, "hull", 12); m.paint(GUN, .9, .8); m.pipe((s * .10, -.075, .86), (s * .10, -.075, 1.0), .05, "hull", 12); m.pipe((s * .10, -.075, .60), (s * .10, -.075, .74), .055, "hull", 12); m.paint(STEEL, 1, .55)
        # exhausts, shoulder rails
        m.pipe((s * .22, .16, -.58), (s * .22, .24, -.78), .055, "hull", 10)
        m.box(s * .30 - .03, .33, -.40, s * .30 + .03, .39, .25, "hull", .015)
    m.paint(DARK, .4, 1)
    m.box(-.16, .34, -.48, .16, .43, -.05, "hull", .03); 
    for i in range(5): m.box(-.13, .425, -.45 + i * .075, .13, .455, -.415 + i * .075, "hull", .008)
    m.paint(WHITE, 0, .8); m.box(-.10, .36, .02, .10, .41, .26, "hull", .025)
    m.paint((.25, .75, 1), 0, 4.0); m.box(-.30, .06, -.632, .30, .085, -.61, "hull", .005)
    for x, z in ((-1, 1), (1, 1), (-1, -1), (1, -1)):
        m.paint(GUN, .9, .8)
        with m.push(move(x * .40, -.16, z * .30), rot("z", 90)): m.lathe([(.09, -.10), (.115, -.08), (.115, .08), (.09, .10)], "hull", 12, crease=30, caps=True)


@part
def strider_upper(m):               # from the hip (origin) along +z, .62 long
    m.paint(GUN, .85, .85)
    m.loft([(-.06, .05, .06), (.04, .075, .095, 0, 0, 3), (.30, .06, .085, 0, .01, 3.4), (.58, .045, .055, 0, 0, 3), (.66, .035, .045)], "hull", 12)
    m.paint(ORANGE, 0, .85)
    m.loft([(.08, .080, .05, 0, .075, 4), (.20, .088, .055, 0, .085, 4), (.44, .07, .045, 0, .065, 4), (.50, .05, .03, 0, .05, 4)], "hull", 12)
    m.paint(STEEL, 1, .5)
    m.pipe((.055, -.06, .06), (.045, -.05, .52), .015, "hull", 7); m.pipe((-.055, -.06, .06), (-.045, -.05, .52), .015, "hull", 7)
    with m.push(move(0, 0, .62), rot("z", 90)): m.lathe([(.055, -.075), (.066, -.06), (.066, .06), (.055, .075)], "hull", 12, crease=30, caps=True)


@part
def strider_lower(m):               # from the knee along +z, .78 long, to the tip
    m.paint(GUN, .85, .85)
    m.loft([(-.02, .045, .05), (.12, .055, .07, 0, .005, 3), (.45, .035, .045, 0, 0, 3), (.66, .028, .032)], "hull", 12)
    m.paint(ORANGE, 0, .85)
    m.loft([(.06, .062, .032, 0, .062, 4), (.16, .068, .036, 0, .068, 4), (.40, .045, .026, 0, .045, 4)], "hull", 12)
    m.paint(STEEL, 1, .55)
    m.loft([(.62, .045, .045), (.70, .062, .062), (.755, .066, .066), (.78, .045, .045)], "hull", 12, crease=(2,))


@part
def plate_side(m):                  # armour that a magnet can tear off: flat, facing +x
    m.paint(WHITE, 0, .8)
    m.box(0, -.22, -.36, .06, .22, .36, "hull", .028)
    m.paint(ORANGE, 0, .8); m.box(.055, -.05, -.31, .075, .05, .31, "hull", .01, skip="x")
    m.paint(STEEL, 1, .5)
    for y in (-.16, .16):
        for z in (-.30, .30):
            with m.push(move(.06, y, z), rot("z", -90)): m.lathe([(.026, 0), (.026, .012), (.016, .020), (.001, .020)], "hull", 8, crease=50)


@part
def warden(m):
    """a heavy that floats behind a shield"""
    m.paint(DARK, .6, .85)
    m.lathe([(.05, -.95), (.16, -.80), (.20, -.55), (.14, -.42), (.25, -.30), (.30, -.05), (.30, .12)], "hull", 16, crease=30)
    m.paint((.10, .16, .26), 0, .8)
    m.loft([(-.34, .30, .24, 0, .42, 3), (-.26, .42, .33, 0, .42, 3.5), (.10, .46, .36, 0, .42, 4), (.28, .38, .28, 0, .40, 3.5), (.32, .33, .24, 0, .40, 3.2)], "hull", 24, crease=(1, 3))
    m.paint(STEEL, 1, .6)
    m.torus(.31, .035, "hull", 20, 8); m.g[-1]["p"][..., 1] += .08
    with m.push(move(0, .90, .05)):
        m.paint(DARK, .5, .8); m.loft([(-.16, .10, .10, 0, 0, 3), (-.10, .15, .13, 0, 0, 3), (.12, .14, .125, 0, 0, 3), (.18, .11, .10, 0, 0, 3)], "hull", 16, crease=(1, 2))
        m.paint((1, .16, .03), 0, 6.5); m.box(-.10, -.02, .17, .10, .02, .195, "hull", .006, skip="z")
        m.paint(STEEL, 1, .6); m.pipe((.09, .10, -.05), (.12, .32, -.10), .006, "hull", 5)
    for s in (-1, 1):
        m.paint(WHITE, 0, .85)
        with m.push(move(s * .56, .58, 0)):
            m.loft([(-.24, .10, .12, 0, 0, 3), (-.18, .16, .19, 0, 0, 3.5), (.16, .16, .19, 0, 0, 3.5), (.24, .10, .13, 0, 0, 3)], "hull", 16, crease=(1, 2))
        m.paint(GUN, .9, .8)
        m.pipe((s * .56, .42, .02), (s * .60, .10, .16), .06, "hull", 10)
        with m.push(move(s * .60, .08, .16)):
            m.lathe([(.05, -.08), (.085, -.05), (.085, .05), (.05, .08)], "hull", 12, crease=30, caps=True)
            m.box(-.075, -.09, 0, .075, .07, .34, "hull", .02)
            m.paint(STEEL, 1, .5)
            for k in (-.035, .035): m.pipe((k, -.01, .30), (k, -.01, .62), .022, "hull", 9)
    m.paint((.25, .75, 1), 0, 4.5)
    m.lathe([(.055, -.955), (.12, -.86)], "hull", 14); m.lathe([(.06, -.955), (.001, -.945)], "hull", 14)
    m.box(-.18, .56, .318, .18, .585, .34, "hull", .005, skip="z")


@part
def shield(m):                      # the warden's: curved, facing +z
    m.paint(STEEL, 1, .42)
    with m.push(move(0, 0, -1.0)):
        with m.push(rot("x", 0)):
            for y0, y1, r in ((-.72, -.30, 1.0), (-.28, .28, 1.03), (.30, .72, 1.0)):
                with m.push(move(0, 0, 0)):
                    m.lathe([(r - .05, y0), (r, y0 + .02), (r, y1 - .02), (r - .05, y1)], "hull", 14, a0=-33, a1=33, crease=30)
                    m.lathe([(r - .05, y1), (r - .05, y0)], "hull", 14, a0=-33, a1=33)
            m.paint(ORANGE, 0, .8); m.lathe([(1.03, -.06), (1.045, -.05), (1.045, .05), (1.03, .06)], "hull", 14, a0=-20, a1=20, crease=30)
    m.paint(GUN, .9, .8)
    for s in (-1, 1): m.box(s * .30 - .03, -.62, -.12, s * .30 + .03, .62, -.05, "hull", .015)


@part
def mine(m):
    """a seeker: a ball of iron with studs"""
    m.paint(GUN, .95, .75)
    th = [math.radians(a) for a in range(-90, 91, 15)]
    m.lathe([(max(.001, .19 * math.cos(a)), .19 * math.sin(a)) for a in th], "hull", 18)
    m.paint(STEEL, 1, .5); m.torus(.19, .018, "hull", 24, 6)
    m.paint((1, .16, .03), 0, 6.0)
    for y in (-.075, .075): m.torus(.176, .007, "hull", 24, 4); m.g[-1]["p"][..., 1] += y
    for d in [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)] + [(a * .577, b * .577, c * .577) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]:
        m.paint(STEEL, 1, .55); d = V(*d); a, b = d * .18, d * .255
        m.pipe(a, d * .225, .032, "hull", 8)
        y = d; x = unit([y[1], y[2], y[0]] - y * float(y @ V(y[1], y[2], y[0]))) if abs(abs(y).max() - .577) > .01 else unit(V(1, -1, 0) * V(y[0], y[1], 0) * 1.)
        m.pipe(d * .222, d * .27, .018, "hull", 6)


@part
def boss_body(m):
    """ATLAS: the reactor's keeper"""
    m.paint((.09, .10, .12), .7, .75)
    m.lathe([(.25, -1.75), (.45, -1.6), (.62, -1.2), (.50, -1.0), (.95, -.72), (1.18, -.28), (1.22, .10), (1.10, .55), (.78, .92), (.40, 1.10), (.10, 1.15)], "hull", 28, crease=24, caps=True)
    m.paint(STEEL, 1, .5)
    for y, r in ((-.98, .56), (.30, 1.20), (.80, .92)): m.torus(r, .045, "hull", 32, 8); m.g[-1]["p"][..., 1] += y
    m.paint(ORANGE, 0, .8)
    for i in range(12):
        with m.push(rot("y", i * 30 + 15)): m.box(-.09, .36, 1.02, .09, .52, 1.20, "hull", .03)
    # the face
    m.paint(GUN, .9, .7)
    with m.push(move(0, -.05, 1.0), rot("x", 90)):
        m.lathe([(.50, 0), (.50, .22), (.44, .30), (.36, .30), (.33, .18), (.001, .16)], "hull", 24, crease=30)
        m.paint(STEEL, 1, .45); bolts(m, .47, .235, 10, .022)
    m.paint((.25, .75, 1), 0, 4.5)
    for i in range(6):
        with m.push(rot("y", 60 * i + 30)): m.box(-.05, -.55, 1.03, .05, -.38, 1.10, "hull", .01)
    m.lathe([(.26, -1.76), (.42, -1.63)], "hull", 20)
    for s in (-1, 1):
        m.paint((.09, .10, .12), .7, .75)
        m.box(min(s * 1.05, s * 1.62), -.10, -.16, max(s * 1.05, s * 1.62), .16, .16, "hull", .05)


@part
def boss_eye(m):
    m.paint((1, .17, .03), 0, 8.5)
    with m.push(rot("x", 90)): m.lathe([(.30, 0), (.27, .07), (.16, .13), (.001, .15)], "hull", 20)


@part
def boss_plate(m):                  # one of six, facing +z, at 1.5 m
    m.paint(WHITE, 0, .75)
    for y0, y1, r0, r1 in ((-.78, -.02, 1.34, 1.52), (.02, .80, 1.52, 1.26)):
        m.lathe([(r0 - .10, y0), (r0, y0 + .03), (r1, y1 - .03), (r1 - .10, y1)], "hull", 10, a0=-25, a1=25, crease=30)
        m.lathe([(r1 - .10, y1), (r0 - .10, y0)], "hull", 10, a0=-25, a1=25)
        for a in (-25, 25):
            t = math.radians(a); d = V(math.sin(t), 0, math.cos(t)); u = V(0, 1, 0)
            q = [d * (r0 - .10) + u * y0, d * r0 + u * (y0 + .03), d * r1 + u * (y1 - .03), d * (r1 - .10) + u * y1]
            m.quad(*q, "hull", n=V(math.cos(t), 0, -math.sin(t)) * (1 if a > 0 else -1))
    m.paint(ORANGE, 0, .8); m.lathe([(1.50, -.10), (1.545, -.06), (1.545, .06), (1.50, .10)], "hull", 10, a0=-22, a1=22, crease=30)
    m.paint(GUN, .9, .7); m.box(-.20, -.30, 1.18, .20, .30, 1.40, "hull", .04)


@part
def boss_gun(m):                    # hangs at the shoulder, turns; barrels to +z
    m.paint(GUN, .9, .75)
    m.lathe([(.18, -.30), (.27, -.22), (.27, .22), (.18, .30)], "hull", 16, crease=30, caps=True)
    m.paint((.09, .10, .12), .7, .75); m.box(-.20, -.20, .10, .20, .20, .72, "hull", .05)
    m.paint(ORANGE, 0, .8); m.box(-.21, .10, .20, .21, .17, .62, "hull", .015)
    m.paint(STEEL, 1, .5)
    for a in range(4):
        x, y = .095 * math.cos(a * 1.5708 + .785), .095 * math.sin(a * 1.5708 + .785)
        m.pipe((x, y, .68), (x, y, 1.32), .042, "hull", 10)
    m.paint(GUN, .9, .8)
    for z in (.92, 1.22):
        with m.push(move(0, 0, z), rot("x", 90)): m.lathe([(.15, -.03), (.165, -.02), (.165, .02), (.15, .03)], "hull", 16, crease=30, caps=True)


@part
def gun(m):
    """what you carry: a rail rifle with a coil round its muzzle"""
    m.paint((.13, .135, .15), .55, .9)
    m.loft([(-.30, .028, .040, 0, -.01, 4), (-.27, .034, .050, 0, -.01, 4.5), (-.05, .036, .056, 0, 0, 5), (.10, .036, .052, 0, 0, 5), (.16, .030, .042, 0, .004, 5)], "hull", 20, crease=(1, 3))
    m.paint(WHITE, 0, .75)
    m.loft([(-.24, .0375, .022, 0, .032, 5), (-.22, .041, .026, 0, .033, 5), (.06, .041, .026, 0, .031, 5), (.115, .032, .018, 0, .026, 5)], "hull", 20, crease=(1, 2))
    m.paint(ORANGE, 0, .75); m.box(-.0425, .018, -.10, .0425, .026, .03, "hull", .003)
    m.paint(STEEL, 1, .45)
    # two rails, the slot between them lit
    for s in (-1, 1): m.box(s * .017 - .008, -.008, .12, s * .017 + .008, .026, .50, "hull", .004)
    m.paint((.13, .135, .15), .7, .8); m.box(-.026, -.030, .12, .026, -.010, .44, "hull", .006)
    for z in (.20, .28, .36, .44): m.box(-.030, -.014, z, .030, .032, z + .018, "hull", .004)
    m.paint((.25, .75, 1), 0, 4.0); m.box(-.006, .0, .14, .006, .014, .47, "hull", .002)
    # sight, grip, cell
    m.paint(GUN, .9, .8); m.box(-.012, .058, -.16, .012, .078, .02, "hull", .004); m.box(-.018, .076, -.13, .018, .112, -.09, "hull", .005)
    m.paint((.2, .9, 1), 0, 2.1); m.box(-.009, .086, -.1305, .009, .1, -.1285, "hull", 0)
    m.paint((.05, .05, .055), 0, 1.4)
    with m.push(move(0, -.04, -.18), rot("x", 16)): m.box(-.018, -.13, -.03, .018, 0, .03, "hull", .010)
    m.paint((.25, .75, 1), 0, 2.9); m.box(-.0375, -.032, -.20, .0375, -.012, -.08, "hull", .003)
    m.paint(DARK, .5, .8); m.box(-.024, -.105, -.02, .024, -.045, .07, "hull", .008)


@part
def prong(m):                       # one of three round the muzzle; hinge at the origin, along +z
    m.paint(STEEL, 1, .45)
    m.loft([(-.01, .010, .010), (.03, .013, .012, 0, .004, 3), (.09, .011, .010, 0, .010, 3), (.15, .006, .005, 0, 0, 3)], "hull", 10)
    m.paint(ORANGE, 0, .8); m.box(-.0135, .008, .03, .0135, .018, .08, "hull", .003)
    m.paint((.25, .75, 1), 0, 5.0); m.box(-.004, -.012, .05, .004, -.004, .13, "hull", .001)


@part
def coil(m):                        # turns round the muzzle
    m.paint((.50, .24, .10), 1, .55)
    with m.push(rot("x", 90)):
        for i in range(4): m.torus(.044, .0055, "hull", 24, 6); m.g[-1]["p"][..., 2] += i * .011
    m.paint(GUN, .9, .8)
    for i in range(3):
        with m.push(rot("z", i * 120)): m.box(-.008, .040, -.012, .008, .056, .046, "hull", .003)


@part
def slug(m):                        # what they shoot: .16 long
    m.paint(STEEL, 1, .45)
    m.loft([(-.08, .020, .020), (-.07, .030, .030), (.02, .030, .030), (.06, .018, .018), (.085, .003, .003)], "hull", 10, crease=(1,))
    m.paint((1, .42, .10), 0, 5.5); m.loft([(-.035, .032, .032), (-.015, .032, .032)], "hull", 10)


@part
def cell(m):                        # a fuel cell: goes up when hit
    m.paint(RED, 0, .75)
    m.lathe([(.26, .10), (.28, .14), (.28, .82), (.26, .86)], "hull", 18, crease=30)
    m.paint(STEEL, 1, .5); m.lathe([(.29, 0), (.29, .10), (.24, .12)], "hull", 18, crease=30); m.lathe([(.24, .84), (.29, .86), (.29, .95), (.18, .97), (.16, 1.02), (.001, 1.02)], "hull", 18, crease=30)
    m.paint((1, .52, .03), 0, 1); m.lathe([(.283, .40), (.283, .56)], "hull", 18)
    m.paint((1, .30, .05), 0, 4.0); m.lathe([(.284, .62), (.284, .645)], "hull", 18); m.lathe([(.284, .31), (.284, .335)], "hull", 18)
    m.paint(GUN, .9, .8)
    for i in range(3):
        with m.push(rot("y", i * 120)): m.box(-.03, .06, .27, .03, .90, .31, "hull", .01)


@part
def medkit(m):                      # repairs
    m.paint(WHITE, 0, .8); m.box(-.16, -.10, -.10, .16, .10, .10, "hull", .03)
    m.paint((.15, 1, .45), 0, 4.5); m.box(-.06, -.02, .098, .06, .02, .106, "hull", .003); m.box(-.02, -.06, .098, .02, .06, .106, "hull", .003); m.box(-.06, -.02, -.106, .06, .02, -.098, "hull", .003); m.box(-.02, -.06, -.106, .02, .06, -.098, "hull", .003)


@part
def door(m):                        # one leaf: 1.5 wide from the origin to -x, 3 high
    m.paint(WHITE, 0, 1)
    m.box(-1.5, 0, -.07, 0, 3, .07, "hull", .02, skip="xXyY") if False else None
    m.paint((.42, .44, .47), 0, 1); m.box(-1.5, 0, -.06, 0, 3, .06, "hull", .012)
    m.paint((.20, .21, .24), .3, 1)
    for y0, y1 in ((.12, .95), (1.05, 1.95), (2.05, 2.88)):
        for s in (-1, 1): m.box(-1.42, y0, min(.05 * s, .095 * s), -.16, y1, max(.05 * s, .095 * s), "hull", .03)
    m.paint((.9, .42, .03), 0, 1)
    for s in (-1, 1): m.box(-.13, .05, min(.05 * s, .085 * s), -.02, 2.95, max(.05 * s, .085 * s), "hull", .012)


def shard(seed):                    # wreckage: a bent bit of plate
    r = random.Random(seed); m = Mesh()
    n = r.choice((4, 5, 5, 6)); R = r.uniform(.09, .17); t = r.uniform(.008, .02)
    P = []
    for i in range(n):
        a = 6.283 * (i + r.uniform(-.3, .3)) / n; q = R * r.uniform(.55, 1.1)
        P.append((q * math.cos(a), r.uniform(-.035, .035), q * math.sin(a)))
    c = V(0, r.uniform(.01, .04), 0)
    col = r.choice((ORANGE, WHITE, WHITE, GUN))
    for i in range(n):
        a, b = V(*P[i]), V(*P[(i + 1) % n])
        m.paint(col, .9 if col is GUN else 0, .9); m.quad(b, a, c, c, "hull", n=unit(__import__("numpy").cross(a - b, c - b)) * 1.)
        m.paint(STEEL, 1, .6); d = V(0, t, 0)
        m.quad(a - d, b - d, c - d, c - d, "hull"); m.quad(a, b, b - d, a - d, "hull")
    return m


for i in range(6): PARTS["shard%d" % i] = shard(40 + i)


@part
def junk(m):                        # ... and a bit of machine
    m.paint(GUN, .9, .8); m.lathe([(.05, -.10), (.08, -.08), (.08, .06), (.05, .09)], "hull", 10, crease=30, caps=True)
    m.paint(STEEL, 1, .5); m.pipe((0, 0, .04), (.05, .03, .24), .018, "hull", 7); m.pipe((.02, 0, -.05), (-.05, .08, -.18), .012, "hull", 6)
    m.paint(ORANGE, 0, .9); m.box(-.10, -.03, -.03, -.05, .05, .05, "hull", .008)


@part
def ring(m):                        # round the reactor's heart: 1 m radius
    m.paint(STEEL, 1, .4); m.torus(1.0, .05, "hull", 48, 8)
    m.paint(GUN, .9, .7)
    for i in range(8):
        with m.push(rot("y", i * 45)): m.box(-.10, -.085, .93, .10, .085, 1.08, "hull", .025)
    m.paint((.25, .75, 1), 0, 5); m.torus(.945, .012, "hull", 48, 4)


@part
def sphere(m):                      # the heart itself
    m.lathe([(max(.001, math.cos(math.radians(a))), math.sin(math.radians(a))) for a in range(-90, 91, 9)], "hull", 40)


if __name__ == "__main__":
    for k, m in PARTS.items():
        a = m.arrays(); print("%-14s %5d" % (k, sum(len(t) for t in a["tri"].values())))
