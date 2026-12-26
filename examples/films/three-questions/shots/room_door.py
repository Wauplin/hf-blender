"""From the door. params: layout, home (somebody at the basin)."""

import figure
import room

from hf_scene.kit import easing


def build(ctx):
    plan, eye, _ = room.make(ctx, ctx.params["layout"], "door")
    if ctx.params.get("home"):
        you = figure.together([*figure.seated(), *figure.wheelchair()], "You")
        you.location = (eye.x - 0.045, eye.y, 0)
    camera = room.camera(ctx.scene, (0.70, -1.38, 1.38), (1.21, 1.5, 0.92), 26)
    start, end = ((0.62, -1.45, 1.38), (0.74, -1.30, 1.37)) if not ctx.params.get("home") else ((0.66, -1.22, 1.36), (0.60, -1.34, 1.37))
    frames = range(ctx.start - 15, ctx.end + 16)
    at = [(f - ctx.start) / ctx.frames for f in frames]
    easing.bake(camera, "location", list(frames), [[a + (b - a) * t for a, b in zip(start, end)] for t in at])
