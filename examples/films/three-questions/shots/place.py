"""Place de la République, Paris, from open data, with invented plans of 24 trees. The geometry, and so the shadows, are those of examples/places/square.

MEASURED: footprints (IGN BD TOPO), roof surfaces (IGN LiDAR HD, 2023), kerbs, crossings, place and height of each tree (Ville de Paris).
COMPUTED: the sun. ASSUMED: shape of crowns, 12% of light through the leaves, windows (drawn, not measured), outline of the monument, people.
"""

import json
import math
import random

import bpy
import figure
import sun_position
from mathutils import Vector
from mathutils.geometry import tessellate_polygon

import numpy as np
from hf_scene import kit

LATITUDE, LONGITUDE, GRID = 48.8674, 2.3637, 0.4617  # true north has this bearing on the map grid (Lambert-93)
MONUMENT = Vector((10.5, 14.0))
U, V = Vector((0.729, -0.685)), Vector((0.685, 0.729))  # along and across the square
ROWS, PLACES = (-22, -13.5, 17.5, 26), (-20, -10.5, -1, 8.5, 18, 27.5)
# height and crown radius: all three sizes stand on the square today
NEW = {"planted": (5.0, 1.0, 0.45), "grown": (8.0, 3.3, 1.0), "old": (20.0, 7.0, 1.0)}


def at(u, v):
    p = MONUMENT + u * U + v * V
    return p.x, p.y


