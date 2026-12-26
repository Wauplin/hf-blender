"""One frame is one training picture. The same scene renders twice: once as photos, once with one flat colour per part, which gives the exact labels.

hf scene render parts.py --assets cad layouts.npz --frames 1-2000 --size 720x540 --samples 32 --finish none
hf scene render parts.py --assets cad layouts.npz --frames 1-2000 --size 720x540 --samples 1 --denoiser none --finish none --params '{"labels": true}'
"""

import bpy
import numpy as np
from mathutils import Matrix, Vector

from hf_scene import kit
from hf_scene.kit import easing


def keys(target, path, frames, values):
    """Constant steps: each frame is another picture."""
    values = np.asarray(values, float).reshape(len(frames), -1)
    easing.bake(target, path, frames, values if values.shape[1] > 1 else values[:, 0])
    for curve in easing.fcurves_of(target, path):
        n = len(curve.keyframe_points)
        curve.keyframe_points.foreach_set("interpolation", np.zeros(n, "i4"))
        curve.update()


def socket(tree, node, name):
    return (
        tree,
        f'nodes["{node.name}"].inputs[{[s.identifier for s in node.inputs].index(node.inputs[name].identifier)}].default_value',
    )


def black(tree):
    e = tree.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = (0, 0, 0, 1)
    tree.links.new(e.outputs[0], tree.nodes["Material Output"].inputs[0])


def move(obj, frames, matrices):
    loc, rot = [], []
    for m in matrices:
        m = Matrix(m)
        loc.append(m.to_translation())
        rot.append(m.to_quaternion())
    obj.rotation_mode = "QUATERNION"
    keys(obj, "location", frames, loc)
    keys(obj, "rotation_quaternion", frames, rot)


