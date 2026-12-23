"""Test scene for EEVEE: glowing bars that pulse, seen by a camera that moves forward."""

import math

import bpy


def build(ctx):
    scene = ctx.scene
    scene.render.engine = "BLENDER_EEVEE"
    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.002, 0.002, 0.008, 1)
    scene.world = world
    floor = bpy.data.materials.new("Floor")
    shader = floor.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (0.02, 0.02, 0.03, 1)
    shader.inputs["Roughness"].default_value = 0.2
    bpy.ops.mesh.primitive_plane_add(size=100)
    bpy.context.object.data.materials.append(floor)
    for i in range(12):
        glow = bpy.data.materials.new(f"Glow{i}")
        shader = glow.node_tree.nodes["Principled BSDF"]
        shader.inputs["Emission Color"].default_value = (0.1 + 0.07 * i, 0.3, 1 - 0.07 * i, 1)
        strength = shader.inputs["Emission Strength"]
        for step in range(5):
            strength.default_value = 6 + 5 * math.sin(i + step * math.pi / 2)
            strength.keyframe_insert("default_value", frame=ctx.frame_start + step * ctx.frames // 4)
        bpy.ops.mesh.primitive_cube_add(size=1, location=(-3 if i % 2 else 3, i * 2, 1.5), scale=(0.15, 0.15, 3))
        bpy.context.object.data.materials.append(glow)
    bpy.ops.object.camera_add(location=(0, -8, 1.6), rotation=(math.pi / 2, 0, 0))
    camera = scene.camera = bpy.context.object
    camera.keyframe_insert("location", frame=ctx.frame_start)
    camera.location.y = 4
    camera.keyframe_insert("location", frame=ctx.frame_end)