def link(name, vertices, faces, material=None, uv=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    if uv:
        mesh.uv_layers.new(name="UV").data.foreach_set("uv", np.array(uv, "f").ravel())
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if material:
        mesh.materials.append(material)
    return obj


def flat(rings, z):
    """Vertices and triangles of a polygon with holes, facing up."""
    rings = [[Vector((x, y, z)) for x, y in (r[:-1] if r[0] == r[-1] else r)] for r in rings]
    points = [p for r in rings for p in r]
    faces = []
    for a, b, c in tessellate_polygon(rings):
        normal = (points[b] - points[a]).cross(points[c] - points[a]).z
        faces.append((a, b, c) if normal > 0 else (a, c, b))
    return points, faces


def sheet(name, polygons, z, material, skirt=0.0):
    vertices, faces = [], []
    for rings in polygons:
        points, tris = flat(rings, z)
        n = len(vertices)
        vertices += points
        faces += [tuple(n + i for i in t) for t in tris]
        for ring in rings if skirt else []:
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                n = len(vertices)
                vertices += [(x1, y1, z - skirt), (x2, y2, z - skirt), (x2, y2, z), (x1, y1, z)]
                faces.append((n, n + 1, n + 2, n + 3))
    return link(name, vertices, faces, material)


def facade(name="Facade", by_normal=False):
    """Stone with a grid of windows, 2.6 m by 3.2 m: drawn, not measured. Shops at the ground, iron balconies on the second and fifth floors."""
    material = kit.material.plastic("#DACFBB", roughness=0.8, name=name)
    tree = material.node_tree
    nodes, links = tree.nodes, tree.links

    def math_(kind, a, b=None, c=None):
        node = nodes.new("ShaderNodeMath")
        node.operation = kind
        for socket, v in zip(node.inputs, (a, b, c)):
            if isinstance(v, (int, float)):
                socket.default_value = v
            elif v is not None:
                links.new(v, socket)
        return node.outputs[0]

    def between(v, low, high):
        return math_("COMPARE", v, (low + high) / 2, (high - low) / 2)

    uv, split = nodes.new("ShaderNodeUVMap"), nodes.new("ShaderNodeSeparateXYZ")
    links.new(uv.outputs[0], split.inputs[0])
    along, up = split.outputs[0], split.outputs[1]
    bay, floor = math_("FRACT", math_("DIVIDE", along, 2.6)), math_("FRACT", math_("DIVIDE", up, 3.2))
    storey = math_("FLOOR", math_("DIVIDE", up, 3.2))
    window = math_("MULTIPLY", between(bay, 0.32, 0.70), between(floor, 0.16, 0.86))
    sash = math_("MULTIPLY", window, math_("MAXIMUM", between(bay, 0.495, 0.525), between(floor, 0.60, 0.625)))
    surround = math_("MULTIPLY", between(bay, 0.275, 0.745), between(floor, 0.10, 0.92))
    cornice = between(floor, 0.965, 1.0)
    noble = math_("MAXIMUM", math_("COMPARE", storey, 2, 0.1), math_("COMPARE", storey, 5, 0.1))
    balcony = math_("MULTIPLY", noble, between(floor, 0.02, 0.30))
    rail = math_("MULTIPLY", between(bay, 0.24, 0.78), between(floor, 0.14, 0.28))
    iron = math_("MULTIPLY", math_("MAXIMUM", balcony, rail), math_("GREATER_THAN", up, 3.3))
    shop = math_("MULTIPLY", between(up, 0.35, 3.0), between(math_("FRACT", math_("DIVIDE", along, 5.2)), 0.08, 0.92))
    color = None
    for share, paint, amount in ((None, "#DACFBB", 1), (surround, "#E9E0CF", 1), (cornice, "#C4B8A3", 1), (window, "#3E4850", 1), (sash, "#E4DED2", 0.8), (iron, "#3A3D40", 0.62), (shop, "#4A4642", 0.85)):
        if color is None:
            color = kit.rgb(paint)
            continue
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        if isinstance(color, tuple):
            mix.inputs[6].default_value = (*color, 1)
        else:
            links.new(color, mix.inputs[6])
        mix.inputs[7].default_value = (*kit.rgb(paint), 1)
        links.new(math_("MULTIPLY", share, amount), mix.inputs[0])
        color = mix.outputs[2]
    shader = nodes["Principled BSDF"]
    links.new(color, shader.inputs["Base Color"])
    links.new(math_("SUBTRACT", 0.8, math_("MULTIPLY", window, 0.65)), shader.inputs["Roughness"])
    return material


def zinc_roof():
    """Zinc in strips where the laser saw a slope, stone where it saw something steep."""
    material = kit.material.plastic("#99A1A7", roughness=0.5, name="Zinc")
    tree = material.node_tree
    nodes, links = tree.nodes, tree.links
    where, split, ramp = nodes.new("ShaderNodeNewGeometry"), nodes.new("ShaderNodeSeparateXYZ"), nodes.new("ShaderNodeValToRGB")
    links.new(where.outputs["Normal"], split.inputs[0])
    links.new(split.outputs[2], ramp.inputs[0])
    for element, (at, color) in zip(ramp.color_ramp.elements, ((0.22, "#CFC5B3"), (0.42, "#99A1A7"))):
        element.position, element.color = at, (*kit.rgb(color), 1)
    links.new(ramp.outputs[0], nodes["Principled BSDF"].inputs["Base Color"])
    return material


def slabs():
    """Grey paving in rows along the square, 90 x 45 cm."""
    material = kit.material.plastic("#B5AFA5", roughness=0.85, name="Slabs")
    nodes, links = material.node_tree.nodes, material.node_tree.links
    where, turn, brick = (nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "Mapping", "TexBrick"))
    turn.inputs["Rotation"].default_value[2] = -math.atan2(U.y, U.x)
    links.new(where.outputs["Object"], turn.inputs[0])
    links.new(turn.outputs[0], brick.inputs["Vector"])
    for name, value in {"Color1": "#BDB7AC", "Color2": "#A39E95", "Mortar": "#8B867D"}.items():
        brick.inputs[name].default_value = (*kit.rgb(value), 1)
    for name, value in {"Scale": 1.0, "Mortar Size": 0.006, "Brick Width": 0.9, "Row Height": 0.45, "Bias": -0.2}.items():
        brick.inputs[name].default_value = value
    links.new(brick.outputs["Color"], nodes["Principled BSDF"].inputs["Base Color"])
    return material


