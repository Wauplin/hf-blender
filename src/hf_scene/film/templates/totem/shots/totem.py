"""The object of the film, shared by the shots. A shot imports it with `import totem`."""

import math


def materials(ctx):
    m, color = ctx.kit.material, ctx.palette
    return {
        "stone": m.concrete(color["stone"], scale=1.4),
        "accent": m.ceramic(color["accent"], roughness=0.3),
        "wood": m.wood("#A8703F", scale=1.2, axis="Z"),
        "metal": m.metal("brass", roughness=0.24, brushed=0.6),
        "second": m.plastic(color["accent2"], roughness=0.45),
    }


def build(ctx, looks):
    """Five shapes in balance, about 3.3 units tall, standing at the origin. Returned from the bottom to the top."""
    stage = ctx.kit.stage
    parts = [
        stage.box((0, 0, 0.35), (1.5, 1.5, 0.7), bevel=0.09, name="Base"),
        stage.cylinder((0.08, 0, 1.0), radius=0.52, depth=0.6, bevel=0.05, name="Drum"),
        stage.torus((0.08, 0, 1.46), radius=0.42, thickness=0.16, name="Ring"),
        stage.sphere((0.06, 0, 2.08), radius=0.5, name="Ball"),
        stage.cylinder((0.02, 0, 2.93), radius=0.46, depth=0.7, top=0.05, bevel=0.03, name="Cone"),
    ]
    for part, look in zip(parts, ("stone", "wood", "metal", "accent", "second")):
        ctx.kit.material.assign(part, looks[look])
    parts[0].rotation_euler.z = math.radians(24)
    return parts
