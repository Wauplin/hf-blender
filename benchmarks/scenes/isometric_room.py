"""Isometric diorama: a cutaway florist's workshop, crowded with procedural plants, pots and tools.

Cost driver: many small objects and soft indirect light (sun patch + sky + warm lamps), a mid-size scene.
"""

import math

import _common as C
from mathutils import Vector

SAMPLES = 192
R, WH, WT = 2.3, 3.1, 0.14  # half room, wall height, wall thickness


class Kit:
    def __init__(k, rnd):
        k.r = rnd
        greens = ("#3E7D3A", "#5B9A45", "#2F6B4A", "#7FAF4F", "#4C8A5E", "#90B86A")
        k.leaf = [C.mat(f"Leaf {i}", c, 0.42, vary=0.12, subsurface_weight=0.0, sheen_weight=0.1) for i, c in enumerate(greens)]
        k.stem = C.mat("Stem", "#4E7A35", 0.6)
        k.bark = C.mat("Bark", "#7A5A40", 0.85, bump=(30, 0.4))
        k.soil = C.mat("Soil", "#3B2A20", 0.95, bump=(60, 0.6))
        k.pots = [C.mat("Pot " + c, c, 0.55 if i < 3 else 0.28, bump=(40, 0.05)) for i, c in enumerate(("#C8643C", "#D98255", "#B5532F", "#F1E6D6", "#E9B44C", "#4F8A8B", "#E58F8A", "#2F4858"))]
        k.petal = [C.mat("Petal " + c, c, 0.5, vary=0.08) for c in ("#F25C54", "#F7B2BD", "#FFD166", "#FF9B54", "#B07BC9", "#FFF4E4")]
        k.wood = C.mat("Oak", "#C58F5A", 0.5, bump=(14, 0.12), vary=0.1)
        k.dark = C.mat("Walnut", "#7B4B2E", 0.5, bump=(14, 0.12))
        k.white = C.mat("Enamel", "#F6F1E7", 0.3)
        k.metal = C.mat("Zinc", "#B9C2C4", 0.35, 1.0, bump=(20, 0.1))
        k.brass = C.mat("Brass", "#D9A648", 0.25, 1.0)
        k.black = C.mat("Iron", "#2B2D33", 0.45, 0.4)
        k.green = C.mat("Bottle green", "#2F5D50", 0.4)

    def pot(k, g, r, h, m=None, style=None):
        r0 = k.r
        m = m or r0.choice(k.pots)
        s = r0.randrange(3) if style is None else style
        if s == 0:  # classic with rim
            p = [(0, 0), (r * 0.68, 0), (r * 0.92, h * 0.76), (r * 1.06, h * 0.76), (r * 1.06, h), (r * 0.94, h), (r * 0.9, h * 0.86), (0, h * 0.86)]
        elif s == 1:  # bowl
            p = [(0, 0), (r * 0.5, 0), (r * 0.8, h * 0.18), (r * 1.02, h * 0.5), (r * 1.0, h * 0.8), (r * 0.9, h), (r * 0.82, h), (r * 0.86, h * 0.85), (0, h * 0.85)]
        else:  # cylinder
            p = [(0, 0), (r * 0.86, 0), (r * 0.9, h * 0.04), (r * 0.94, h), (r * 0.84, h), (r * 0.83, h * 0.86), (0, h * 0.86)]
        g.lathe(p[:-1], m, 28)
        g.lathe([(r * 0.86, h * 0.86), (0, h * 0.88)], k.soil, 28)
        return h * 0.86

    def plant(k, kind, size=1.0, pot=True, pm=None):
        """One potted plant as a single mesh; `size` ~ pot radius in decimetres."""
        g, rr = C.Geo(), k.r
        pr = 0.1 * size
        z = k.pot(g, pr, pr * rr.uniform(1.5, 2.0), pm) if pot else 0.0
        L = rr.choice(k.leaf)
        L2 = rr.choice(k.leaf)
        U, s = rr.uniform, size
        if kind == "rosette":
            for i in range(26):
                t = i / 26
                g.leaf(s * U(0.2, 0.3) * (1 - 0.35 * t), 0.07 * s, L if i % 3 else L2, (0, 0, z), i * 2.4, 0.35 + 1.0 * t, U(0.7, 1.5))
        elif kind == "snake":
            for i in range(11):
                g.leaf(s * U(0.28, 0.5), 0.055 * s, L, (U(-1, 1) * pr * 0.4, U(-1, 1) * pr * 0.4, z), U(0, 6.28), U(1.35, 1.55), U(0.0, 0.25), tip=0.45)
        elif kind == "bush":
            for i in range(150):
                a, b = U(0, C.TAU), math.asin(U(-0.35, 1))
                q = 0.17 * s * U(0.75, 1.05)
                p = (q * math.cos(a) * math.cos(b), q * math.sin(a) * math.cos(b), z + 0.15 * s + q * math.sin(b))
                g.leaf(0.075 * s, 0.045 * s, L if i % 4 else L2, p, a + U(-0.6, 0.6), b + U(-0.4, 0.5), 0.8, 3)
            g.ball(0.135 * s, L2, (0, 0, z + 0.15 * s), seg=12, rings=6)
        elif kind == "flowers":
            pt = rr.choice(k.petal)
            for i in range(9):
                a, d = U(0, C.TAU), U(0.1, 1)
                h = s * U(0.22, 0.36)
                e = Vector((math.cos(a) * d * 0.14 * s, math.sin(a) * d * 0.14 * s, z + h))
                g.tube([(e.x * 0.3 * j / 4 + e.x * 0.7 * (j / 4) ** 2, e.y * (0.3 * j / 4 + 0.7 * (j / 4) ** 2), z + h * j / 4) for j in range(5)], 0.004 * s, k.stem, 5)
                k.bloom(g, e, 0.05 * s, pt, a)
            for i in range(16):
                g.leaf(s * U(0.12, 0.2), 0.035 * s, L, (0, 0, z), U(0, 6.28), U(0.5, 1.2), 0.9, 4)
        elif kind == "cactus":
            h = s * U(0.18, 0.34)
            prof = [(0.075 * s * math.sin(math.pi * min(1, 0.22 + 0.8 * t)) ** 0.5 if t < 1 else 0, z - 0.01 + h * t) for t in (j / 10 for j in range(11))]
            g.lathe(prof, L, 60, wob=lambda a: 1 + 0.1 * math.cos(a * 12))
            k.bloom(g, Vector((0, 0, z + h)), 0.035 * s, rr.choice(k.petal), 0)
            g.ball(0.04 * s, L, (0.075 * s, 0, z + h * 0.6), (1, 1, 1.5), seg=16, rings=8)
        elif kind == "trailing":
            for i in range(13):
                a = i * 2.4
                n, ln = 12, s * U(0.35, 0.95)
                pts = []
                for j in range(n + 1):
                    t = j / n
                    rad = pr * (0.3 + 1.05 * min(1, t * 3)) + 0.05 * s * math.sin(t * 5 + i)
                    pts.append((rad * math.cos(a + 0.4 * t), rad * math.sin(a + 0.4 * t), z + 0.04 * s * math.sin(min(1, t * 3) * math.pi) - ln * max(0, t - 0.22) ** 1.1))
                g.tube(pts, 0.003 * s, k.stem, 4)
                for j, p in enumerate(pts[1:]):
                    g.leaf(0.075 * s, 0.055 * s, L if (i + j) % 3 else L2, p, a + (1.0 if j % 2 else -1.0), U(-0.3, 0.4), 0.9, 3)
            for i in range(14):
                g.leaf(0.11 * s, 0.07 * s, L, (0, 0, z), i * 2.4, U(0.3, 1.3), 1.0, 4)
        elif kind == "monstera":
            for i in range(13):
                a, h, d = i * 2.4 + U(-0.2, 0.2), s * U(0.28, 0.75), s * U(0.14, 0.33)
                e = (d * math.cos(a), d * math.sin(a), z + h)
                g.tube([(e[0] * t**1.6, e[1] * t**1.6, z + h * t) for t in (j / 6 for j in range(7))], 0.006 * s, k.stem, 6)
                g.leaf(s * U(0.24, 0.34), s * U(0.2, 0.27), L if i % 3 else L2, e, a, U(-0.1, 0.4), 1.0, 8, fold=0.3, tip=0.5)
        elif kind == "olive":
            top = z + 0.95 * s
            g.tube([(0.02 * s * math.sin(t * 5), 0.02 * s * math.cos(t * 4), z + (top - z) * t) for t in (j / 8 for j in range(9))], 0.022 * s, k.bark, 10, r_end=0.012 * s)
            for i in range(420):
                a, b = U(0, C.TAU), math.asin(U(-0.7, 1))
                q = 0.3 * s * U(0.45, 1.0) * (1 + 0.12 * math.sin(3 * a + 5 * b))
                p = (q * math.cos(a) * math.cos(b), q * math.sin(a) * math.cos(b), top + 0.1 * s + q * math.sin(b))
                g.leaf(0.095 * s, 0.026 * s, L if i % 4 else L2, p, a + U(-1, 1), b + U(-0.6, 0.6), 0.5, 2)
        return g

    def bloom(k, g, p, r, pt, a):
        for ring, (n, el, q) in enumerate(((7, 0.35, 1.0), (6, 0.85, 0.8), (4, 1.25, 0.55))):
            for i in range(n):
                g.leaf(r * 1.25 * q, r * 0.95 * q, pt, p, a + ring * 0.4 + C.TAU * i / n, el, -0.5, 3, fold=0.35, tip=0.8)
        g.ball(r * 0.28, k.pots[4], tuple(p + Vector((0, 0, r * 0.12))), seg=8, rings=5)


