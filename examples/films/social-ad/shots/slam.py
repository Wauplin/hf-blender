"""The hook: a can falls into a pool of juice, then time almost stops."""

import math

import can as product
import fruit
import liquid
import numpy as np
import studio

HIT = 4  # frames after the cut


def build(ctx):
    kit, first = ctx.kit, ctx.start
    # In Cycles the light bounces between the pool, the crown and the can, which EEVEE leaves out: start lower.
    studio.setup(ctx, *studio.SKY, sun=studio.SUN, power=0.66 if ctx.engine == "cycles" else 1.0)
    root, _ = product.can(ctx, "yuzu", 1500, seed=2)

    frames = np.arange(first - 2, ctx.end + 12)
    after = (frames - first - HIT) / ctx.fps
    fall = np.where(after < 0, -after * 13.0, 0.0)

    height = 0.02 + fall - np.where(after >= 0, 0.10 + 0.34 * np.sin(np.clip(after * 7, 0, math.pi / 2)) * np.exp(-after * 0.9), 0)

    kit.easing.bake(root, "location", frames, [(0, 0, float(z)) for z in height])
    tilt = 0.10 * np.exp(-np.maximum(after, 0) * 0.5)
    spin = 0.55 * np.exp(-np.maximum(after, -0.3) * 1.1) - 0.14
    kit.easing.bake(root, "rotation_euler", frames, [(float(0.6 * t), float(t), float(s)) for t, s in zip(tilt, spin)])

    count = ctx.end - first - HIT + 12
    times = liquid.slow_motion(count, ctx.fps, [(0, 1.05), (5, 0.9), (13, 0.30), (count, 0.20)])
    times = np.concatenate([np.full(HIT, -0.01), times])
    juice = liquid.juice(ctx, "yuzu")
    liquid.skin("Crown", *liquid.crown(times, seed=3, density=1.25), first, juice, voxel=0.011, blur=5)
    liquid.pool(ctx, liquid.far_glow(liquid.juice(ctx, "yuzu", "Pool"), "#FFB51E"), times)

    # Slices thrown out by the impact.
    whole = fruit.slice_mesh(ctx, "yuzu", 0.30, 0.07)
    throws = [((-0.62, -0.10), (-0.62, -0.10, 4.5), 1.0), ((0.66, 0.05), (0.72, -0.05, 5.0), 1.0),
              ((-0.45, 0.65), (-1.45, 0.60, 5.4), 1.1), ((0.55, 0.60), (1.75, 0.7, 4.1), 1.0)]  # fmt: skip
    rng = np.random.default_rng(4)
    for i, ((x, y), (vx, vy, vz), size) in enumerate(throws):
        obj = whole if i == 0 else fruit.copy_of(whole)
        obj.scale = [size] * 3
        turn, start = rng.uniform(-2.0, 2.0, 3), np.array([1.2, 0.5 - 0.9 * (i % 2), 0.8 * i])
        t = np.maximum(times, 0)
        place = np.stack([x + vx * t, y + vy * t, np.where(times < 0, -0.5, 0.05 + vz * t - 2.6 * t * t)], 1)
        steps = np.arange(first, first + len(times))
        kit.easing.bake(obj, "location", steps, place.tolist())
        kit.easing.bake(obj, "rotation_euler", steps, [(start + turn * v).tolist() for v in t])

    wide = not ctx.portrait
    target = studio.shaken((0, 0, 0.98 if wide else 1.22), [(first + HIT, 1.0)], 0.09)
    rig = kit.camera.Rig(target=target, lens=50, frames=(first, ctx.end))
    rig.orbit(radius=rig.distance_for(2.3, 2.8 if wide else 3.45, margin=1.0), start=-13, end=5, height=0.42, height_to=0.62 if ctx.portrait else 0.36)
    rig.push_in(0.13, ease="out")
    rig.focus((0, -0.35, 0.9), fstop=1.6)
    rig.bake()
