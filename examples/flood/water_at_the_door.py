"""What does "8.62 m at Austerlitz" mean at a street corner near the Gare de Lyon, in Paris? One scene, one number to vary.

    hf scene image water_at_the_door.py --assets city.npz --vary level=6.10,8.12,8.62,9.10 --camera all --draft

Measured: ground and roofs (IGN LiDAR HD), outlines (BD TOPO), trees (Ville de Paris), the red plate (a surveyed mark of 1910).
Assumed: the water is flat and still, it enters wherever the ground is lower and touches the river; no pumps, cellars, walls or waves. Facades are left blank.
"""

import json
import math

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from hf_scene import kit

ORIGIN = np.array([852.0, 700.0, 33.0])  # small numbers are more exact: this corner is the zero of the scene
MARK = "491892"  # rue Audubon and 227 rue de Bercy: 34.58 m, 1.39 m above the pavement
RAMP = [(0, "#D6EEF4"), (0.5, "#A5D3E4"), (1, "#5FA8CB"), (1.5, "#2F7FB0"), (2, "#155A8A"), (4, "#0D4068")]


def mesh(name, verts, faces, material, smooth=False):
    data = bpy.data.meshes.new(name)
    faces = np.asarray(faces, "i4")
    data.vertices.add(len(verts))
    data.vertices.foreach_set("co", np.asarray(verts, "f4").ravel())
    data.loops.add(faces.size)
    data.loops.foreach_set("vertex_index", faces.ravel())
    data.polygons.add(len(faces))
    data.polygons.foreach_set("loop_start", np.arange(len(faces)) * faces.shape[1])
    data.polygons.foreach_set("use_smooth", np.full(len(faces), smooth))
    data.update(calc_edges=True)
    data.materials.append(material)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def grid(z, keep, step=1.0):
    """Quads for the cells of a raster (row 0 is north) that are kept."""
    h, w = z.shape
    x, y = np.meshgrid((np.arange(w) + 0.5) * step, (h - np.arange(h) - 0.5) * step)
    v = np.stack([x, y, z], -1).reshape(-1, 3) - ORIGIN
    i = np.arange(h * w).reshape(h, w)
    cell = keep[:-1, :-1] | keep[1:, :-1] | keep[:-1, 1:] | keep[1:, 1:]
    f = np.stack([i[1:, :-1], i[1:, 1:], i[:-1, 1:], i[:-1, :-1]], -1)[cell]
    used, f = np.unique(f, return_inverse=True)
    return v[used], f.reshape(-1, 4), used


def matte(name, color, rough=0.85):
    m = bpy.data.materials.new(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*kit.rgb(color)[:3], 1)
    b.inputs["Roughness"].default_value = rough
    return m