def build(ctx):
    data = np.load(ctx.root / "layouts.npz")
    labels = bool(ctx.params.get("labels"))
    scene = ctx.scene
    # each worker renders any frame: only the asked range is keyed
    frames = list(range(ctx.frame_start, ctx.frame_end + 1))
    pick = np.array(frames) - 1
    N = len(frames)
    # looks, and what hides what: the second must be the same in both passes
    rng, places = np.random.default_rng(7), np.random.default_rng(8)

    def draw(lo, hi, k=1, by=rng):
        return by.uniform(lo, hi, (len(data["camera"]), k))[pick]

    meshes = {}
    for i in sorted({int(s[0]) for s in data["slots"]}):
        bpy.ops.wm.ply_import(filepath=str(ctx.root / "cad" / f"obj_{i:06d}.ply"), global_scale=0.01)
        o = bpy.context.object
        o.data.transform(o.matrix_world)
        meshes[i] = o.data
        if "custom_normal" in o.data.attributes:
            o.data.attributes.remove(o.data.attributes["custom_normal"])  # CAD exports round every edge
        o.data.set_sharp_from_angle(angle=0.6)
        bpy.data.objects.remove(o)
    for j, (i, _) in enumerate(data["slots"]):
        mesh = meshes[int(i)].copy()
        o = bpy.data.objects.new(f"part {j}", mesh)
        scene.collection.objects.link(o)
        move(o, frames, data["objects"][pick, j])
        mat = bpy.data.materials.new(f"part {j}")
        t = mat.node_tree
        b = t.nodes["Principled BSDF"]
        mesh.materials.clear()
        mesh.materials.append(mat)
        if labels:
            e = t.nodes.new("ShaderNodeEmission")
            e.inputs[0].default_value = ((j + 1) / 255,) * 3 + (1,)
            t.links.new(e.outputs[0], t.nodes["Material Output"].inputs[0])
            continue
        grey = draw(0.42, 0.9)
        tint = draw(-0.05, 0.05, 3)
        keys(*socket(t, b, "Base Color"), frames, np.c_[np.clip(grey + tint, 0, 1), np.ones(N)])
        keys(*socket(t, b, "Roughness"), frames, draw(0.25, 0.75))
    cam = bpy.data.cameras.new("Camera")
    cam.sensor_width = 36
    cam.lens = float(data["focal"]) / data["size"][0] * 36
    cam.clip_end = 100
    c = bpy.data.objects.new("Camera", cam)
    scene.collection.objects.link(c)
    scene.camera = c
    move(c, frames, data["camera"][pick])
    scene.render.dither_intensity = 0
    scene.render.use_motion_blur = False
    scene.view_settings.view_transform = "Raw" if labels else "Standard"
    # clutter that is not in the catalogue: boxes, tubes, printed cards
    many = 9
    for k in range(many):
        o = (
            kit.stage.box((0, 0, 0), (1, 1, 1), 0.03)
            if k % 3 == 0
            else kit.stage.cylinder((0, 0, 0), 0.5, 1, 0.03, sides=48)
            if k % 3 == 1
            else kit.stage.box((0, 0, 0), (1, 1, 1), 0)
        )
        o.name = f"clutter {k}"
        size = draw(0.15, 1.3, 3, places) if k % 3 < 2 else np.c_[draw(0.8, 2.2, 2, places), np.full(N, 0.01)]
        far = draw(1.4, 4.2, 1, places)[:, 0]
        a = draw(0, 2 * np.pi, 1, places)[:, 0]
        there = draw(0, 1, 1, places)[:, 0] < 0.45
        loc = np.c_[far * np.cos(a), far * np.sin(a), np.where(there, size[:, 2] / 2, -300)]
        keys(o, "location", frames, loc)
        keys(o, "scale", frames, size)
        keys(o, "rotation_euler", frames, np.c_[np.zeros((N, 2)), draw(0, 6.3, 1, places)])
        mat = bpy.data.materials.new(f"clutter {k}")
        t = mat.node_tree
        b = t.nodes["Principled BSDF"]
        o.data.materials.clear()
        o.data.materials.append(mat)
        if labels:
            black(t)
            continue
        ck = t.nodes.new("ShaderNodeTexChecker")
        xy = t.nodes.new("ShaderNodeTexCoord")
        t.links.new(xy.outputs["Object"], ck.inputs["Vector"])
        t.links.new(ck.outputs[0], b.inputs["Base Color"])
        one = draw(0, 1, 3) ** 1.5
        two = one if k % 3 < 2 else draw(0, 0.1, 3)
        one = one if k % 3 < 2 else draw(0.7, 0.9, 3)
        for name, v in (("Color1", one), ("Color2", two)):
            keys(*socket(t, ck, name), frames, np.c_[v, np.ones(N)])
        keys(*socket(t, ck, "Scale"), frames, draw(3, 14))
        keys(*socket(t, b, "Roughness"), frames, draw(0.2, 0.9))
    if labels:
        kit.light.background((0, 0, 0), 0)
        scene.cycles.pixel_filter_type = "BOX"
        scene.cycles.filter_width = 0.01
        scene.cycles.max_bounces = 0
        return
    # the table: three patterns mixed by chance, from plain dark cloth to loud chips
    table = kit.stage.floor("#808080", 60)
    mat = bpy.data.materials.new("table")
    t = mat.node_tree
    b = t.nodes["Principled BSDF"]
    table.data.materials.clear()
    table.data.materials.append(mat)
    g = t.nodes.new("ShaderNodeNewGeometry")
    vo = t.nodes.new("ShaderNodeTexVoronoi")
    no = t.nodes.new("ShaderNodeTexNoise")
    st = t.nodes.new("ShaderNodeMapping")
    t.links.new(g.outputs["Position"], st.inputs[0])
    keys(*socket(t, st, "Scale"), frames, np.c_[draw(0.4, 5), draw(0.4, 2), np.ones(N)])
    keys(*socket(t, st, "Rotation"), frames, np.c_[np.zeros((N, 2)), draw(0, 6.3)])
    t.links.new(st.outputs[0], vo.inputs["Vector"])
    t.links.new(st.outputs[0], no.inputs["Vector"])
    no.inputs["Detail"].default_value = 8
    keys(*socket(t, vo, "Scale"), frames, draw(2, 14))
    keys(*socket(t, no, "Scale"), frames, draw(0.5, 12))
    bw = t.nodes.new("ShaderNodeSeparateColor")
    t.links.new(vo.outputs["Color"], bw.inputs[0])
    m1 = t.nodes.new("ShaderNodeMix")
    t.links.new(bw.outputs[0], m1.inputs[2])
    t.links.new(no.outputs[0], m1.inputs[3])
    t.animation_data_create()
    m1.inputs[0].default_value = 0.5
    keys(t, f'nodes["{m1.name}"].inputs[0].default_value', frames, draw(0, 1))
    m2 = t.nodes.new("ShaderNodeMix")
    m2.data_type = "RGBA"
    t.links.new(m1.outputs[0], m2.inputs[0])
    t.links.new(m2.outputs[2], b.inputs["Base Color"])
    dark = draw(0, 1) < 0.35
    warm = np.array([1, 0.78, 0.5])
    one = np.where(
        dark, draw(0.003, 0.02) * np.ones(3), np.where(draw(0, 1) < 0.5, draw(0.05, 0.8) * warm, draw(0, 0.8, 3))
    )
    two = np.where(dark, one * draw(1, 2.5), np.clip(one * draw(0.25, 1.6), 0, 1))
    for n, v in ((6, one), (7, two)):
        keys(t, f'nodes["{m2.name}"].inputs[{n}].default_value', frames, np.c_[v, np.ones(N)])
    keys(*socket(t, b, "Roughness"), frames, draw(0.35, 0.95))
    for k in range(2):
        lamp = kit.light.area(f"lamp {k}", (0, 0, 10), (0, 0, 0), 100, 3)
        lamp.data.size = lamp.data.size_y = 3
        a, h, r = draw(0, 6.3)[:, 0], draw(6, 16)[:, 0], draw(0, 12)[:, 0]
        pos = np.c_[r * np.cos(a), r * np.sin(a), h]
        keys(lamp, "location", frames, pos)
        keys(lamp, "rotation_euler", frames, [(-Vector(p)).to_track_quat("-Z", "Y").to_euler()[:] for p in pos])
        keys(lamp.data, "energy", frames, np.exp(draw(np.log(150), np.log(1900)))[:, 0] * (1, 0.5)[k])
        heat = draw(0, 1)
        keys(lamp.data, "color", frames, np.c_[np.ones(N), 0.82 + 0.16 * heat, 0.62 + 0.38 * heat])
    kit.light.background((1, 1, 1), 1)
    w = scene.world.node_tree
    bg = next(n for n in w.nodes if n.type == "BACKGROUND")
    keys(*socket(w, bg, "Strength"), frames, draw(0.08, 0.9))