def leaves(color, name):
    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    out, add = tree.nodes.new("ShaderNodeOutputMaterial"), tree.nodes.new("ShaderNodeMixShader")
    front, back = tree.nodes.new("ShaderNodeBsdfDiffuse"), tree.nodes.new("ShaderNodeBsdfTranslucent")
    front.inputs[0].default_value = (*kit.rgb(color), 1)
    back.inputs[0].default_value = (*kit.rgb(color), 1)
    add.inputs[0].default_value = 0.35
    tree.links.new(front.outputs[0], add.inputs[1])
    tree.links.new(back.outputs[0], add.inputs[2])
    tree.links.new(add.outputs[0], out.inputs[0])
    return material


def crown(name, material, seed, density):
    """A crown of radius 1: leaves in thirty lumps. density 1 lets about 12% of the light through its middle."""
    rng = np.random.default_rng(seed)
    count = int(20000 * density)
    way = rng.normal(size=(30, 3))
    centres = way / np.linalg.norm(way, axis=1)[:, None] * rng.uniform(0.05, 1, (30, 1)) ** (1 / 3) * 0.7
    way = rng.normal(size=(count, 3))
    way /= np.linalg.norm(way, axis=1)[:, None]
    middle = centres[rng.integers(0, 30, count)] + way * rng.uniform(0.1, 1, (count, 1)) ** (1 / 3) * 0.36
    a = rng.normal(size=(count, 3))
    a /= np.linalg.norm(a, axis=1)[:, None]
    b = np.cross(a, rng.normal(size=(count, 3)))
    b /= np.linalg.norm(b, axis=1)[:, None]
    size = 0.0139 * rng.uniform(0.7, 1.3, (count, 1))
    corners = np.stack([middle - a * size - b * size, middle + a * size - b * size, middle + a * size + b * size,
                        middle - a * size + b * size], 1).reshape(-1, 3)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(corners.tolist(), [], np.arange(count * 4).reshape(-1, 4).tolist())
    mesh.materials.append(material)
    return mesh


def plant(name, x, y, height, radius, mesh, trunk, rng):
    bottom = min(3.0, height * 0.42)
    obj = bpy.data.objects.new(name, mesh)
    obj.scale = (radius, radius, (height - bottom) / 2)
    obj.location, obj.rotation_euler.z = (x, y, (height + bottom) / 2), rng.uniform(0, 6.28)
    bpy.context.scene.collection.objects.link(obj)
    stem = bpy.data.objects.new(name + " trunk", trunk)
    thick = 0.018 * height
    stem.scale, stem.location = (thick, thick, (height + bottom) / 2), (x, y, 0)
    bpy.context.scene.collection.objects.link(stem)


def lathe(name, profile, x, y, material, sides=48):
    turns = [math.tau * s / sides for s in range(sides)]
    points = [(x + r * math.cos(a), y + r * math.sin(a), z) for r, z in profile for a in turns]
    faces = [(i * sides + s, i * sides + (s + 1) % sides, (i + 1) * sides + (s + 1) % sides, (i + 1) * sides + s)
             for i in range(len(profile) - 1) for s in range(sides)]
    return link(name, points, faces, material)