def water_material():
    m = bpy.data.materials.new("Water")
    t = m.node_tree
    b = t.nodes["Principled BSDF"]
    a = t.nodes.new("ShaderNodeAttribute")
    a.attribute_name = "depth"
    r = t.nodes.new("ShaderNodeValToRGB")
    d = t.nodes.new("ShaderNodeMath")
    d.operation = "DIVIDE"
    d.inputs[1].default_value = 4
    e = r.color_ramp.elements
    for k, (at, c) in enumerate(RAMP):
        p = e[k] if k < 2 else e.new(1)
        p.position = at / 4
        p.color = (*kit.rgb(c)[:3], 1)
    t.links.new(a.outputs["Fac"], d.inputs[0])
    t.links.new(d.outputs[0], r.inputs[0])
    t.links.new(r.outputs[0], b.inputs["Base Color"])
    n = t.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 0.9
    n.inputs["Detail"].default_value = 3
    g = t.nodes.new("ShaderNodeNewGeometry")
    u = t.nodes.new("ShaderNodeBump")
    u.inputs["Strength"].default_value = 0.12
    u.inputs["Distance"].default_value = 0.05
    t.links.new(g.outputs["Position"], n.inputs["Vector"])
    t.links.new(n.outputs["Fac"], u.inputs["Height"])
    t.links.new(u.outputs[0], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = 0.12
    b.inputs["Alpha"].default_value = 0.86
    return m


def camera(name, at, target, lens):
    data = bpy.data.cameras.new(name)
    data.lens = lens
    data.clip_end = 6000
    data.clip_start = 0.05
    obj = bpy.data.objects.new(name, data)
    obj.location = at
    obj.rotation_euler = (Vector(target) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(obj)
    return obj


def build(ctx):
    c = np.load(ctx.root / "city.npz")
    level = f"{float(ctx.params.get('level', 8.62)):.2f}"  # --vary gives 6.10 as the number 6.1
    ground, z = c["ground"].astype("f8"), float(c["z_" + level])
    marks = json.loads(str(c["marks"]))
    v, f, _ = grid(ground, np.ones_like(ground, bool))
    land = mesh("Ground", v, f, matte("Ground", "#BDB6A8"), smooth=True)
    bv = c["bv"].astype("f8") - ORIGIN
    houses = mesh("Buildings", bv, c["bf"], matte("Wall", "#EFE9DD"))
    houses.data.materials.append(matte("Roof", "#A9B0B4"))
    houses.data.polygons.foreach_set("material_index", c["roof"].astype("i4"))
    wet = c["wet_" + level].copy()  # one metre more on each side: the ground itself cuts the edge of the water
    wide = wet.copy()
    for a, s in ((0, 1), (0, -1), (1, 1), (1, -1)):
        wide |= np.roll(wet, s, a)
    v, f, used = grid(np.full_like(ground, z), wide)
    pool = mesh("Water", v, f, water_material(), smooth=True)
    pool.data.attributes.new("depth", "FLOAT", "POINT").data.foreach_set(
        "value", np.clip(z - ground.ravel()[used], 0, 4).astype("f4")
    )

    leaf, bark = matte("Leaf", "#93A583"), matte("Bark", "#7D7468")
    crown = kit.stage.sphere((0, 0, -500), 0.5, detail=3)
    crown.data.materials.clear()
    crown.data.materials.append(leaf)
    stem = kit.stage.cylinder((0, 0, -500), 0.5, 1, bevel=0, sides=8)
    stem.data.materials.clear()
    stem.data.materials.append(bark)
    for x, y, g, h in c["trees"] - np.array([*ORIGIN, 0]):
        if math.hypot(x, y) < 9:
            continue
        for proto, size, up in (
            (crown, (h * 0.5, h * 0.5, h * 0.72), h * 0.64),
            (stem, (0.35, 0.35, h * 0.4), h * 0.2),
        ):
            o = bpy.data.objects.new("Tree", proto.data)
            o.location = (x, y, g + up)
            o.scale = size
            ctx.scene.collection.objects.link(o)

    # the corner: the mark goes to the nearest wall, a figure of 1.70 m and a staff in half metres stand by it
    m = next(k for k in marks if k["id"] == MARK)
    p = Vector((m["x"], m["y"], m["water"])) - Vector(ORIGIN)
    hit = wall = None
    for k in range(360):
        d = Vector((math.cos(math.radians(k)), math.sin(math.radians(k)), 0))
        ok, q, n, _ = houses.ray_cast(p, d, distance=25)
        if ok and (hit is None or (q - p).length < (hit - p).length):
            hit, wall = q, n
    wall = Vector((wall.x, wall.y, 0)).normalized()
    if wall.dot(p - hit) < 0:
        wall = -wall
    side = Vector((-wall.y, wall.x, 0))

    def down(q):
        return land.ray_cast(Vector((q.x, q.y, 60)), Vector((0, 0, -1)))[1].z

    red, white, dark = matte("Red", "#C8102E", 0.5), matte("White", "#F7F5F0", 0.5), matte("Figure", "#E08A1E", 0.6)
    plate = kit.stage.box(hit + wall * 0.03, (0.05, 0.9, 0.05), 0.005)
    plate.rotation_euler.z = math.atan2(wall.y, wall.x)
    plate.data.materials.clear()
    plate.data.materials.append(red)
    foot = hit + wall * 0.5 - side * 1.0
    base = down(foot)
    for k in range(6):
        s = kit.stage.cylinder((foot.x, foot.y, base + 0.25 + k * 0.5), 0.055, 0.5, bevel=0)
        s.data.materials.clear()
        s.data.materials.append((red, white)[k % 2])
    man = hit + wall * 0.9 + side * 1.0
    g = down(man)
    for o in (
        kit.stage.sphere((man.x, man.y, g + 1.59), 0.11),
        kit.stage.cylinder((man.x, man.y, g + 1.10), 0.20, 0.72, bevel=0.08, top=0.15),
        kit.stage.cylinder((man.x - side.x * 0.09, man.y - side.y * 0.09, g + 0.40), 0.075, 0.80),
        kit.stage.cylinder((man.x + side.x * 0.09, man.y + side.y * 0.09, g + 0.40), 0.075, 0.80),
    ):
        o.data.materials.clear()
        o.data.materials.append(dark)

    door = hit + wall * 0.02 + side * 2.6
    g = down(door + wall * 0.5)  # an ordinary door, 0.90 x 2.10 m: drawn for scale, it is not in the data
    o = kit.stage.box((door.x, door.y, g + 1.05), (0.05, 0.9, 2.1), 0.005)
    o.rotation_euler.z = math.atan2(wall.y, wall.x)
    o.data.materials.clear()
    o.data.materials.append(matte("Door", "#8C8478"))
    camera("Air", (560, -700, 560), (60, 10, 0), 38)
    eye = hit + wall * 6.5 - side * 6.5
    eye.z = down(eye) + 2.9  # a little above a person
    street = camera("Street", eye, hit + side * 1.6 + Vector((0, 0, 0.1)), 27)
    for o in list(ctx.scene.collection.objects):  # a real tree right before the lens is left out
        if o.name.startswith("Tree") and math.hypot(o.location.x - eye.x, o.location.y - eye.y) < 6:
            bpy.data.objects.remove(o)
    ctx.scene.camera = street
    kit.light.sun(elevation=42, rotation=40, strength=2.2, softness=3)
    kit.light.background((0.80, 0.88, 1.0), 0.85)
    ctx.scene.view_settings.view_transform = "Standard"

    # the check: heights read back from the built scene, against the survey of each mark
    rows = []
    for k in marks:
        if k["ground"] is None:
            continue
        q = Vector((k["x"], k["y"], 0)) - Vector(ORIGIN)
        ok, h, _, _ = pool.ray_cast(Vector((q.x, q.y, 60)), Vector((0, 0, -1)))
        rows.append(
            dict(
                id=k["id"][:12],
                survey_ground=k["ground"],
                scene_ground=round(down(q) + ORIGIN[2], 3),
                above=k["above"],
                scene_water=round(h.z + ORIGIN[2], 3) if ok else None,
            )
        )
    print("CHECK", json.dumps(dict(level=level, z=z, rows=rows)))
    bpy.context.view_layer.update()

    def px(q):
        return [round(a, 5) for a in world_to_camera_view(ctx.scene, street, Vector(q))[:2]]

    print(
        "STAFF",
        json.dumps(
            dict(
                level=level,
                base=round(base + ORIGIN[2], 3),
                points={f"{k / 2:.1f}": px((foot.x, foot.y, base + k / 2)) for k in range(7)},
                plate=px(plate.location),
            )
        ),
    )
