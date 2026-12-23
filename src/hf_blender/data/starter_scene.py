"""A scene for hf-blender: `build(ctx)` creates everything, Blender runs it on every worker.

ctx gives: scene, fps, frame_start, frame_end, frames, duration, frame(seconds), width, height, assets, params, rng.
Use ctx.rng, never unseeded randomness: each worker builds the scene again and must get the same one.
"""

import math

import bpy


def paint(name, color, roughness, metallic=0.0):
    material = bpy.data.materials.new(name)
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metallic
    return material


def area_light(location, energy, size, color, target):
    bpy.ops.object.light_add(type="AREA", location=location)
    light = bpy.context.object
    light.data.energy, light.data.size, light.data.color = energy, size, color
    light.constraints.new("TRACK_TO").target = target


def build(ctx):
    scene = ctx.scene
    world = scene.world = bpy.data.worlds.new("World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.004, 0.006, 0.014, 1)

    bpy.ops.mesh.primitive_plane_add(size=200)
    bpy.context.object.data.materials.append(paint("Floor", (0.015, 0.02, 0.035), 0.25))

    # three rings, one inside the other, turning at different speeds
    for index, color in enumerate(((1.0, 0.32, 0.05), (0.9, 0.75, 0.5), (0.05, 0.35, 0.9))):
        radius = 1.5 - 0.42 * index
        bpy.ops.mesh.primitive_torus_add(
            location=(0, 0, 1.75), major_radius=radius, minor_radius=0.13, major_segments=128, minor_segments=32
        )
        ring = bpy.context.object
        bpy.ops.object.shade_smooth()
        ring.data.materials.append(paint(f"Ring {index}", color, 0.2, metallic=1.0))
        for frame, turn in ((ctx.frame_start, 0.0), (ctx.frame_end + 1, 1.0)):
            angle = (0.35 + index * 0.6) + turn * math.pi * (index + 1)
            ring.rotation_euler = (angle, 0.4 * index, turn * math.pi)
            ring.keyframe_insert("rotation_euler", frame=frame)

    target = bpy.data.objects.new("Target", None)
    target.location = (0, 0, 1.6)
    scene.collection.objects.link(target)
    area_light((4, -4, 5), 700, 3, (1.0, 0.85, 0.7), target)
    area_light((-5, -1, 3), 350, 2, (0.4, 0.6, 1.0), target)
    area_light((0, 5, 4), 500, 4, (1.0, 0.95, 0.9), target)

    bpy.ops.object.camera_add(location=(0, -7.5, 2.4))
    camera = scene.camera = bpy.context.object
    camera.data.lens = 45
    camera.constraints.new("TRACK_TO").target = target
