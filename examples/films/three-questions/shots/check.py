"""The model from straight above at the hour of the aerial photo, then the photo itself, with the edges of the computed shadows in red."""

import bpy
import place

from hf_scene import kit
from hf_scene.kit import easing


def build(ctx):
    scene = ctx.scene
    place.make(ctx, "today", people=False)
    place.sunlight(scene, (2024, 8, 27), lambda _: 15 + 5 / 60, [ctx.start], energy=2.5)
    kit.light.background("#C9DCF2", 0.42)
    scene.view_settings.view_transform, scene.view_settings.look = "Standard", "None"
    wide = 232.0
    camera = place.camera(scene, "Map", (14, 6, 900), (14, 6, 0), 50)
    camera.rotation_euler = (0, 0, 0)
    camera.data.type, camera.data.ortho_scale = "ORTHO", wide
    start, end = ctx.frame(2.1), ctx.frame(3.7)
    left, right = 14 - wide / 2 - 3, 14 + wide / 2 + 3
    keys = {start: left, end: right}
    photo(ctx, keys)
    bar = kit.solid.box("Edge of the photo", (-0.225, 0.225, -144, 156, 459.95, 460.05))
    kit.material.assign(bar, kit.material.glow("#FFFFFF", 1.0, name="Bar"))
    bar.visible_shadow = False
    easing.animate(bar, "location", {f: (x, 0, 0) for f, x in keys.items()}, ease="smoother")


def photo(ctx, keys):
    data = bpy.data.meshes.new("Photo")
    data.from_pydata([(-175, -175, 0), (175, -175, 0), (175, 175, 0), (-175, 175, 0)], [], [(0, 1, 2, 3)])
    data.uv_layers.new(name="UV").data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    obj = bpy.data.objects.new("Photo", data)
    obj.location.z = 450
    bpy.context.scene.collection.objects.link(obj)
    obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
    material = bpy.data.materials.new("Photo")
    material.use_nodes = True
    tree = material.node_tree
    nodes, links = tree.nodes, tree.links
    nodes.clear()
    end, choose, clear, glow, mix, edges, picture, where, split, before = (nodes.new(f"ShaderNode{k}") for k in ("OutputMaterial", "MixShader", "BsdfTransparent", "Emission", "Mix", "TexImage", "TexImage", "NewGeometry", "SeparateXYZ", "Math"))
    picture.image = bpy.data.images.load(str(ctx.asset("photo.jpg")))
    picture.interpolation = "Cubic"
    edges.image = bpy.data.images.load(str(ctx.asset("edges.png")))
    edges.image.colorspace_settings.name = "Non-Color"
    mix.data_type = "RGBA"
    mix.inputs[7].default_value = (*kit.rgb("#FF3B1F"), 1)
    links.new(edges.outputs[0], mix.inputs[0])
    links.new(picture.outputs[0], mix.inputs[6])
    links.new(mix.outputs[2], glow.inputs[0])
    links.new(where.outputs["Position"], split.inputs[0])
    before.operation = "LESS_THAN"
    links.new(split.outputs[0], before.inputs[0])
    easing.animate(before.inputs[1], "default_value", keys, ease="smoother")
    links.new(before.outputs[0], choose.inputs[0])
    links.new(clear.outputs[0], choose.inputs[1])
    links.new(glow.outputs[0], choose.inputs[2])
    links.new(choose.outputs[0], end.inputs[0])
    data.materials.append(material)