def make(ctx, plan="today", people=True):
    """The square, without light nor camera."""
    data, rng = json.loads(ctx.asset("data/square.json").read_text()), random.Random(7)

    # ---- buildings: walls up to the edge of the roof, then the surface that the laser measured
    zinc = zinc_roof()
    walls, quads, uv = [], [], []
    for rings, eave, base in zip(data["polys"], data["eave"], data["base"]):
        for ring in rings:
            along = 0.0
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                n, length = len(walls), math.hypot(x2 - x1, y2 - y1)
                walls += [(x1, y1, base - 3), (x2, y2, base - 3), (x2, y2, eave), (x1, y1, eave)]
                quads.append((n, n + 1, n + 2, n + 3))
                uv += [(along, -3), (along + length, -3), (along + length, eave - base), (along, eave - base)]
                along += length
    link("Walls", walls, quads, facade(), uv)
    tops, tris = [], []
    for rings, eave in zip(data["polys"], data["eave"]):
        points, faces = flat(rings, eave)
        n = len(tops)
        tops += points
        tris += [tuple(n + i for i in t) for t in faces]
    link("Eaves", tops, tris, zinc)
    grid = np.load(ctx.asset("data/roof.npz"))
    z, good = grid["z"], np.isfinite(grid["z"])
    index = np.full(z.shape, -1)
    index[good] = np.arange(good.sum())
    a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
    whole = (a >= 0) & (b >= 0) & (c >= 0) & (d >= 0)
    link("Roofs", np.stack([grid["x"][good], grid["y"][good], z[good]], 1).tolist(),
                np.stack([a[whole], b[whole], c[whole], d[whole]], 1).tolist(), zinc)

    # ---- ground
    link("Road", [(-2000, -2000, -0.12), (2000, -2000, -0.12), (2000, 2000, -0.12), (-2000, 2000, -0.12)], [(0, 1, 2, 3)], kit.material.concrete("#6F7073", name="Asphalt"))
    sheet("Pavements", data["pave"], 0.0, kit.material.concrete("#B9B2A6", name="Paving"), 0.14)
    sheet("Square", [data["esplanade"]], 0.006, slabs())
    sheet("Crossings", data["cross"], -0.112, kit.material.plastic("#A9A9A6", roughness=0.8, name="Paint"))

    # ---- the monument: outline from the LiDAR up to 14 m, top from the length of its shadow on the aerial photo
    stone, bronze = kit.material.concrete("#CFC6B4", name="Stone"), kit.material.metal("#5C6B5A", roughness=0.5)
    x, y = MONUMENT
    steps = [(10.2, 0.0), (10.2, 0.35), (6.6, 0.36), (6.6, 1.2), (5.2, 1.3), (5.0, 4.2), (3.4, 4.6), (3.2, 7.2), (2.5, 7.6),
             (2.2, 13.6), (2.6, 13.8), (2.6, 14.3), (0.01, 14.3)]
    lathe("Pedestal", steps, x, y, stone)
    body = [(1.35, 14.3), (1.15, 16), (0.75, 18), (0.95, 19.6), (0.55, 20.6), (0.28, 20.8), (0.42, 21.4), (0.3, 22), (0.01, 22.2)]
    lathe("Statue", body, x, y, bronze, 24)
    arm = kit.stage.cylinder((x + 0.75, y + 0.3, 21.3), 0.17, 3.0, bevel=0, sides=16, name="Arm")
    arm.rotation_euler.y = 0.35
    kit.material.assign(arm, bronze)

    # ---- trees
    green = [leaves("#5E7F35", "Plane"), leaves("#6F8A3C", "Locust"), leaves("#557536", "Other")]
    fresh = leaves("#8DA644", "New")
    kinds = [[crown(f"Crown {k} {s}", m, 10 * k + s, 1.0) for s in range(3)] for k, m in enumerate(green)]
    bark = kit.material.plastic("#6E6353", roughness=0.9, name="Bark")
    trunk = bpy.data.meshes.new("Trunk")
    ring = [(math.cos(math.tau * i / 10), math.sin(math.tau * i / 10)) for i in range(10)]
    trunk.from_pydata([(p, q, 0) for p, q in ring] + [(0.5 * p, 0.5 * q, 1) for p, q in ring], [],
                      [(i, (i + 1) % 10, 10 + (i + 1) % 10, 10 + i) for i in range(10)])
    trunk.materials.append(bark)
    trunk.shade_smooth()
    for x, y, height, kind in data["trees"] if plan != "bare" else []:
        plant("Tree", x, y, height, max(1.0, min(0.42 * height, 7.0)), rng.choice(kinds[kind]), trunk, rng)
    spots = [at(u, v) for u in ROWS for v in PLACES]
    if plan in NEW:
        height, radius, density = NEW[plan]
        young = [crown(f"New {s}", fresh, 50 + s, density) for s in range(3)]
        for x, y in spots:
            plant("New tree", x, y, height * rng.uniform(0.94, 1.06), radius, rng.choice(young), trunk, rng)
    if plan == "sails":
        cloth = kit.material.plastic("#F2EBDD", roughness=0.9, name="Cloth")
        steel = kit.material.metal("steel", roughness=0.4, name="Steel")
        for u in (-18, 21.5):
            for v in (-15.5, -4, 7.5, 19):
                n, points = 12, []
                for i in range(n + 1):
                    for j in range(n + 1):
                        s, t = 2 * i / n - 1, 2 * j / n - 1
                        pull = 1 - 0.09 * (1 - t * t), 1 - 0.09 * (1 - s * s)
                        px, py = at(u + 5 * s * pull[0], v + 5 * t * pull[1])
                        points.append((px, py, 4.2 + 0.7 * s * t))
                faces = [(i * (n + 1) + j, i * (n + 1) + j + 1, (i + 1) * (n + 1) + j + 1, (i + 1) * (n + 1) + j)
                         for i in range(n) for j in range(n)]
                sail = link("Sail", points, faces, cloth)
                sail.data.shade_smooth()
                for s, t in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
                    px, py = at(u + 5.1 * s, v + 5.1 * t)
                    kit.material.assign(kit.stage.cylinder((px, py, 2.5), 0.07, 5.0, bevel=0, sides=16, name="Mast"), steel)

    if not people:
        return
    # ---- people, at the same places in every plan
    crowd, looks = random.Random(21), []
    count, where, trees = 0, random.Random(8), [at(u, v) for u in ROWS for v in PLACES]
    for _ in range(24):
        looks.append(figure.passer_by(crowd))
    eyes = [at(29, 33), at(-8, -24), at(31, 1)]
    for _ in range(70):
        u, v = where.uniform(-27, 32), where.uniform(-25, 40)
        if math.hypot(u, v) < 11.5:
            continue
        x, y = at(u, v)
        if min(math.hypot(x - q, y - r) for q, r in eyes) < 7 or min(math.hypot(x - q, y - r) for q, r in trees) < 1.2:
            continue
        meshes, tall = looks[count % len(looks)]
        count += 1
        figure.stand(meshes, tall, x, y, crowd.uniform(0, math.tau))
    # five more in front of the camera of the eye level view, always there: only the trees change
    eye, aim = Vector(at(29, 33)), Vector(at(-14, -8))
    ahead = (aim - eye).normalized()
    aside = Vector((ahead.y, -ahead.x))
    towards = math.atan2(aside.y, aside.x)  # the first two talk to each other
    for k, (far, right, turn) in enumerate(((9.5, 1.2, towards + 0.5), (9.9, 2.1, towards + math.pi + 0.3), (12.5, -1.0, 0.7), (13.5, 5.2, 3.6), (16.0, -4.6, 1.5))):
        x, y = eye + far * ahead + right * aside
        clear = min(math.hypot(x - q, y - r) for q, r in trees)
        if clear < 0.8:
            raise ValueError(f"person {k} stands {clear:.1f} m from a trunk")
        meshes, tall = looks[(5 * k + 2) % len(looks)]
        figure.stand(meshes, tall, x, y, turn)


