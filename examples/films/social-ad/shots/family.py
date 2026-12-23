"""End card: the four cans open like a hand of cards."""

import math

import can as product
import fruit
import studio


def build(ctx):
    kit, first = ctx.kit, ctx.start
    studio.setup(ctx, *studio.SKY, sun=studio.SUN, center=(0.5, 0.42))
    frames = list(range(first - 8, ctx.end + 10))
    fan = {"pomelo": (-19.5, 0.78), "yuzu": (-6.5, 0.0), "mandarin": (6.5, 0.78), "lime": (19.5, 0.0)}
    for i, (flavour, (angle, depth)) in enumerate(fan.items()):
        root, _ = product.can(ctx, flavour, 1300, seed=30 + i)
        opened = [kit.easing.ease("out_back", (f - first - 1 - 1.5 * i) / 20) for f in frames]
        place, turn = [], []
        for f, x in zip(frames, opened):
            a = math.radians(angle) * x + 0.012 * math.sin((f - first) / 22 + i)
            place.append((2.3 * math.sin(a), depth, 2.3 * math.cos(a) - 2.3 + 0.02 * math.sin((f - first) / 17 + i)))
            turn.append((0.0, a, 0.9 * (1 - x) - 0.05 - 0.05 * (f - first) / 30))
        kit.easing.bake(root, "location", frames, place)
        kit.easing.bake(root, "rotation_euler", frames, turn)
        cut = fruit.slice_mesh(ctx, flavour, 0.36, 0.08, half=flavour in ("pomelo", "mandarin"))
        x, y, z, tilt = {"pomelo": (-0.92, -0.75, -0.02, 0.3), "yuzu": (-0.30, -0.95, -0.22, 0.1),
                         "mandarin": (0.36, -0.9, -0.16, -0.2), "lime": (0.95, -0.7, 0.02, -0.3)}[flavour]  # fmt: skip
        rise = [kit.easing.ease("out_back", (f - first - 6 - 2 * i) / 18) for f in frames]
        kit.easing.bake(cut, "location", frames, [(x, y, z - 1.8 * (1 - r) + 0.015 * math.sin((f - first) / 15 + 2 * i)) for r, f in zip(rise, frames)])
        kit.easing.bake(cut, "rotation_euler", frames, [(1.05 + 1.5 * (1 - r), tilt, 0.6 * i + 0.25 * (f - first) / 30) for r, f in zip(rise, frames)])

    portrait = ctx.portrait
    target = (0, 0, 1.62) if portrait else (0, 0, 1.38)
    rig = kit.camera.Rig(target=target, lens=68, frames=(first, ctx.end))
    rig.orbit(radius=rig.distance_for(3.3, 5.0 if portrait else 3.5, margin=1.0), start=-7, end=5, height=0.42)
    rig.push_in(0.05)
    rig.bake()
