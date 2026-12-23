"""Test scene: glass and metal balls orbiting under area lights. About 1 s per 720p frame on an L4."""

import math

import bpy


def material(name, color, roughness, metallic=0.0, transmission=0.0):
    mat = bpy.data.materials.new(name)
    shader = mat.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Transmission Weight"].default_value = transmission
    return mat


def build(ctx):
    world = bpy.data.worlds.new("World")
    world.color = (0.03, 0.04, 0.07)
    ctx.scene.world = world
    bpy.ops.mesh.primitive_plane_add(size=80)
    bpy.context.object.data.materials.append(material("Floor", (0.12, 0.13, 0.16), 0.35))
    center = bpy.data.objects.new("Center", None)
    ctx.scene.collection.objects.link(center)
    count = ctx.params.get("balls", 9)
    for i in range(count):
        angle = i / count * math.tau
        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=0.55 + 0.25 * ctx.rng.random(),
            segments=64,
            ring_count=32,
            location=(3 * math.cos(angle), 3 * math.sin(angle), 0.9),
        )
        ball = bpy.context.object
        bpy.ops.object.shade_smooth()
        hue = [(0.95, 0.35, 0.1), (0.1, 0.5, 0.95), (0.95, 0.85, 0.7)][i % 3]
        ball.data.materials.append(
            material(f"Ball{i}", hue, 0.08 + 0.1 * (i % 2), metallic=i % 3 == 0, transmission=i % 3 == 1)
        )
        ball.parent = center
    for frame, angle in ((ctx.frame_start, 0), (ctx.frame_end + 1, math.tau / 3)):
        center.rotation_euler.z = angle
        center.keyframe_insert("rotation_euler", frame=frame)
    for x, y, energy in ((5, -4, 900), (-6, -2, 500), (0, 7, 700)):
        bpy.ops.object.light_add(type="AREA", location=(x, y, 6))
        light = bpy.context.object
        light.data.energy, light.data.size = energy, 3
        track = light.constraints.new("TRACK_TO")
        track.target = center
    bpy.ops.object.camera_add(location=(0, -10, 4.2), rotation=(1.2, 0, 0))
    ctx.scene.camera = bpy.context.object