def sunlight(scene, day, hour_of, frames, energy=4.6):
    """The lamp, on every frame: hour_of(frame) is the time on the clocks of Paris in summer."""
    lamp = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    scene.collection.objects.link(lamp)
    lamp.data.angle, lamp.data.color, lamp.data.energy = math.radians(0.53), (1, 0.93, 0.82), energy
    lamp.rotation_mode = "QUATERNION"
    before = None
    for frame in frames:
        azimuth, height = sun_position.position(LATITUDE, LONGITUDE, *day, hour_of(frame) - 2)
        turn, up = math.radians(azimuth + GRID), math.radians(height)
        turned = Vector((math.sin(turn) * math.cos(up), math.cos(turn) * math.cos(up), math.sin(up))).to_track_quat("Z", "Y")
        if before:
            turned.make_compatible(before)
        lamp.rotation_quaternion = before = turned
        lamp.keyframe_insert("rotation_quaternion", frame=frame)
    print(f"{day}: {hour_of(frames[-1]):.2f} h, the sun is at azimuth {azimuth:.2f}, {height:.2f} high")
    return lamp


def camera(scene, name, place, target, lens):
    obj = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    obj.location, obj.data.lens, obj.data.clip_end = place, lens, 3000
    obj.rotation_euler = (Vector(target) - Vector(place)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(obj)
    scene.camera = obj
    return obj
