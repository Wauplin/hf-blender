"""Close on the materials; the focus moves from the wood to the ball."""

import totem


def build(ctx):
    kit = ctx.kit
    kit.stage.cyclorama(ctx.palette["bg"])
    kit.light.softbox(target=(0, 0, 1.6), scale=1.4, power=0.8)

    parts = totem.build(ctx, totem.materials(ctx))
    drum, ball = parts[1], parts[3]
    ctx.anchor("ring", (0.55, -0.3, 1.5))

    rig = kit.camera.Rig(lens=70, frames=(ctx.start, ctx.end))
    rig.dolly((-2.6, -5.2, 1.5), (1.3, -5.6, 2.2))
    rig.look_at((0, 0, 1.35), (0, 0, 1.75))
    rig.focus(pull=[(0.0, (0.0, -0.5, 1.0)), (0.35, (0.0, -0.5, 1.0)), (0.75, (0.06, -0.48, 2.05))], fstop=1.8)
    rig.handheld(0.2, seed=2)
    rig.bake()
