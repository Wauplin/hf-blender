"""The crossing from the opposite corner. params: version, move (camera path), settle (seconds after which the camera stands still)."""

import bpy
import street
from mathutils import Vector

from hf_scene.kit import easing


def build(ctx):
    street.read(ctx)
    look = street.looks()
    street.show(street.scenery(look), (0, 0, 0))
    street.make(ctx.params["version"], look)
    street.daylight(ctx.scene)
    a, b, target = [Vector(p) for p in ctx.params["move"]]
    camera = bpy.data.objects.new("Corner", bpy.data.cameras.new("Corner"))
    camera.data.lens, camera.data.clip_end = ctx.params.get("lens", 35), 500
    ctx.scene.collection.objects.link(camera)
    ctx.scene.camera = camera
    frames = list(range(ctx.start - 20, ctx.end + 21))
    if settle := ctx.params.get("settle"):
        places = [a.lerp(b, easing.ease("out_cubic", (f - ctx.start + 10) / (settle * ctx.fps + 10))) for f in frames]
    else:
        places = [a.lerp(b, (f - ctx.start) / ctx.frames) for f in frames]
    easing.bake(camera, "location", frames, [tuple(p) for p in places])
    easing.bake(camera, "rotation_euler", frames, [tuple((target - p).to_track_quat("-Z", "Y").to_euler()) for p in places])
