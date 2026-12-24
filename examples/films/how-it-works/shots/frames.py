"""The film inside the film: a paper boat at sunrise. As flat cards (its frames) and as a paper theatre (its scene)."""

import math

import bpy
from craft import Sheets, blend, box, disc, link, paper_boat, rgb, rounded, waves

WIDE, HIGH, VARIANTS = 1.6, 0.9, 24
DAY = (("#FF8F70", "#FFB98A"), ("#FFD0B0", "#FFE2A8"), ("#8FD0F5", "#CDEBFA"))


def sky(x, night):
    if night:
        return blend("#201C5E", "#3A3596", x)
    low, mid, high = (d[0] for d in DAY)
    return blend(low, mid, x * 2) if x < 0.5 else blend(mid, high, x * 2 - 1)


def card(palette, x=None, night=False):
    """Mesh of one frame at moment `x` (0..1) of the little film; None is a frame that nobody has rendered yet."""
    step = None if x is None else round(x * (VARIANTS - 1))
    name = "Card blank" if x is None else f"Card {step} {'night' if night else 'day'}"
    if name in bpy.data.meshes:
        return bpy.data.meshes[name]
    s = Sheets().cut(rounded(WIDE + 0.14, HIGH + 0.14, 0.09), 0, 0.045, palette["paper"])
    if x is None:
        s.cut(rounded(WIDE, HIGH, 0.05), 0.045, 0.050, palette["blank"])
        return s.mesh(name)
    x = step / (VARIANTS - 1)
    w, h = WIDE / 2, HIGH / 2
    s.cut(rounded(WIDE, HIGH, 0.05), 0.045, 0.052, sky(x, night))
    a = math.pi * (0.92 - 0.62 * x)
    s.cut(disc(0.17, math.cos(a) * 0.62, -0.20 + math.sin(a) * 0.46), 0.052, 0.070, "#F4F0FF" if night else palette["butter"])
    far, near = ("#4A46B8", "#2F2A8C") if night else (palette["sea"], palette["cobalt"])
    s.cut(waves(-w, w, -h, -0.10, 0.030, 0.32, 0.6 + x * 5), 0.052, 0.085, far)
    bx, tilt = -0.42 + 0.84 * x, 0.10 * math.sin(x * 12)
    c, d = math.cos(tilt), math.sin(tilt)
    spin = lambda pts: [(bx + px * c - py * d, -0.21 + px * d + py * c) for px, py in pts]  # noqa: E731
    s.cut(spin([(-0.13, 0.0), (0.13, 0.0), (0.27, 0.16), (-0.27, 0.16)]), 0.085, 0.100, palette["coral"])
    s.cut(spin([(-0.13, 0.16), (0.13, 0.16), (0.0, 0.36)]), 0.085, 0.096, palette["paper"])
    s.cut(waves(-w, w, -h, -0.24, 0.034, 0.36, x * 8), 0.100, 0.120, near)
    return s.mesh(name)


def place_card(name, mesh, parent=None, location=(0, 0, 0), scale=1.0):
    obj = link(bpy.data.objects.new(name, mesh), parent)
    obj.location, obj.scale = location, (scale,) * 3
    return obj


