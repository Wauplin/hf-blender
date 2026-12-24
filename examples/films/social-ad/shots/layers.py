"""Exploded view: the can opens into what it is made of, then snaps back together."""

import math

import can as product
import fruit
import liquid
import studio
from shapes import empty


def build(ctx):
    kit, first = ctx.kit, ctx.start
    studio.setup(ctx, *studio.SKY, sun=studio.SUN)
    root, parts = product.can(ctx, "yuzu", 1700, seed=6)
    shell = empty("Shell")
    for name in ("wall", "drops"):
        parts[name].parent = shell

    core = empty("Core")
    frames = list(range(first - 5, ctx.end + 10))
    flow = [(f - first) / ctx.fps for f in frames]
    liquid.skin("Drink", *liquid.column(flow), frames[0], liquid.juice(ctx, "yuzu"), voxel=0.010, parent=core)

    citrus = empty("Citrus")
    slice_ = fruit.slice_mesh(ctx, "yuzu", 0.42, 0.085)
    slice_.parent, slice_.rotation_euler = citrus, (0.42, 0, 0)
    frozen = empty("Frozen")
    for i, (x, y, z, turn) in enumerate(((-0.17, -0.02, 0.0, 0.4), (0.19, 0.06, 0.05, 1.1), (0.02, -0.12, 0.27, 0.2))):
        cube = fruit.ice(ctx, 0.27, i)
        cube.parent, cube.location, cube.rotation_euler = frozen, (x, y, z), (0.4 * i, 0.5 - 0.3 * i, turn)

    # name: (object, height closed, height open, scale when closed)
    opened = {
        "shell": (shell, 0.0, -1.35, 1.0),
        "core": (core, 0.35, 0.83, 0.3),
        "frozen": (frozen, 1.1, 1.93, 0.05),
        "citrus": (citrus, 1.5, 2.50, 0.05),
        "lid": (parts["lid"], 0.0, 0.76, 1.0),
    }
    leave, back, moves = first + 4, first + 72, {}
    for i, (name, (obj, closed, away, small)) in enumerate(opened.items()):
        heights, sizes = [], []
        for f in frames:
            out = kit.easing.ease("out_back", (f - leave - abs(i - 2) * 1.0) / 17)
            home = kit.easing.ease("in_cubic", (f - back - (4 - i) * 0.8) / 11)
            x = out * (1 - home)
            float_ = 0.022 * math.sin((f - first) / 9 + i * 1.3) * min(max(out, 0), 1) * (1 - home)
            heights.append((0, 0, closed + (away - closed) * x + float_))
            sizes.append([small + (1 - small) * min(max(x * 1.6, 0), 1.0)] * 3)
        kit.easing.bake(obj, "location", frames, heights)
        moves[name] = heights
        if small < 0.5:
            kit.easing.bake(obj, "scale", frames, sizes)
        turn = [(0, 0, 0.35 - 0.9 * (f - first) / ctx.frames * (0.6 + 0.35 * i) + 0.002) for f in frames]
        kit.easing.bake(obj, "rotation_euler", frames, [(0, 0, t[2] * (1 - kit.easing.ease("smooth", (f - back) / 12))) for f, t in zip(frames, turn)])

    for name, side, up in (("citrus", 0.36, 0.0), ("core", -0.24, 0.55), ("shell", -0.35, 1.05)):
        point = empty(f"Point {name}")
        ctx.kit.easing.bake(point, "location", frames, [(side, -0.2, moves[name][k][2] + up) for k in range(len(frames))])
        ctx.anchor(name, point)

    middle = 0.80 if not ctx.portrait else 0.72
    size = (1.85, 4.75) if ctx.portrait else (3.0, 4.4)
    rig = kit.camera.Rig(target=studio.shaken((0, 0, middle), [(back + 12, 1.0)], 0.09), lens=70, frames=(first, ctx.end))
    rig.orbit(radius=rig.distance_for(*size, margin=1.0), start=-12, end=12, height=2.3, height_to=1.2)

    def closer(u):  # the lens is near the whole can, and backs off as it opens
        f = first + u * ctx.frames
        apart = kit.easing.ease("out_cubic", (f - leave + 1) / 18) * (1 - kit.easing.ease("in_cubic", (f - back + 1) / 13))
        return 1 - apart

    rig.push_in(0.40, ease=closer)
    rig.bake()
