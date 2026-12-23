"""The hero: a band of juice flows around the can."""

import can as product
import fruit
import liquid
import numpy as np
import studio


def build(ctx):
    kit, first = ctx.kit, ctx.start
    studio.setup(ctx, *studio.SKY, sun=studio.SUN)
    root, _ = product.can(ctx, "yuzu", 1900, seed=2)
    frames = list(range(first - 8, ctx.end + 10))
    turn = [0.9 - 1.02 * kit.easing.ease("out_cubic", (f - first + 8) / 46) - 0.05 * (f - first) / 30 for f in frames]
    kit.easing.bake(root, "rotation_euler", frames, [(0.05, 0.10, t) for t in turn])

    x = np.arange(len(frames)) / ctx.fps
    phases = 2.2 * (1 - np.exp(-x * 2.4)) + 0.55 * x
    liquid.skin("Ribbon", *liquid.ribbon(phases, seed=3, density=1.2), frames[0], liquid.juice(ctx, "yuzu"), voxel=0.011)

    whole = fruit.slice_mesh(ctx, "yuzu", 0.34, 0.08)
    half = fruit.slice_mesh(ctx, "yuzu", 0.33, 0.05, half=True)
    around = [(whole, (-0.95, -0.35, 1.72), 1.0), (half, (0.98, -0.1, 0.32), 1.0), (whole, (0.92, 0.75, 1.95), 0.9),
              (whole, (-0.98, 0.65, 0.18), 0.95)]  # fmt: skip
    rng = np.random.default_rng(9)
    for i, (source, (px, py, pz), size) in enumerate(around):
        obj = source if i < 2 else fruit.copy_of(source)
        obj.scale = [size] * 3
        spin, start = rng.uniform(-0.9, 0.9, 3), np.array([1.2, 0.3 - 0.4 * (i % 2), 0.5 * i])
        kit.easing.bake(obj, "rotation_euler", frames, [(start + spin * (f - first) / 30).tolist() for f in frames])
        drift = [kit.easing.ease("out_quint", (f - first + 8) / 24) for f in frames]
        kit.easing.bake(obj, "location", frames, [(px * (0.5 + 0.5 * d), py, pz + 0.03 * np.sin((f - first) / 14 + i)) for d, f in zip(drift, frames)])
    for i, (px, py, pz, size) in enumerate(((0.80, -0.45, 1.32, 0.24), (-0.78, -0.40, 0.72, 0.22), (0.55, -0.6, -0.12, 0.2))):
        cube = fruit.ice(ctx, size, i + 4)
        cube.location, cube.rotation_euler = (px, py, pz), (0.4 + i, 0.7, 0.3 * i)

    rig = kit.camera.Rig(target=(0, 0, 1.38 if ctx.portrait else 1.05), lens=62, frames=(first, ctx.end))
    size = (2.05, 4.0) if ctx.portrait else (2.6, 2.75)
    rig.orbit(radius=rig.distance_for(*size, margin=1.0), start=22, end=-8, height=0.75, height_to=0.35, ease="out")
    rig.push_in(0.08)
    rig.focus((0, -0.4, 1.05), fstop=2.8)
    rig.bake()
