"""An empty page: the words are in film.toml."""

from hf_scene import kit


def build(ctx):
    kit.light.background("#D2D0CC", 1.0)
    ctx.scene.view_settings.view_transform = "Standard"
    ctx.scene.view_settings.look = "None"
    import bpy

    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    ctx.scene.collection.objects.link(camera)
    ctx.scene.camera = camera
