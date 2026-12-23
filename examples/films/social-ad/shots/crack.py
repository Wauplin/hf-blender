"""The tab goes up, the tongue goes down, the pressure comes out."""

import math

import can as product
import liquid
import numpy as np
import studio

POP = 11


def spray(times, seed=5, count=3800):
    """Drops thrown out of the mouth of the can, in a cone that leans to the camera."""
    rng = np.random.default_rng(seed)
    begun = rng.uniform(0, 1, count) ** 2.2 * 0.30
    angle, spread = rng.uniform(0, 2 * math.pi, count), np.abs(rng.normal(0, 0.27, count))
    speed = rng.uniform(1.6, 5.6, count) * np.exp(-begun * 2.6)
    way = np.stack([spread * np.cos(angle), -0.18 + spread * np.sin(angle), np.ones(count)], 1)
    velocity = way / np.linalg.norm(way, axis=1, keepdims=True) * speed[:, None]
    base = np.stack([rng.normal(0, 0.05, count), -0.135 + rng.normal(0, 0.035, count), np.full(count, product.PANEL)], 1)
    out = []
    for t in times:
        age = np.maximum(t - begun, 0)[:, None]
        drag = (1 - np.exp(-age * 2.4)) / 2.4
        place = base + velocity * drag - np.array([0, 0, 2.2]) * age**2
        out.append(np.where((t < begun)[:, None] | (place[:, 2:] < product.PANEL - 0.02) & (age < 0.02), base - (0, 0, 0.25), place))
    size = 0.0018 + 0.0085 * rng.power(0.16, count)
    return np.array(out), size


def build(ctx):
    kit, first = ctx.kit, ctx.start
    boxes = (
        (-35, 48, 26, 18, 2.6, "#FFFFFF"),
        (80, 30, 12, 40, 6.0, "#FFFFFF"),
        (180, 42, 40, 12, 3.2, "#FFFFFF"),
        (-110, 20, 14, 40, 4.0, "#FFFFFF"),
    )
    studio.setup(ctx, *studio.SKY, boxes=boxes, sun=(50, -60, 2.4, "#FFF1DC", 4))
    root, parts = product.can(ctx, "yuzu", 2200, seed=12)
    root.rotation_euler = (0, 0, 0.16)

    lift, press = math.radians(50), math.radians(-72)
    kit.easing.animate(parts["tab"], "rotation_euler", {first + 2: (0, 0, 0), first + POP: (lift, 0, 0)}, "in_out_cubic")
    frames = list(range(first - 5, ctx.end + 10))
    up = [lift * kit.easing.ease("in_out_cubic", (f - first - 2) / (POP - 2)) * (1 - 0.86 * kit.easing.ease("out_cubic", (f - first - POP - 4) / 16)) for f in frames]
    kit.easing.bake(parts["tab"], "rotation_euler", frames, [(a, 0, 0) for a in up])
    down = [press * kit.easing.ease("out_cubic", (f - first - POP + 2) / 7) for f in frames]
    kit.easing.bake(parts["tongue"], "rotation_euler", frames, [(-a, 0, 0) for a in down])
    # What is inside.
    top = liquid.juice(ctx, "yuzu")
    disc = kit.stage.cylinder((0, 0, 1.0), 0.29, 1.86, 0, 96)
    disc.parent = root
    disc.data.materials.append(top)

    count = ctx.end - first - POP + 12
    times = liquid.slow_motion(count, ctx.fps, [(0, 1.0), (5, 0.9), (13, 0.30), (count, 0.16)])
    liquid.skin("Spray", *spray(times), first + POP, product.water(ctx, "Spray"), voxel=0.0022, blur=1, parent=root)

    wide = not ctx.portrait
    target = studio.shaken((0, -0.03, 2.10 if wide else 2.16), [(first + POP, 1.0)], 0.045)
    rig = kit.camera.Rig(target=target, lens=60, frames=(first, ctx.end))
    rig.orbit(radius=rig.distance_for(1.05, 1.05 if wide else 1.5, margin=1.0), start=-24, end=10, height=1.55, height_to=0.86)
    rig.push_in(0.10)
    rig.focus((0, -0.10, 2.06), fstop=4.0)
    rig.bake()
