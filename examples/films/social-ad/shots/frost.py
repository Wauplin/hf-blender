"""Macro: along the cold metal, while a few drops let go."""

import can as product
import fruit
import numpy as np
import studio


def build(ctx):
    kit = ctx.kit
    boxes = (
        (-50, 25, 12, 40, 3.6, "#FFFFFF"),
        (88, 10, 8, 60, 6.5, "#FFFFFF"),
        (20, 74, 30, 14, 1.4, "#FFFFFF"),
        (-140, 10, 16, 50, 4.0, "#FFFFFF"),
    )
    studio.setup(ctx, *studio.SKY, boxes=boxes, sun=(30, 62, 2.2, "#FFF1DC", 2), fill=0.26)
    runners = [(-0.24, 1.62, 0.024), (0.33, 1.38, 0.020), (0.05, 1.22, 0.026), (-0.52, 1.30, 0.021), (0.62, 1.72, 0.023)]

    def clear(angle, z, radius):  # the tracks of the drops that run
        return any(abs(angle - a) * product.RADIUS < r * 1.15 + radius * 0.4 and z < top + 0.03 for a, top, r in runners)

    root, _ = product.can(ctx, "yuzu", 5200, seed=8, clear=clear)
    root.rotation_euler = (0, 0, 0)
    material = product.water(ctx, "Runner")
    shape, faces = product.cap(10, 36, 0.75)
    frames = list(range(ctx.start - 10, ctx.end + 12))
    for i, (angle, top, radius) in enumerate(runners):
        x = shape[:, 0] * radius
        y, h = shape[:, 1] * radius * 1.12, shape[:, 2] * radius * 1.1
        r, a = product.RADIUS + h, angle + x / product.RADIUS
        drop = product.mesh_object("Runner", np.stack([r * np.sin(a), -r * np.cos(a), y], 1), faces, material, root)
        t = np.maximum((np.array(frames) - ctx.start - 2 - i * 5) / ctx.fps, 0)
        slide = 0.34 * t**1.6 + 0.018 * np.sin(t * 19 + i) * np.minimum(t * 3, 1)
        kit.easing.bake(drop, "location", frames, [(0, 0, float(top - s)) for s in slide])

    back = fruit.slice_mesh(ctx, "yuzu", 0.55)
    back.location, back.rotation_euler = (1.15, 2.6, 1.95), (1.25, 0.25, 0.4)
    fruit.copy_of(back, (-1.5, 3.4, 0.9), (1.7, -0.3, 0.2), 1.1)

    rig = kit.camera.Rig(lens=46, frames=(ctx.start, ctx.end))
    near = 1.30 if ctx.portrait else 1.05
    rig.dolly((-0.95, -near, 0.10), (-0.62, -near * 1.02, 0.62), ease="glide")
    rig.look_at((0.04, 0, 0.92), (0.05, 0, 1.52), ease="glide")
    rig.roll(-15, -8)
    rig.focus(pull=[(0, (-0.16, -0.37, 0.72)), (1, (-0.12, -0.38, 1.30))], fstop=2.0)
    rig.bake()