def swing(o, ctx, amp, phase, cycles=2, base=(0, 0, 0)):
    C.bake(o, "rotation_euler", lambda t: (base[0] + amp * math.sin(C.TAU * cycles * t + phase), base[1] + 0.6 * amp * math.sin(C.TAU * cycles * t + phase + 1.1), base[2]), ctx, 3)


def build(ctx):
    rnd = C.rng(ctx, 3)
    k = Kit(rnd)
    U = rnd.uniform
    C.setup(ctx, exposure=0.1, max_bounces=8, diffuse_bounces=5, glossy_bounces=3, transmission_bounces=6, caustics_reflective=False, caustics_refractive=False)
    C.world("#CFE3F5", 0.75, camera_color="#E9C9B1")

    wall = C.mat("Sage plaster", "#A9BFA0", 0.8, bump=(18, 0.08))
    wain = C.mat("Panelling", "#5E8672", 0.45)
    base = C.mat("Base", "#F3E3D0", 0.6)
    edge = C.mat("Wall edge", "#F4E9DA", 0.6)
    tiles = [C.mat("Tile a", "#EFE2CC", 0.3, vary=0.04), C.mat("Tile b", "#C97B5A", 0.35, vary=0.08)]
    paper = C.mat("Kraft paper", "#C99F6B", 0.75)
    glow = C.emit("Bulb", "#FFC98A", 14)

    # ---- shell
    o = 2 * R + WT
    C.Geo().prism(C.rounded_rect(o + 0.5, o + 0.5, 0.22, 10), 0.34, base, (-WT / 2, WT / 2, -0.4)).obj("Plinth", bevel=0.04, segments=4)
    C.Geo().box((o, o, 0.06), edge, (-WT / 2, WT / 2, -0.05)).obj("Slab")
    n = 11
    ts = 2 * R / n
    g = [C.Geo(), C.Geo()]
    for i in range(n):
        for j in range(n):
            g[(i + j) % 2].box((ts - 0.012, ts - 0.012, 0.03), tiles[(i + j) % 2], (-R + ts * (i + 0.5), -R + ts * (j + 0.5), -0.012))
    for q in g:
        q.obj("Tiles", bevel=0.005)
    # back wall and left wall with a big window
    C.Geo().box((o, WT, WH), wall, (-WT / 2, R + WT / 2, WH / 2)).obj("Back wall")
    wy, ww, z0, z1 = -0.25, 2.5, 1.05, 2.6
    g = C.Geo()
    y0, y1 = wy - ww / 2, wy + ww / 2
    x = -R - WT / 2
    g.box((WT, y0 + R, WH), wall, (x, (-R + y0) / 2, WH / 2)).box((WT, R - y1, WH), wall, (x, (y1 + R) / 2, WH / 2))
    g.box((WT, ww, z0), wall, (x, wy, z0 / 2)).box((WT, ww, WH - z1), wall, (x, wy, (WH + z1) / 2))
    g.obj("Window wall")
    g = C.Geo().box((o + 0.02, WT + 0.02, 0.05), edge, (-WT / 2, R + WT / 2, WH + 0.025)).box((WT + 0.02, 2 * R + 0.01, 0.05), edge, (x, -0.005, WH + 0.025))
    g.box((WT + 0.02, 0.05, WH + 0.05), edge, (x, -R - 0.025, WH / 2 + 0.025)).box((0.05, WT + 0.02, WH + 0.05), edge, (R + 0.025, R + WT / 2, WH / 2 + 0.025))
    g.obj("Cut edge", bevel=0.01)
    g = C.Geo()
    fr = 0.07
    for yy in (y0, y1):
        g.box((0.18, fr, z1 - z0 + fr), k.white, (x, yy, (z0 + z1) / 2))
    for zz in (z0, z1):
        g.box((0.2, ww + fr, fr), k.white, (x, wy, zz))
    for i in range(1, 5):
        g.box((0.05, 0.03, z1 - z0), k.white, (x, y0 + ww * i / 5, (z0 + z1) / 2))
    for i in range(1, 3):
        g.box((0.05, ww, 0.03), k.white, (x, wy, z0 + (z1 - z0) * i / 3))
    g.box((0.3, ww + 0.2, 0.04), k.white, (-R + 0.06, wy, z0 - 0.01))
    g.obj("Window frame", bevel=0.008)
    # panelling
    g = C.Geo()
    for i in range(31):
        c = -R + 0.075 + i * (2 * R - 0.15) / 30
        g.box((0.135, 0.03, 0.92), wain, (c, R - 0.015, 0.46)).box((0.03, 0.135, 0.92), wain, (-R + 0.015, c, 0.46))
    g.box((2 * R, 0.06, 0.05), wain, (0, R - 0.03, 0.94)).box((0.06, 2 * R, 0.05), wain, (-R + 0.03, 0, 0.94))
    g.box((2 * R, 0.05, 0.12), k.white, (0, R - 0.025, 0.06)).box((0.05, 2 * R, 0.12), k.white, (-R + 0.025, 0, 0.06))
    g.obj("Panelling", bevel=0.007)

    # ---- timber frame with lamps and hanging pots
    g = C.Geo().box((2 * R + 0.1, 0.14, 0.16), k.wood, (0.02, 0.35, WH - 0.12)).box((0.14, 0.14, WH - 0.2), k.wood, (R - 0.07, 0.35, (WH - 0.2) / 2))
    g.box((0.62, 0.08, 0.1), k.wood, (R - 0.33, 0.35, WH - 0.42), (0, math.radians(45), 0))
    g.obj("Timber frame", bevel=0.015)
    for i, (x_, dz) in enumerate(((-0.95, 0.75), (0.75, 0.9))):
        p = C.add_obj("Lamp pivot", None, (x_, 0.35, WH - 0.2))
        g = C.Geo().cyl(0.008, dz, k.black, (0, 0, -dz), seg=8).cyl(0.035, 0.1, k.brass, (0, 0, -dz - 0.02), seg=20)
        shade = [(0.045, -dz - 0.02), (0.07, -dz - 0.05), (0.15, -dz - 0.1), (0.25, -dz - 0.2), (0.27, -dz - 0.22), (0.262, -dz - 0.222), (0.24, -dz - 0.2), (0.14, -dz - 0.11), (0.04, -dz - 0.06)]
        g.lathe(shade, k.pots[4] if i else k.pots[5], 48)
        g.ball(0.055, glow, (0, 0, -dz - 0.15), seg=20, rings=10)
        g.obj("Lamp", parent=p)
        l = C.light("POINT", (0, 0, -dz - 0.24), 16, "#FFB868", 0.06, name="Lamp light")
        l.parent = p
        swing(p, ctx, 0.035, i * 1.7)
    for i, (x_, dz, sz) in enumerate(((-1.75, 0.45, 1.35), (-0.1, 0.3, 1.25), (1.55, 0.6, 1.3))):
        p = C.add_obj("Hanger", None, (x_, 0.35, WH - 0.2))
        h = k.plant("trailing", sz)
        h.obj("Hanging plant", (0, 0, -dz - 0.2), parent=p)
        g = C.Geo()
        for a in range(3):
            a = a * C.TAU / 3
            g.tube([(0, 0, 0), (0.105 * sz * math.cos(a), 0.105 * sz * math.sin(a), -dz - 0.02), (0.1 * sz * math.cos(a), 0.1 * sz * math.sin(a), -dz - 0.18)], 0.004, k.white, 5)
        g.obj("Cords", parent=p)
        swing(p, ctx, 0.05, i * 2.1 + 0.6)

    # ---- door on the back wall
    dx, dw, dh = -1.55, 0.86, 1.55
    arch = [(-dw / 2, 0), (dw / 2, 0)] + [(dw / 2 * math.cos(a), dh + dw / 2 * math.sin(a)) for a in (math.pi * i / 24 for i in range(25))]
    arch2 = [(x_ * 1.2, z_ + (0.09 if z_ > 0 else 0)) for x_, z_ in arch]
    up = (math.pi / 2, 0, 0)
    C.Geo().prism(arch2, 0.07, k.white).obj("Door frame", (dx, R, 0), up, bevel=0.01)
    C.Geo().prism(arch, 0.05, k.green).obj("Door", (dx, R - 0.05, 0), up, bevel=0.01)
    g = C.Geo()
    for i in range(1, 5):
        g.box((0.008, 0.01, dh + 0.2), k.black, (dx - dw / 2 + dw * i / 5, R - 0.1, (dh + 0.2) / 2 + 0.03))
    g.cyl(0.21, 0.03, k.brass, (dx, R - 0.09, 1.52), up, 48).cyl(0.175, 0.035, C.emit("Porthole", "#CFE8F2", 1.1), (dx, R - 0.09, 1.52), up, 48)
    g.box((0.35, 0.012, 0.014), k.brass, (dx, R - 0.127, 1.52)).box((0.014, 0.012, 0.35), k.brass, (dx, R - 0.127, 1.52))
    g.ball(0.035, k.brass, (dx + 0.32, R - 0.14, 0.95)).box((0.05, 0.02, 0.14), k.brass, (dx + 0.32, R - 0.105, 0.95))
    g.obj("Door fittings")
    C.Geo().box((0.95, 0.5, 0.025), C.mat("Mat", "#A8784A", 0.95, bump=(90, 0.8)), (dx, R - 0.42, 0.014)).obj("Doormat", bevel=0.01)

    # ---- shelves on the back wall
    sx0, sx1 = -0.72, 1.98
    g = C.Geo()
    levels = [0.55, 1.08, 1.6, 2.12]
    for z in levels:
        g.box((sx1 - sx0, 0.34, 0.04), k.wood, ((sx0 + sx1) / 2, R - 0.2, z))
    for x_ in (sx0 + 0.03, (sx0 + sx1) / 2, sx1 - 0.03):
        g.box((0.05, 0.05, 2.2), k.wood, (x_, R - 0.06, 1.1)).box((0.05, 0.05, 2.2), k.wood, (x_, R - 0.34, 1.1))
    g.obj("Shelves", bevel=0.006)
    kinds = ["rosette", "snake", "bush", "flowers", "cactus", "trailing", "flowers", "rosette"]
    q = 0
    for li, z in enumerate(levels):
        x_ = sx0 + 0.18
        while x_ < sx1 - 0.14:
            if any(abs(x_ - p_) < 0.09 for p_ in ((sx0 + sx1) / 2,)):
                x_ += 0.12
            sz = U(0.72, 0.98)
            kd = kinds[(q * 3 + li) % len(kinds)]
            q += 1
            ob = k.plant(kd, sz).obj("Shelf plant", (x_, R - 0.2 + U(-0.03, 0.02), z + 0.02), (0, 0, U(0, 6.28)))
            if li == 3:
                ob.scale = (1.15,) * 3
            x_ += 0.115 * sz * 2 + U(0.06, 0.13)
    g = C.Geo()  # crates and tins on the floor under the shelves
    for i in range(3):
        cx = sx0 + 0.42 + i * 0.86
        for z in (0.06, 0.2, 0.34):
            for s_ in (-1, 1):
                g.box((0.66, 0.02, 0.11), k.wood, (cx, R - 0.22 + s_ * 0.15, z + 0.02))
        for s_ in (-1, 1):
            g.box((0.02, 0.3, 0.4), k.wood, (cx + s_ * 0.33, R - 0.22, 0.21))
    g.obj("Crates", bevel=0.004)
    for i in range(9):
        g = C.Geo()
        k.pot(g, 0.08, 0.13, style=0)
        g.obj("Spare pot", (sx0 + 0.2 + (i % 3) * 0.22 + (i // 3) * 0.86, R - 0.22 + U(-0.05, 0.05), 0.3), (U(-0.5, 0.5), U(-0.5, 0.5), 0))
    # sign and bunting of dried flowers
    C.text("Sign", "FLORA", 0.36, k.brass, extrude=0.025, bevel=0.004, bold=0.008, loc=(0.64, R - 0.035, 2.72), rot=up)

    # ---- potting bench under the window
    g = C.Geo().box((0.62, 2.7, 0.06), k.wood, (-R + 0.34, wy, 0.86))
    for yy in (-1.25, 0, 1.25):
        for xx in (0.08, 0.6):
            g.box((0.06, 0.06, 0.83), k.dark, (-R + xx, wy + yy, 0.415))
    g.box((0.54, 2.6, 0.035), k.wood, (-R + 0.34, wy, 0.28))
    g.obj("Bench", bevel=0.008)
    for i in range(8):
        kd = ("bush", "flowers", "snake", "rosette", "flowers", "cactus", "bush", "flowers")[i]
        k.plant(kd, U(0.85, 1.15)).obj("Bench plant", (-R + 0.26 + 0.16 * (i % 2), wy - 1.17 + 0.335 * i, 0.89), (0, 0, U(0, 6)))
    for i in range(5):
        g = C.Geo()
        for j in range(1 + i % 3):
            g.at((0, 0, j * 0.055))
            k.pot(g, 0.13, 0.2, k.pots[i % 3], 0)
        g.obj("Pot stack", (-R + 0.32, wy - 1.05 + i * 0.52, 0.3))

    # ---- work table
    T = C.add_obj("Table", None, (0.35, -0.35, 0), (0, 0, 0.05))
    g = C.Geo().box((1.55, 0.8, 0.07), k.wood, (0, 0, 0.83))
    for a in (-1, 1):
        for b in (-1, 1):
            g.box((0.08, 0.08, 0.8), k.white, (a * 0.68, b * 0.31, 0.4))
    g.box((1.4, 0.66, 0.14), k.white, (0, 0, 0.73))
    g.box((0.4, 0.02, 0.1), k.wood, (-0.3, -0.335, 0.73)).box((0.4, 0.02, 0.1), k.wood, (0.3, -0.335, 0.73))
    g.ball(0.018, k.brass, (-0.3, -0.355, 0.73), seg=12, rings=6).ball(0.018, k.brass, (0.3, -0.355, 0.73), seg=12, rings=6)
    g.obj("Work table", parent=T, bevel=0.01)
    g = C.Geo().box((0.72, 0.5, 0.004), paper, (-0.28, -0.04, 0.868), (0, 0, 0.18))
    roll = C.Geo().cyl(0.045, 0.62, paper, (-0.62, 0.3, 0.912), (0, math.pi / 2, 0.02), 24).cyl(0.015, 0.7, k.white, (-0.66, 0.3, 0.912), (0, math.pi / 2, 0.02), 16)
    g.obj("Wrapping sheet", parent=T)
    roll.obj("Paper roll", parent=T)
    g = C.Geo()  # a bouquet lying on the paper
    for i in range(15):
        a = U(-0.24, 0.24)
        e = Vector((-0.28 - 0.27 * math.cos(a + 0.4), -0.04 - 0.36 * math.sin(a + 0.4) + 0.05, 0.93 + U(0, 0.07)))
        g.tube([(-0.02, 0.09, 0.885), tuple((Vector((-0.02, 0.09, 0.9)) + e) / 2), tuple(e)], 0.005, k.stem, 5)
        k.bloom(g, e, U(0.045, 0.06), k.petal[i % 6], U(0, 6))
        g.leaf(0.15, 0.04, k.leaf[i % 6], tuple(e * 0.6 + Vector((-0.02, 0.09, 0.9)) * 0.4), math.pi + a, 0.3, 0.6)
    g.obj("Bouquet", parent=T)
    g = C.Geo()
    for i, c in enumerate((0, 2, 3, 4)):
        m = k.petal[c]
        g.lathe([(0.02, 0), (0.05, 0), (0.05, 0.008), (0.035, 0.01), (0.035, 0.05), (0.05, 0.052), (0.05, 0.06), (0.02, 0.06)], m, 28, (0.2 + 0.12 * i, 0.28, 0.866 + (0.06 if i == 9 else 0)))
    g.obj("Ribbon spools", parent=T)
    g = C.Geo().lathe([(0, 0), (0.07, 0), (0.1, 0.09), (0.085, 0.2), (0.05, 0.26), (0.06, 0.3), (0.05, 0.3), (0.04, 0.26), (0, 0.25)], k.pots[5], 40)
    pz = 0.27
    for i in range(12):
        a, d = i * 2.4, 0.03 + 0.013 * i
        e = Vector((d * math.cos(a), d * math.sin(a), pz + U(0.18, 0.36)))
        g.tube([(0, 0, pz - 0.05), tuple(Vector((e.x * 0.35, e.y * 0.35, (pz + e.z) / 2))), tuple(e)], 0.005, k.stem, 5)
        k.bloom(g, e, U(0.05, 0.065), k.petal[(0, 1, 5)[i % 3]], a)
        g.leaf(0.17, 0.04, k.leaf[i % 3], (0, 0, pz), a + 0.5, 1.1, 1.0)
    g.obj("Vase", (0.5, 0.0, 0.866), parent=T)
    g = C.Geo()  # scissors
    for s_ in (-1, 1):
        g.box((0.16, 0.014, 0.006), k.metal, (0.06, 0, 0.004 + 0.003 * s_), (0, 0, s_ * 0.16))
        g.tube([(-0.055 + 0.03 * math.cos(a), -s_ * 0.03 + 0.022 * math.sin(a), 0.006) for a in (C.TAU * i / 16 for i in range(16))], 0.006, k.petal[0], 6, closed=True)
    g.obj("Scissors", (0.2, -0.22, 0.866), (0, 0, 0.7), parent=T)
    # stool
    g = C.Geo().cyl(0.19, 0.045, k.pots[4], (0, 0, 0.55), seg=40)
    for i in range(4):
        a = math.pi / 4 + i * math.pi / 2
        g.tube([(0.12 * math.cos(a), 0.12 * math.sin(a), 0.55), (0.2 * math.cos(a), 0.2 * math.sin(a), 0)], 0.016, k.wood, 10)
    g.tube([(0.165 * math.cos(a), 0.165 * math.sin(a), 0.24) for a in (C.TAU * i / 32 for i in range(32))], 0.009, k.black, 8, closed=True)
    g.obj("Stool", (0.55, -1.12, 0), bevel=0.004)

    # ---- floor plants, flower buckets, watering can, ladder
    k.plant("monstera", 1.75, pm=k.pots[3]).obj("Monstera", (-1.8, -1.9, 0), (0, 0, 0.4))
    k.plant("olive", 1.7, pm=k.pots[7]).obj("Olive tree", (1.85, 1.3, 0))
    k.plant("snake", 1.8, pm=k.pots[6]).obj("Snake plant", (1.28, 1.55, 0), (0, 0, 1))
    k.plant("bush", 1.6, pm=k.pots[0]).obj("Bush", (-0.75, 1.72, 0))
    for i, (x_, y_, c) in enumerate(((1.95, -0.75, 0), (1.62, -1.12, 2), (2.0, -1.3, 4), (1.62, -1.62, 1), (1.98, -1.85, 3), (1.25, -1.9, 5))):
        g = C.Geo().lathe([(0, 0), (0.1, 0), (0.145, 0.34), (0.155, 0.345), (0.145, 0.35), (0.135, 0.33), (0.13, 0.28), (0, 0.28)], k.metal if i % 2 else k.white, 36)
        for j in range(15):
            a, d = j * 2.4, 0.045 * math.sqrt(j)
            e = Vector((d * math.cos(a), d * math.sin(a), 0.52 + U(-0.05, 0.05) - d * 0.35))
            g.tube([(e.x * 0.5, e.y * 0.5, 0.28), tuple(e)], 0.005, k.stem, 5)
            k.bloom(g, e, U(0.05, 0.065), k.petal[c], a)
            g.leaf(0.16, 0.045, k.leaf[(i + j) % 6], (e.x * 0.6, e.y * 0.6, 0.33), a, 0.9, 1.1)
        g.obj("Flower bucket", (x_, y_, 0), (0, 0, U(0, 6)))
    can = C.Geo().lathe([(0, 0), (0.13, 0), (0.135, 0.02), (0.12, 0.24), (0.09, 0.27), (0.085, 0.27), (0.11, 0.23), (0, 0.2)], k.pots[5], 40)
    can.tube([(0.12, 0, 0.06), (0.24, 0, 0.16), (0.36, 0, 0.32)], 0.02, k.pots[5], 12, r_end=0.013).cyl(0.02, 0.05, k.brass, (0.35, 0, 0.3), (0, 0.8, 0), 20, r2=0.05)
    can.tube([(-0.11 - 0.1 * math.sin(a), 0, 0.15 - 0.1 * math.cos(a)) for a in (math.pi * i / 12 for i in range(13))], 0.012, k.pots[5], 10)
    can.obj("Watering can", (-0.55, -1.75, 0), (0, 0, 2.5))
    # rug, and the shop cat asleep on it
    g = C.Geo()
    for i, r in enumerate((0.62, 0.52, 0.42, 0.3, 0.16)):
        g.lathe([(r, 0.0), (r, 0.012 + 0.002 * i), (0, 0.012 + 0.002 * i)], k.petal[5] if i % 2 else k.pots[6], 64)
    g.obj("Rug", (-0.95, -1.05, 0.004))
    fur, fur2 = C.mat("Cat", "#E9964A", 0.9, sheen_weight=0.4), C.mat("Cat cream", "#FBE8CF", 0.9, sheen_weight=0.4)
    cat = C.add_obj("Cat", None, (-0.95, -1.05, 0.02), (0, 0, -0.7))
    g = C.Geo().ball(0.2, fur, (0, 0, 0.12), (1.25, 0.95, 0.68), seg=40, rings=20)
    for i in range(3):
        g.tube([(-0.02 + 0.07 * i, 0.19 * math.cos(a) * 0.96, 0.12 + 0.138 * math.sin(a)) for a in (math.pi * j / 14 for j in range(3, 12))], 0.008, k.pots[2], 6)
    g.ball(0.05, fur2, (0.2, -0.1, 0.035), (1.5, 0.8, 0.7)).ball(0.05, fur2, (0.22, 0.0, 0.035), (1.5, 0.8, 0.7))
    g.obj("Cat body", parent=cat)
    head = C.add_obj("Cat head", None, (0.24, -0.02, 0.15), parent=cat)
    g = C.Geo().ball(0.105, fur, scale=(1, 1.08, 0.9), seg=32, rings=16).ball(0.045, fur2, (0.08, 0, -0.025), (1, 1.25, 0.8))
    for s_ in (-1, 1):
        g.lathe([(0.042, 0), (0, 0.085)], fur, 4, (0.0, s_ * 0.06, 0.065), (s_ * -0.25, 0, 0))
        g.tube([(0.092, s_ * 0.045 + 0.018 * math.cos(a), 0.012 - 0.012 * math.sin(a)) for a in (math.pi * i / 8 for i in range(9))], 0.004, k.black, 6)
    g.ball(0.01, k.petal[0], (0.123, 0, -0.012), seg=10, rings=6)
    g.obj("Cat face", parent=head)
    C.bake(cat.children[0], "scale", lambda t: (1, 1, 1 + 0.03 * math.sin(C.TAU * 2 * t)), ctx, 4)
    tail = C.add_obj("Tail pivot", None, (-0.2, 0.02, 0.07), parent=cat)
    C.Geo().tube([(-0.27 * math.sin(a), -0.24 + 0.24 * math.cos(a), 0.0) for a in (2.4 * i / 16 for i in range(17))], 0.032, fur, 12, r_end=0.022).ball(0.024, fur2, (-0.27 * math.sin(2.4), -0.24 + 0.24 * math.cos(2.4), 0)).obj("Tail", parent=tail)
    C.bake(tail, "rotation_euler", lambda t: (0, 0, 0.22 * math.sin(C.TAU * 1.5 * t) * abs(math.sin(math.pi * t * 1.5))), ctx, 3)

    # ---- light
    sun = C.light("SUN", (-6, -2, 5), 7.5, "#FFD9A3", math.radians(1.2), rot=(0, 0, 0), name="Sun")

    def aim(t):
        a, e = math.radians(C.lerp(200, 188, t)), math.radians(C.lerp(33, 38, t))
        return C.look((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)), (0, 0, 0))

    C.key(sun, "rotation_euler", 1, aim(0), "LINEAR")
    C.key(sun, "rotation_euler", ctx.frames, aim(1), "LINEAR")
    C.light("AREA", (3.5, -4.5, 6.5), 260, "#FFEAD6", 5, (0, 0, 0.8), name="Sky fill")

    cam = C.camera(85, clip=(1, 100))
    el = math.radians(31)

    def pos(t):
        a = math.radians(C.lerp(-56, -36, C.smooth(t)))
        d = C.lerp(18.6, 16.6, C.smooth(t))
        return (d * math.cos(a) * math.cos(el), d * math.sin(a) * math.cos(el), 1.25 + d * math.sin(el))

    C.cam_path(cam, pos, lambda t: (0, 0, 1.3), ctx)
