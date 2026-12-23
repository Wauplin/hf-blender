"""A field of rods that moves like wheat, a quiet background for words. `params.view` picks the camera."""

import math

VIEWS = {  # start and end of the dolly, target, lens
    "low": ((-3.0, -9.0, 2.2), (1.0, -8.6, 2.6), (0, 2, 1.0), 40),
    "top": ((0.0, -5.0, 12.0), (0.0, -3.2, 13.0), (0, 0, 0), 45),
    "side": ((-7.5, -5.5, 3.6), (-6.0, -7.0, 4.0), (0.6, -0.6, 1.2), 55),
}


def build(ctx):
    kit = ctx.kit
    kit.light.background("#2B3C74", 0.25)
    kit.light.area("Sun", (8, 5, 5), (0, 0, 0), 900, 4, color="#FFB98A")
    kit.light.area("Sky", (-7, -7, 8), (0, 0, 0), 900, 7, color="#8FA8FF")
    kit.stage.cyclorama("#1B2850", width=220, front=40, back=16, height=30, radius=9)

    rod = kit.stage.cylinder((0, 0, 0.5), radius=0.13, depth=1.0, bevel=0.03, sides=32, name="Rod")
    kit.material.assign(rod, kit.material.plastic("#2C3F78", roughness=0.55))
    bright = kit.material.plastic("#FFA63D", roughness=0.3)
    size = 25
    rods = kit.scatter.copies(rod, kit.scatter.grid(size, size, step=0.42))
    frames = list(range(ctx.start - 30, ctx.end + 31, 3))
    for i, one in enumerate(rods):
        x, y = one.location.x, one.location.y
        heights = [height(x, y, (f - ctx.start) / ctx.fps) for f in frames]
        kit.easing.bake(one, "scale", frames, [(1, 1, h) for h in heights])
        kit.easing.bake(one, "location", frames, [(x, y, h / 2) for h in heights])
        if i == size * 9 + 13:
            one.data = one.data.copy()
            heights = [h + 0.45 for h in heights]  # taller than its neighbours, so that it stays in sight
            kit.easing.bake(one, "scale", frames, [(1, 1, h) for h in heights])
            kit.easing.bake(one, "location", frames, [(x, y, h / 2) for h in heights])
            kit.material.assign(one, bright)
            tip = [(f, (x, y, h)) for f, h in zip(frames, heights)]
            marker(ctx, tip)

    start, end, target, lens = VIEWS[ctx.params["view"]]
    lens *= 0.8 if ctx.portrait else 1.0
    rig = kit.camera.Rig(target=target, lens=lens, frames=(ctx.start, ctx.end))
    rig.dolly(start, end)
    rig.focus(fstop=2.0)
    rig.bake()


def height(x, y, t):
    wave = math.sin(0.9 * x + 1.7 * t) + math.sin(0.7 * y - 1.1 * t + 1.3) + 0.6 * math.sin(1.9 * (x + y) + 2.3 * t)
    return 1.1 + 0.32 * wave


def marker(ctx, tip):
    """An empty on top of the golden rod, exported for the callout."""
    import bpy

    top = bpy.data.objects.new("Top", None)
    ctx.scene.collection.objects.link(top)
    ctx.kit.easing.bake(top, "location", [f for f, _ in tip], [p for _, p in tip])
    ctx.anchor("top", top)
