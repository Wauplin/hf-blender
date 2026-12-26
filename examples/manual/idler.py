"""Pictures without words from the parts of a CAD file: one per step, all of it apart, all of it together, and what a release changed.

hf scene image idler.py --assets idler --vary page=1,2,3,4,5,6,7,apart,together,before,after --draft
The folder `idler` comes from parts.py (meshes in place) and sequence.py (steps that were checked for collisions).
"""

import json
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

from hf_scene import kit

MM = 0.05  # one Blender unit is 20 mm
CENTRE = Vector((-52, -8, 78))
OUT = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}
AWAY = {  # how far a part waits, in mm, in its own step and in the view of all parts
    1: (0, 0), 3: (14, 14), 5: (20, 22), 4: (30, 31), 6: (39, 40), 0: (34, 62), 9: (20, 14), 10: (42, 58), 8: (24, 30), 7: (62, 88), 11: (16, 26), 12: (34, 46)}  # fmt: skip


def outline(obj, thick=0.011):
    """A dark line around a shape: a slightly larger copy whose inside alone is seen."""
    ink = bpy.data.materials.get("Ink") or bpy.data.materials.new("Ink")
    ink.use_nodes = True
    tree = ink.node_tree
    tree.nodes.clear()
    out, mix = tree.nodes.new("ShaderNodeOutputMaterial"), tree.nodes.new("ShaderNodeMixShader")
    face, clear, dark, path = (
        tree.nodes.new(n)
        for n in ("ShaderNodeNewGeometry", "ShaderNodeBsdfTransparent", "ShaderNodeEmission", "ShaderNodeLightPath")
    )
    dark.inputs["Color"].default_value = (0.012, 0.016, 0.022, 1)
    both = tree.nodes.new("ShaderNodeMath")
    both.operation = "MULTIPLY"
    tree.links.new(face.outputs["Backfacing"], both.inputs[0])
    tree.links.new(path.outputs["Is Camera Ray"], both.inputs[1])
    tree.links.new(both.outputs[0], mix.inputs[0])
    tree.links.new(clear.outputs[0], mix.inputs[1])
    tree.links.new(dark.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], out.inputs[0])
    shell = obj.copy()
    shell.data = obj.data.copy()
    bpy.context.scene.collection.objects.link(shell)
    shell.data.materials.clear()
    shell.data.materials.append(ink)
    shell.name = obj.name + " outline"
    grow = shell.modifiers.new("Grow", "DISPLACE")
    grow.strength, grow.mid_level = thick, 0
    shell.visible_shadow = shell.visible_diffuse = shell.visible_glossy = False
    return shell


