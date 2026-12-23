"""One beat for each flavour: its name on the wall, its can in front, its fruit in the air."""


import can as product
import fruit
import studio
from shapes import material, rgb


def build(ctx):
    p, kit, first = ctx.params, ctx.kit, ctx.start
    flavour, word, side = p["flavour"], p["word"], p.get("side", 1)
    studio.setup(ctx, p["bg"], p["glow"], sun=(40, -45 * side, 2.6, "#FFF1DC", 4))

    ink = material("Letters", base_color=rgb(p["ink"]), roughness=0.6)
    size = 0.80
    step = size * 0.96
    wide = kit.text.width(word, size, ctx.font("Anton")) + 0.20
    frames = list(range(first - 6, ctx.end + 10))
    for row in range(-3, 6):
        line = kit.text.add("  ".join([word] * 9), size, 0.05, 0.0, ctx.font("Anton"), spacing=1.0)
        line.data.materials.append(ink.material)
        gap = kit.text.width(f"{word}  {word}", size, ctx.font("Anton")) - wide + 0.20
        way = 1 if row % 2 else -1
        slide = [way * (0.25 * gap + 0.55 * kit.easing.ease("out_quint", (f - first + 3) / 26) + 0.10 * (f - first) / 15) for f in frames]
        kit.easing.bake(line, "location", frames, [(s, 1.15, 0.40 + row * step) for s in slide])

    root, _ = product.can(ctx, flavour, 1500, seed=20)
    enter = [kit.easing.ease("out_quint", (f - first + 3) / 13) for f in frames]
    kit.easing.bake(root, "rotation_euler", frames, [(0.10, side * (0.17 + 0.5 * (1 - e)), side * (-2.6 * (1 - e) + 0.10 * (f - first) / 15)) for e, f in zip(enter, frames)])
    kit.easing.bake(root, "location", frames, [(side * 0.16, 0, -0.9 * (1 - e)) for e in enter])

    whole = fruit.slice_mesh(ctx, flavour, 0.40, 0.09)
    half = fruit.slice_mesh(ctx, flavour, 0.34, 0.05, half=True)
    places = [(whole, (-0.62, -0.55, 0.42), (1.05, 0.35, 0.2), 1.0), (half, (0.66, -0.25, 1.72), (1.25, -0.5, 0.4), 1.0),
              (None, (-0.72, 0.45, 1.88), (1.7, 0.5, 0.9), 0.85), (None, (0.74, 0.35, 0.25), (1.1, -0.8, 0.0), 0.8)]  # fmt: skip
    for i, (obj, (x, y, z), turn, scale) in enumerate(places):
        obj = obj or fruit.copy_of(whole if i == 2 else half)
        obj.scale = [scale] * 3
        x *= side
        spread = [0.25 + 0.75 * kit.easing.ease("out_quint", (f - first + 3) / 15) + 0.02 * (f - first) / 15 for f in frames]
        kit.easing.bake(obj, "location", frames, [(x * s, y * s, 1.0 + (z - 1.0) * s) for s in spread])
        kit.easing.bake(obj, "rotation_euler", frames, [(turn[0] + 0.9 * (1 - s), turn[1] * side, turn[2] + 1.6 * (1 - s)) for s in spread])
    for i, (x, z, a) in enumerate(((-0.52, 1.38, 0.9), (0.56, 0.82, -2.2))):
        leaf = fruit.leaf(0.42)
        leaf.location, leaf.rotation_euler = (x * side, -0.1, z), (0.9 + 0.2 * i, 0.5, a * side)

    rig = kit.camera.Rig(target=(0, 0, 1.04), lens=58, frames=(first, ctx.end))
    rig.orbit(radius=rig.distance_for(1.72, 2.72 if ctx.portrait else 2.5, margin=1.0), start=-7 * side, end=3 * side, height=0.15)
    rig.push_in(0.07, ease="out")
    rig.bake()
