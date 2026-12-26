"""From straight above: the circle that the scene measured, and the one that is wanted (dashed). params: layout, turns (the person rolls in and turns once)."""

import math

import bpy
import figure
import room

import numpy as np
from hf_scene import kit
from hf_scene.kit import easing


def build(ctx):
    plan, _, found = room.make(ctx, ctx.params["layout"], "above")
    enough = 2 * found.radius >= 1.5
    ink = kit.material.glow(room.GREEN if enough else room.RED, 1.25, name="Circle")
    room.circle("Free circle", found.x, found.y, found.radius - 0.012, ink, ctx.frame(0.2), ctx.frame(1.0) - ctx.frame(0.2), thick=0.012)
    room.circle("Wanted", found.x, found.y, 0.75, kit.material.glow(room.INK, 1.0, name="Wanted"), 0, 0, dashes=36, thick=0.0055)

    you = figure.together([*figure.seated(hands="wheels"), *figure.wheelchair()], "You")
    door = sum(plan["door"]) / 2
    waits = (door, -0.72)  # the axle, in the hall
    frames = np.arange(ctx.start - 20, ctx.end + 21)
    if not ctx.params.get("turns"):
        path = [(waits, math.pi / 2)] * len(frames)
    else:
        arrive, turn, stop = ctx.frame(0.9), ctx.frame(1.1), ctx.frame(3.9)
        path = []
        for f in frames:
            t = easing.ease("smoother", (f - ctx.start - 4) / (arrive - ctx.start + 12))
            spin = easing.ease("smoother", (f - turn - 10) / (stop - turn - 10))
            x, y = waits[0] + (found.x - waits[0]) * easing.ease("smoother", t), waits[1] + (found.y - waits[1]) * t
            heading = math.pi / 2 - 0.16 * math.sin(math.pi * t) - math.tau * spin
            path.append(((x, y), heading))
    frames = [int(f) for f in frames]
    easing.bake(you, "location", frames, [(x - room.AXLE * math.cos(a), y - room.AXLE * math.sin(a), 0) for (x, y), a in path])
    easing.bake(you, "rotation_euler", frames, [(0, 0, a) for _, a in path])

    obj = room.camera(ctx.scene, (0, 0, 8), (0, 0, 0), 50)
    obj.rotation_euler = (0, 0, 0)
    obj.data.type, obj.data.ortho_scale = "ORTHO", 3.62 * ctx.aspect
    obj.location = (1.1 + 1.42, 0.76, 8)
    page = kit.stage.floor("#EFEBE3", size=40, z=-0.11)
    page.visible_shadow = False

