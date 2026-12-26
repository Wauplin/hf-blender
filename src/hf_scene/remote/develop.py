"""Runs inside Blender: EXR files -> small WebP pictures with the look of their scene (AgX, exposure...)."""

import json
import sys

import bpy

scene = bpy.context.scene
for job in json.loads(sys.argv[sys.argv.index("--") + 1]):
    image, view = bpy.data.images.load(job["source"]), dict(job["view"])
    scene.display_settings.display_device = view.pop("display_device")
    for key in ("view_transform", "look", "exposure", "gamma"):
        setattr(scene.view_settings, key, view[key])
    factor = min(1.0, job["size"] / max(image.size))
    if factor < 1:
        image.scale(max(1, round(image.size[0] * factor)), max(1, round(image.size[1] * factor)))
    settings = scene.render.image_settings
    settings.file_format = "WEBP"
    settings.color_mode = "RGBA" if image.channels == 4 else "RGB"
    settings.quality = 84
    image.save_render(job["target"], scene=scene)
