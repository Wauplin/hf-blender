"""A field of rods that moves like wheat, a quiet background for words. `params.view` picks the camera."""

import math

VIEWS = {  # start and end of the dolly, target, lens
    "low": ((-3.0, -9.0, 2.2), (1.0, -8.6, 2.6), (0, 2, 1.0), 40),
    "top": ((0.0, -5.0, 12.0), (0.0, -3.2, 13.0), (0, 0, 0), 45),
    "side": ((-7.5, -4.5, 3.0), (-6.0, -6.0, 3.4), (1.5, 1, 0.8), 55),
}


def build(ctx):
    kit = ctx.kit
    kit.light.gradient_sky(horizon="#26345F", zenith="#070B18", strength=0.5)
    kit.light.area("Sun", (7, 6, 6), (0, 0, 0), 2600, 3, color="#FFC08A")
    kit.light.area("Sky", (-7, -5, 7), (0, 0, 0), 900, 6, color="#7FA0FF")
    kit.stage.floor("#0E1730", z=-0.02)

    rod = kit.stage.cylinder((0, 0, 0.5), radius=0.13, depth=1.0, bevel=0.03, sides=32, name="Rod")
    kit.material.assign(rod, kit.material.plastic("#33487F", roughness=0.4))
    bright = kit.material.metal("#FFB454", roughness=0.25)
    size = 25
    rods = kit.scatter.copies(rod, kit.scatter.grid(size, size, step=0.42))
    frames = list(range(ctx.start - 30, ctx.end + 31, 3))
    for i, one in enumerate(rods):
        x, y = one.location.x, one.location.y
        heights = [height(x, y, (f - ctx.start) / ctx.fps) for f in frames]
        kit.easing.bake(one, "scale", frames, [(1, 1, h) for h in heights])
        kit.easing.bake(one, "location", frames, [(x, y, h / 2) for h in heights])
        if i == size * 8 + 15:
            one.data = one.data.copy()
            kit.material.assign(one, bright)
            tip = [(f, (x, y, h)) for f, h in zip(frames, heights)]
            marker(ctx, tip)

    start, end, target, lens = VIEWS[ctx.params["view"]]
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