def load(path, name, material, matrix=None):
    bpy.ops.wm.stl_import(filepath=str(path))
    obj = bpy.context.selected_objects[0]
    obj.name = name
    to_scene = Matrix.Scale(MM, 4) @ Matrix.Translation(-CENTRE)
    obj.data.transform(to_scene @ (matrix or Matrix()))
    obj.matrix_world = Matrix()
    import bmesh

    edit = bmesh.new()
    edit.from_mesh(obj.data)
    bmesh.ops.remove_doubles(edit, verts=edit.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(edit, faces=edit.faces)
    edit.to_mesh(obj.data)
    edit.free()
    kit.material.assign(obj, material)
    obj.data.shade_smooth()
    split = obj.modifiers.new("Edges", "EDGE_SPLIT")
    split.split_angle = math.radians(28)
    return obj


def rod(a, b, radius, material, name="Path"):
    a, b = Vector(a), Vector(b)
    obj = kit.stage.cylinder((a + b) / 2, radius, (b - a).length, 0, 24, name=name)
    obj.rotation_euler = (b - a).to_track_quat("Z", "Y").to_euler()
    obj.data.materials.clear()
    obj.data.materials.append(material)
    obj.visible_shadow = False
    return obj


def arrow(tip, way, length, material):
    """Points at the place of the part, along its path."""
    way = Vector(OUT[way])
    rod(tip + way * length, tip + way * 0.16, 0.034, material, "Arrow")
    head = kit.stage.cylinder(tip + way * 0.1, 0.1, 0.22, 0, 32, top=0, name="Arrow head")
    head.rotation_euler = (-way).to_track_quat("Z", "Y").to_euler()
    head.data.materials.clear()
    head.data.materials.append(material)
    head.visible_shadow = False


def build(ctx):
    folder = next(
        p
        for p in (Path(ctx.root) / "idler", Path(ctx.root), Path(__file__).parent / "idler")
        if (p / "parts.json").exists()
    )
    page = str(ctx.params.get("page", "together"))
    facts = {p["i"]: p for p in json.loads((folder / "parts.json").read_text())["parts"]}
    steps = json.loads((folder / "sequence.json").read_text())["steps"]
    m = kit.material
    grey, blue = m.plastic("#D9D6CE", 0.55, "Placed"), m.plastic("#2F7FD6", 0.42, "New")
    steel, steel_new = m.metal("steel", 0.32, name="Steel"), m.metal("#7FB2EE", 0.3, name="New steel")
    red, line = m.glow("#E0502A", 1.0, "Arrow"), m.glow("#8D9499", 1.0, "Line")
    printed = {0, 1, 10}
    box = lambda i: (Vector(facts[i]["box"][:3]), Vector(facts[i]["box"][3:]))  # noqa: E731
    there = lambda v: (Vector(v) - CENTRE) * MM  # noqa: E731
    points = []

    def show(i, new=False, move=(0, 0, 0)):
        obj = load(
            folder / facts[i]["file"],
            facts[i]["name"],
            (blue if new else grey) if i in printed else (steel_new if new else steel),
        )
        obj.location = Vector(move) * MM
        outline(obj).location = obj.location
        lo, hi = box(i)
        points.extend(
            there(Vector((x, y, z)) + Vector(move)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)
        )
        return obj

    def trail(i, way, far):
        """From the part that waits to its place: a thin line through its middle."""
        lo, hi = box(i)
        middle, out = (lo + hi) / 2, Vector(OUT[way])
        rod(there(middle), there(middle + out * far), 0.009, line)

    if page in ("before", "after"):
        # the arm of release 2.4r1 and of 2.4r2, in the place that the CAD file gives to the second one
        to_place = Matrix(((0, -1, 0, 75.5), (0, 0, 1, -14.5), (-1, 0, 0, 203.0), (0, 0, 0, 1)))
        old = page == "before"
        file = folder / ("before-tensioner_left.stl" if old else "published-tensioner_left.stl")
        arm = load(file, "Arm", grey, to_place @ Matrix.Translation((11, 21, 0) if old else (0, 0, 0)))
        outline(arm)
        up = 5.0 if old else 0.0
        for i in (3, 5, 4, 6, 9, 12):
            show(i, new=i == 12, move=(0, 0, up) if i in (9, 12) else (0, 0, 0))
        lo, hi = box(12)
        height = (lo.z + hi.z) / 2
        rod(there((-36, -52, height + up)), there((-36, 14, height + up)), 0.018, red, "Axis of the screw")
        rod(
            there((-72, -7.5, 73)),
            there((-28, -7.5, 73)),
            0.018,
            blue_line := m.glow("#2F7FD6", 1.0, "Blue line"),
            "Middle of the pulley",
        )
        rod(there((-36, -7.5, 73)), there((-36, -7.5, 73 + 0.01)), 0.03, blue_line)
        points[:] = [there(v) for v in ((-72, -45, 55), (-28, 8, 101))]
    elif page == "together":
        for step in steps:
            for parts, _ in step:
                for i in parts:
                    if i != 9 or parts == [9]:
                        show(i)
    elif page == "apart":
        for step in steps:
            for parts, way in step:
                far = AWAY[parts[0]][1]
                for i in parts:
                    if parts == [9]:
                        continue
                    move = Vector(OUT[way]) * far if way else Vector((0, 0, 0))
                    if i == 9:
                        move += Vector((0, AWAY[9][1], 0))
                    show(i, move=move)
                if way and parts != [9]:
                    trail(parts[0], way, far)
    else:
        number = int(page)
        for n, step in enumerate(steps[:number], 1):
            if number == 4 and n < 4:
                continue
            for parts, way in step:
                if n < number:
                    if parts != [9]:
                        for i in parts:
                            show(i)
                    continue
                far = AWAY[parts[0]][0]
                for i in parts:
                    show(i, new=True, move=Vector(OUT[way]) * far if way else (0, 0, 0))
                if way:
                    lo, hi = box(parts[0])
                    middle, out = (lo + hi) / 2, Vector(OUT[way])
                    trail(parts[0], way, far)
                    if parts[0] not in (5, 4, 11):  # one arrow for a stack
                        half = sum(abs(o) * (h - b) / 2 for o, h, b in zip(out, hi, lo))
                        side = Vector((9, 0, 0)) if way in "+z-z" and parts[0] in (3, 6) else Vector((0, 0, 0))
                        gap = far - 2 * half
                        if gap > 6:
                            arrow(there(middle + out * (half + 1.5) + side), way, (gap - 3) * MM, red)
                        else:
                            aside = (
                                Vector((0, -1, 0)) * ((hi.y - lo.y) / 2 + 7)
                                if way in ("+x", "+z", "-z")
                                else Vector((1, 0, 0)) * ((hi.x - lo.x) / 2 + 6)
                            )
                            arrow(there(middle + aside + out * 2), way, max(far, 14) * MM, red)
        if number == 4:
            show(10)

    # the same direction for all the pages: the reader never turns the object in the head
    look = Vector((0.62, -0.86, 0.52)).normalized()
    data = bpy.data.cameras.new("Page")
    data.type = "ORTHO"
    camera = bpy.data.objects.new("Page", data)
    ctx.scene.collection.objects.link(camera)
    camera.rotation_euler = look.to_track_quat("Z", "Y").to_euler()
    bpy.context.view_layer.update()
    turn = camera.rotation_euler.to_matrix()
    flat = [turn.transposed() @ p for p in points]
    wide = [max(p[k] for p in flat) - min(p[k] for p in flat) for k in (0, 1)]
    middle = Vector([(max(p[k] for p in flat) + min(p[k] for p in flat)) / 2 for k in range(3)])
    ratio = ctx.width / ctx.height
    fit = max(wide[0], wide[1] * ratio) if ratio >= 1 else max(wide[0] / ratio, wide[1])
    fixed = {"1": 4.6, "2": 4.6}.get(page, 0)
    data.ortho_scale = max(fit * 1.12, fixed)
    camera.location = turn @ middle + look * 30
    ctx.scene.camera = camera

    kit.light.background((1, 1, 1), 0.55)
    kit.light.area("Key", (-3, -9, 9), (0, 0, 0), 900, 5)
    kit.light.area("Fill", (9, -3, 3), (0, 0, 0), 260, 5)
    ctx.scene.view_settings.view_transform = "Standard"
    ctx.scene.render.film_transparent = True
