"""One totem among many: they grow from the centre outwards while the camera rises."""

import math
import random

import totem


def build(ctx):
    kit = ctx.kit
    kit.stage.cyclorama(ctx.palette["bg"], width=120, front=60, back=40, height=40, radius=14)
    kit.light.golden_hour(rotation=58, elevation=20, strength=1.15)

    parts = totem.build(ctx, totem.materials(ctx))
    rng = random.Random(ctx.seed)
    places = kit.scatter.spaced(70, area=(34, 34), distance=2.6, seed=4, avoid=[(0, 0, 2.8)])
    places.sort(key=lambda p: math.hypot(p[0], p[1]))
    for i, (x, y, _) in enumerate(places):
        pile = []
        size = rng.uniform(0.45, 0.95)
        for part in parts[: rng.choice([2, 3, 4, 5, 5])]:
            copy = kit.scatter.copies(part, [part.location * size], scale=(size, size), hide_prototype=False)[0]
            copy.location.x += x
            copy.location.y += y
            pile.append(copy)
        kit.reveal.grow(pile, start=ctx.start - 14 + i * 0.9, length=14, stagger=7)

    rig = kit.camera.Rig(target=(0, 0, 1.4), lens=42, frames=(ctx.start, ctx.end))
    rig.orbit(
        radius=9, radius_to=15 if not ctx.portrait else 19, start=22, end=-6, height=1.2, height_to=7.0, ease="smooth"
    )
    rig.focus((0, 0, 1.6), fstop=4)
    rig.bake()
