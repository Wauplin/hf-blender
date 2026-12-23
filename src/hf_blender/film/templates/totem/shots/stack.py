"""Five shapes fall and stack up while the camera turns around them."""

import totem


def build(ctx):
    kit = ctx.kit
    kit.stage.cyclorama(ctx.palette["bg"])
    kit.light.studio(target=(0, 0, 1.6), scale=1.6, warmth=0.4)

    parts = totem.build(ctx, totem.materials(ctx))
    kit.reveal.drop(parts, start=ctx.frame(0.0), length=22, stagger=7, height=4.5, order="given")

    # The words stand on the left (above, in a vertical film): look past the totem to leave them room.
    aside = 0.0 if ctx.portrait else -1.9
    rig = kit.camera.Rig(target=(aside, 0, 2.3 if ctx.portrait else 1.65), lens=55, frames=(ctx.start, ctx.end))
    rig.orbit(radius=rig.distance_for(3.4, 4.6), start=-20, end=8, height=1.5, height_to=0.7)
    rig.push_in(0.1)
    rig.handheld(0.15)
    rig.bake()