class Theatre:
    """The scene itself: a box 4.4 wide and 2.8 high, layers of cut paper that slide, a boat, a sun on its way up.

    `grow(part, t)` says how much of each part is there (0..1) and `play(t)` where the little film is (0..1).
    """

    PARTS = ("stage", "waves", "boat", "sun")

    def __init__(self, world, parent, grow=None, play=None):
        p, kit, self.world = world.palette, world.kit, world
        grow, play = grow or (lambda part, t: 1.0), play or (lambda t: 0.3)
        W, H = 4.4, 2.75
        stage = Sheets()
        up = lambda v: (v[0], -v[2], v[1])  # noqa: E731  an outline drawn upright, its thickness towards the camera
        stage.cut(rounded(W, H, 0.12, y=H / 2), -0.55, -0.50, "#FFFFFF", up)
        frame = stage.object("Theatre back", parent)
        paint = frame.data.color_attributes["Paint"]
        paint.data.foreach_set("color", [c for _ in range(len(paint.data)) for c in (*rgb("#FFD3B4"), 1)])
        sides = [frame]
        for x in (-W / 2 + 0.02, W / 2 - 0.02):
            sides.append(box(kit, (x, 0.02, H / 2), (0.20, 1.12, H + 0.1), p["paper"], 0.06, parent, 0.8, "Side"))
        sides.append(box(kit, (0, 0.02, H), (W + 0.16, 1.12, 0.20), p["paper"], 0.06, parent, 0.8, "Lintel"))
        sides.append(box(kit, (0, 0.02, 0.10), (W + 0.16, 1.12, 0.22), p["paper"], 0.06, parent, 0.8, "Sill"))
        self.move(sides, lambda t: (0, 0, 0), lambda t: (1, 1, max(grow("stage", t), 0.001)), keep=True)

        layers = ((0.34, 1.06, p["sea"], 0.55, 0.0), (0.02, 0.84, p["blue"], 0.62, 1.7), (-0.34, 0.60, p["cobalt"], 0.70, 0.5))
        for i, (y, level, color, length, phase) in enumerate(layers):
            band = Sheets().cut(waves(-W / 2 - 0.6, W / 2 + 0.6, -0.4, level, 0.085, length, phase, 90), -0.03, 0.03, color, up)
            # What slides out of the box is hidden by its sides: they are as wide as the travel.
            obj = band.object(f"Wave {i}", parent)
            swing = lambda t, i=i: 0.16 * math.sin(t * 2.1 + i * 1.9)  # noqa: E731
            self.crop(obj, W / 2 - 0.10)
            self.move([obj], lambda t, i=i, y=y, s=swing: (s(t), y, -1.6 * (1 - grow("waves", t - i * 0.12)) + 0.03 * math.sin(t * 2.7 + i)))
        boat = paper_boat("Theatre boat", p["coral"], p["coral_dark"], parent)
        boat.scale = (0.72,) * 3
        self.move(
            [boat],
            lambda t: (-1.1 + 2.2 * play(t), -0.17, 0.66 + 0.06 * math.sin(t * 2.7 + 1) + 3.2 * (1 - grow("boat", t))),
            turn=lambda t: (0, 0.10 * math.sin(t * 2.4), 0),
            show=lambda t: grow("boat", t) > 0,
        )
        sun = Sheets().cut(disc(0.42, sides=64), -0.03, 0.03, p["butter"], up).object("Sun", parent)

        def height(t):
            a = math.pi * (0.92 - 0.62 * play(t))
            return (math.cos(a) * 1.5, 0.45, 0.86 + math.sin(a) * 0.98 - 1.6 * (1 - grow("sun", t)))

        self.move([sun], height, show=lambda t: grow("sun", t) > 0)

    def crop(self, obj, half):
        """Cuts what slides beyond the sides of the box."""
        cutter = self.world.cutter(half, obj.parent)
        cut = obj.modifiers.new("Crop", "BOOLEAN")
        obj.cycles.use_deform_motion = False  # the cut changes its points: only its travel is blurred
        cut.operation, cut.object, cut.solver = "INTERSECT", cutter, "FLOAT"

    def move(self, objects, where, size=None, turn=None, show=None, keep=False):
        for obj in objects:
            base = obj.location.copy()
            if keep:
                if size:
                    self.world.bake(obj, "scale", size)
                    self.world.bake(obj, "location", lambda t, b=base: (b.x, b.y, b.z * size(t)[2]))
                continue
            self.world.bake(obj, "location", where)
            if turn:
                self.world.bake(obj, "rotation_euler", turn)
            if show:
                self.world.visible(obj, show)
