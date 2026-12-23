"""One sculpture per plate, chosen by the params of the shot. Every plate exports the anchor "core" for match cuts."""

import math


def build(ctx):
    kit, p = ctx.kit, ctx.params
    m = kit.material
    kit.stage.cyclorama(p["wall"], back=12, radius=7)
    if p.get("light") == "neon":
        kit.light.night_neon(p["main"], p["second"], target=(0, 0, 1.6), scale=1.7, power=1.5)
    else:
        kit.light.studio(target=(0, 0, 1.6), scale=1.7, warmth=0.5, power=1.1)

    main, second = m.ceramic(p["main"]), m.metal("brass", roughness=0.2)
    glossy = m.plastic(p["second"], roughness=0.25)
    center = (0, 0, 1.7)
    parts = globals()[p["shape"]](ctx, center, main, second, glossy)
    ctx.anchor("core", center, radius=p.get("radius", 0.8))

    rig = kit.camera.Rig(target=center, lens=50, frames=(ctx.start, ctx.end))
    rig.orbit(p.get("distance", 8.2), start=p.get("from", -24), end=p.get("to", 6), height=p.get("height", 0.9))
    rig.focus((0, 0, 1.7), fstop=2.8)
    rig.bake()
    return parts


def orb(ctx, center, main, second, glossy):
    """A ball with two rings that turn around it."""
    stage, turn = ctx.kit.stage, ctx.kit.easing.animate
    ctx.kit.material.assign(stage.sphere(center, 0.8), main)
    for i, look in enumerate((second, glossy)):
        ring = ctx.kit.material.assign(stage.torus(center, 1.25 + 0.35 * i, 0.06), look)
        turn(ring, "rotation_euler", {ctx.start - 60: (0.4 + i, -1 + i, 0), ctx.end + 60: (2.4 - i, 0.8, 1)}, "linear")


def pebbles(ctx, center, main, second, glossy):
    """A shell of small balls around a core, breathing in a wave."""
    kit = ctx.kit
    kit.material.assign(kit.stage.sphere(center, 0.8), second)
    looks = (main, glossy)
    for i, point in enumerate(kit.scatter.shell(90, 1.35, center)):
        ball = kit.material.assign(kit.stage.sphere(point, 0.12 + 0.05 * (i % 3), detail=4), looks[i % 2])
        away = [c + (q - c) * 1.22 for c, q in zip(center, point)]
        start = ctx.start - 20 + 25 * (point[2] - 0.3)
        kit.easing.animate(ball, "location", {start: point, start + 26: away, start + 60: point}, "smoother")


def blocks(ctx, center, main, second, glossy):
    """A cube made of cubes that open like a lattice."""
    kit = ctx.kit
    for i in range(27):
        x, y, z = i % 3 - 1, i // 3 % 3 - 1, i // 9 - 1
        look = second if i == 13 else (main, main, glossy)[(x + y + z) % 3]
        near = [c + 0.56 * d for c, d in zip(center, (x, y, z))]
        far = [c + 0.72 * d for c, d in zip(center, (x, y, z))]
        cube = kit.material.assign(kit.stage.box(near, (0.52, 0.52, 0.52), bevel=0.05), look)
        kit.easing.animate(cube, "location", {ctx.start: near, ctx.end + 20: far}, "smoother")


def coil(ctx, center, main, second, glossy):
    """Rings stacked in a twist."""
    kit = ctx.kit
    for i in range(11):
        height = center[2] + (i - 5) * 0.21
        ring = kit.stage.torus((0, 0, height), 0.45 + 0.42 * math.cos((i - 5) / 5.5 * 1.35), 0.095)
        kit.material.assign(ring, (main, second, glossy)[i % 3])
        tilt = 0.32 * math.sin(i * 0.7)
        kit.easing.animate(ring, "rotation_euler", {ctx.start - 40: (tilt, 0, 0), ctx.end + 40: (-tilt, tilt, 0)})
