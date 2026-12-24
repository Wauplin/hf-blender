r"""A silk skirt that rises when the waist spins fast, and falls when it slows down.

The cloth comes from twirl_sim.py (baked, 6,840 quads).

hf blender bake   examples/loops/twirl_sim.py --fps 30
hf blender render examples/loops/twirl.py --assets examples/loops/bakes/twirl-sim examples/loops/twirl_sim.py \
    --frames 1-150 --fps 30 --size 1080x1080
"""

import math

import bpy
import numpy as np
from mathutils import Vector
from twirl_sim import HEIGHT, PERIOD, SWING, TURNS, body_profile, lathe, skirt_mesh, turn

from hf_blender import kit


def silk(outside, inside):
    """Two colours, one per side, with the soft highlight of a satin weave."""
    material = kit.material.plastic(outside, roughness=0.42, name="Silk")
    tree = material.node_tree
    shader = tree.nodes["Principled BSDF"]
    shader.inputs["Sheen Weight"].default_value = 0.35
    shader.inputs["Sheen Roughness"].default_value = 0.35
    shader.inputs["Anisotropic"].default_value = 0.5
    side, mix = tree.nodes.new("ShaderNodeNewGeometry"), tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (*kit.rgb(outside), 1)
    mix.inputs[7].default_value = (*kit.rgb(inside), 1)
    tree.links.new(side.outputs["Backfacing"], mix.inputs["Factor"])
    tree.links.new(mix.outputs[2], shader.inputs["Base Color"])
    # a little light goes through
    through, blend = tree.nodes.new("ShaderNodeBsdfTranslucent"), tree.nodes.new("ShaderNodeMixShader")
    tree.links.new(mix.outputs[2], through.inputs["Color"])
    blend.inputs[0].default_value = 0.18
    tree.links.new(shader.outputs[0], blend.inputs[1])
    tree.links.new(through.outputs[0], blend.inputs[2])
    tree.links.new(blend.outputs[0], tree.nodes["Material Output"].inputs["Surface"])
    return material


def build(ctx):
    assert ctx.frames == PERIOD
    frames = np.arange(ctx.frame_start - 1, ctx.frame_end + 2)
    angles = [
        turn(frame - ctx.frame_start + 1, ctx.params.get("turns", TURNS), ctx.params.get("swing", SWING))
        for frame in frames
    ]
    link = ctx.scene.collection.objects.link

    skirt = bpy.data.objects.new("Skirt", skirt_mesh())
    skirt.location.z = HEIGHT
    link(skirt)
    kit.bake.play_mesh(skirt, ctx.root / "bakes/twirl-sim/skirt.pc2", first=ctx.frame_start)
    fine = skirt.modifiers.new("Fine", "SUBSURF")
    fine.levels = fine.render_levels = 2
    kit.material.assign(skirt, silk("#C8203A", "#F2A541"))
    kit.bake.keyframes(skirt, "rotation_euler", 2, frames, angles)

    # the dancer: turned wood, porcelain and brass, like a chess piece
    porcelain = kit.material.ceramic("#F1E9DC", roughness=0.18)
    brass = kit.material.metal("brass", roughness=0.2)
    legs = [(body_profile(HEIGHT * i / 40) - 0.012, HEIGHT * i / 40) for i in range(41)]
    top = HEIGHT + np.array([0.0, 0.03, 0.1, 0.24, 0.40, 0.52, 0.60, 0.66, 0.70, 0.74, 0.80, 0.84])
    girth = [0.185, 0.178, 0.172, 0.20, 0.245, 0.25, 0.215, 0.14, 0.085, 0.066, 0.062, 0.066]
    torso = lathe("Torso", list(zip(girth, top)))
    head = [
        (max(0.0005, 0.155 * math.sin(math.pi * i / 32)), HEIGHT + 0.99 - 0.185 * math.cos(math.pi * i / 32))
        for i in range(33)
    ]
    belt = [
        (0.19 + 0.022 * math.cos(math.tau * i / 16), HEIGHT + 0.012 + 0.03 * math.sin(math.tau * i / 16))
        for i in range(17)
    ]
    collar = [
        (0.068 + 0.012 * math.cos(math.tau * i / 16), HEIGHT + 0.80 + 0.014 * math.sin(math.tau * i / 16))
        for i in range(17)
    ]
    for obj, material in (
        (lathe("Legs", legs), porcelain),
        (torso, porcelain),
        (lathe("Head", head), porcelain),
        (lathe("Belt", belt), brass),
        (lathe("Collar", collar), brass),
    ):
        link(obj)
        kit.material.assign(obj, material)
        obj.data.shade_smooth()

    foot = [
        (0.0005, 0.0),
        (0.78, 0.0),
        (0.8, -0.015),
        (0.8, -0.1),
        (0.76, -0.12),
        (0.84, -0.14),
        (0.86, -0.16),
        (0.86, -0.3),
    ]
    base = lathe("Base", foot[::-1], 160)
    link(base)
    base.modifiers.new("Edges", "EDGE_SPLIT").split_angle = math.radians(35)
    kit.material.assign(base, kit.material.wood("#3B2A26", roughness=0.25, name="Ebony"))

    kit.stage.cyclorama("#E3BFAE", width=40, back=5.0, radius=4.0, roughness=0.75).location.z = -0.3
    aim = Vector((0, 0, 1.48))
    kit.light.background("#E8D3CC", 0.35)
    kit.light.area("Key", (-3.4, -3.0, 5.4), aim, 420, 1.4, 1.4, "#FFE7CE")
    kit.light.area("Rim", (3.0, 2.4, 3.8), aim, 380, 0.6, 2.6, "#FFC9A8")
    kit.light.area("Low", (2.6, -3.4, 0.4), aim, 90, 2.0, 1.2, "#FF9E8A")

    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    link(camera)
    ctx.scene.camera = camera
    camera.data.lens = 78
    camera.location = aim + Vector((0, -8.6, 1.5))
    camera.rotation_euler = (aim - camera.location).to_track_quat("-Z", "Y").to_euler()
    ctx.scene.render.use_motion_blur, ctx.scene.render.motion_blur_shutter = True, 0.35
    ctx.scene.view_settings.look = "AgX - Medium High Contrast"
