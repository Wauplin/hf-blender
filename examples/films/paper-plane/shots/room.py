"""The desk where it starts and ends: an atelier at dawn. What lies on the desk is what the plane is about to dream."""

import math

import bpy
import craft
import numpy as np
from craft import Heap, Nodes, fbm, place
from plane import Hero

from hf_blender.kit import material as looks
from hf_blender.kit import stage

UP = np.array([0, 0, 1.0])
WALL_Y, LEFT_X = 15.5, -13.0


def build(ctx):
    scene = ctx.scene
    hero = Hero(ctx, fstop=4.0, blades=0)
    desk()
    window(ctx)
    bookcase()
    prints()
    things(ctx)
    outside()
    sun = np.array([-0.62, 0.78, 0.40])
    sun /= np.linalg.norm(sun)
    craft.sky(lambda n, d: _dawn(n, d, sun))
    craft.light("SUN", "Sun", tuple(sun), 11.0, "#FFB27C", target=(0, 0, 0), angle=0.9)
    sky = craft.light("AREA", "Sky", (-1, WALL_Y - 0.5, 6), 2300, "#AFC6FF", (-1, 0, 1), size=19, size_y=12)
    sky.visible_camera = sky.visible_glossy = False
    fill = craft.light("AREA", "Fill", (7, -9, 9), 380, "#FFD8BC", (0, 3, 0), size=9)
    fill.visible_camera = fill.visible_glossy = False
    air()
    craft.haze("#B58CA0", 0.0048, start=26, most=0.9, sun=tuple(sun), sun_color="#FFD9A8", skip=("Paper", "Air"))
    hero.light("Key", (-1.2, 2.4, 1.6), 15, "#FFEBD6", 2.0)
    scene.view_settings.exposure = 0.0
    cycles = scene.cycles
    cycles.max_bounces, cycles.diffuse_bounces, cycles.volume_bounces = 7, 4, 0


def _dawn(n, d, sun):
    z = n.split(d)[2]
    base = n.ramp(n.math("ADD", z, 0.04), [(0.0, "#FFC49A"), (0.14, "#F7B49B"), (0.4, "#A9AED6"), (0.95, "#5E7CB8")], True)
    toward = n.math("MAXIMUM", n.vector("DOT_PRODUCT", d, tuple(sun)), 0.0)
    return n.mix(n.math("POWER", toward, 12.0), base, "#FFE0B0"), n.math("ADD", 0.8, n.math("MULTIPLY", n.math("POWER", toward, 60.0), 5.0))


def air():
    """Dust in the light: this is the only true volume of the room, thin and even, so it stays free of noise."""
    box = stage.box((-1.5, 3.5, 4.5), (22.8, 23.8, 18), 0, "Air")
    material = bpy.data.materials.new("Air")
    if material.node_tree is None:
        material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    scatter, output = tree.nodes.new("ShaderNodeVolumeScatter"), tree.nodes.new("ShaderNodeOutputMaterial")
    scatter.inputs["Density"].default_value, scatter.inputs["Anisotropy"].default_value = 0.0085, 0.55
    scatter.inputs["Color"].default_value = (1, 0.95, 0.9, 1)
    tree.links.new(scatter.outputs[0], output.inputs["Volume"])
    box.data.materials.append(material)


def desk():
    oak = looks.wood("#8A5A36", scale=0.55, roughness=0.42, axis="Y", name="Oak")
    for k in range(6):  # boards
        board = stage.box((-6.2 + k * 2.6, 2.2, -0.154), (2.585, 14.4, 0.3), 0.012, "Board")
        board.data.materials.append(oak)
        board.data.transform(craft.Matrix.Translation((k * 3.7, k * 5.3, k * 0.9)))  # each from another place of the tree
        board.location -= craft.Vector((k * 3.7, k * 5.3, k * 0.9))
    dark = looks.wood("#4A2F1E", scale=0.6, axis="X", name="Walnut")
    apron = stage.box((0.3, 2.2, -0.75), (14.6, 13.6, 0.9), 0.02, "Apron")
    apron.data.materials.append(dark)
    floor = stage.box((-1.2, -1, -5.1), (24.4, 33.4, 0.2), 0, "Floor")
    floor.data.materials.append(looks.wood("#6B4A33", scale=0.35, axis="Y", name="Floor"))


def window(ctx):
    """A wall of small panes; the middle casement stands open, right where the flight leaves."""
    frames, glass = Heap(), Heap()
    white = craft.principled("Frame", "#D9D2C6", roughness=0.45)[0]
    x0, x1, z0, z1 = LEFT_X, 10.6, -0.6, 13.4
    gap = (2.2, 7.4, 0.35, 7.4)  # the open part: x, x, z, z
    xs, zs = np.linspace(x0, x1, 10), np.linspace(z0, z1, 6)
    xs[np.argmin(abs(xs - gap[0]))], xs[np.argmin(abs(xs - gap[1]))] = gap[0], gap[1]
    zs[np.argmin(abs(zs - gap[3]))] = gap[3]

    def bar(a, b, wide, deep=0.32):
        a, b = np.array(a, float), np.array(b, float)
        way = (b - a) / np.linalg.norm(b - a)
        frames.box(place((a + b) / 2, way, np.array([0, 1.0, 0])), (np.linalg.norm(b - a) + 0.02, deep, wide))

    for x in xs:
        inside = gap[0] + 0.1 < x < gap[1] - 0.1
        thick = 0.34 if x in (gap[0], gap[1], xs[0], xs[-1]) else 0.14
        if inside:
            bar((x, WALL_Y, gap[3]), (x, WALL_Y, z1), thick)
        else:
            bar((x, WALL_Y, z0), (x, WALL_Y, z1), thick)
    for z in zs:
        thick = 0.34 if z in (gap[3], zs[0], zs[-1]) else 0.12
        if gap[2] - 0.5 < z < gap[3] - 0.1 and z != zs[0]:
            bar((x0, WALL_Y, z), (gap[0], WALL_Y, z), thick)
            bar((gap[1], WALL_Y, z), (x1, WALL_Y, z), thick)
        else:
            bar((x0, WALL_Y, z), (x1, WALL_Y, z), thick)
    for hinge, sign, swing in ((gap[0], 1, 1.95), (gap[1], -1, 1.75)):  # the two leaves, open to the outside
        way = np.array([sign * math.cos(swing), math.sin(swing), 0])
        wide, foot = (gap[1] - gap[0]) / 2, np.array([hinge, WALL_Y + 0.1, 0])
        for t, thick in ((0.03, 0.24), (0.5, 0.1), (0.97, 0.24)):
            bar(foot + way * wide * t + UP * 0.0, foot + way * wide * t + UP * gap[3], thick, 0.16)
        for z in np.linspace(0.1, gap[3] - 0.1, 4):
            bar(foot + UP * z, foot + way * wide + UP * z, 0.16, 0.16)
        a, b = foot, foot + way * wide
        glass.add([a, b, b + UP * gap[3], a + UP * gap[3]], [(0, 1, 2, 3)])
    frames.box(place((-1.2, WALL_Y - 0.35, z0 - 0.1), (1, 0, 0), (0, 1, 0)), (24, 1.3, 0.2))  # sill
    frames.box(place((-1.2, WALL_Y, -3.2), (1, 0, 0), (0, 1, 0)), (24, 0.5, 5.2))
    frames.box(place((-1.2, WALL_Y, z1 + 3), (1, 0, 0), (0, 1, 0)), (24, 0.5, 6))
    frames.box(place((x1 + 0.2, 2, 5), (1, 0, 0), (0, 1, 0)), (0.4, 30, 24))  # right wall
    frames.box(place((-1.2, -17.6, 5), (1, 0, 0), (0, 1, 0)), (24.4, 0.4, 24))  # behind
    frames.box(place((-1.2, 2, 16), (1, 0, 0), (0, 1, 0)), (26, 30, 0.4))  # ceiling
    obj = frames.build("Window", white)
    bevel = obj.modifiers.new("Bevel", "BEVEL")
    bevel.width, bevel.segments = 0.02, 2
    del glass  # clean panes: nothing to see, and the light comes through without noise
    curtain(ctx, -0.6, 1.5)
    curtain(ctx, 7.7, 10.0)


def curtain(ctx, a, b):
    """Sheer cloth that breathes with the draught, more when the plane comes by."""
    linen, tree, shader = craft.principled("Linen", "#F4EBDD", roughness=0.9)
    n = Nodes(tree)
    weave = n.noise(n.vector("MULTIPLY", n.coordinates(), (60, 60, 60)), 1.0, 2)
    through = n.new("ShaderNodeBsdfTranslucent")
    n.put(through.inputs[0], "#FFEFDC")
    clear = n.new("ShaderNodeBsdfTransparent").outputs[0]
    output = next(q for q in tree.nodes if q.type == "OUTPUT_MATERIAL")
    cloth = n.mix_shader(0.55, shader.outputs[0], through.outputs[0])
    tree.links.new(n.mix_shader(n.range(weave, 0.3, 0.7, 0.12, 0.34), cloth, clear), output.inputs["Surface"])
    u, v = np.meshgrid(np.linspace(0, 1, 150), np.linspace(0, 1, 60), indexing="ij")

    def shape(t, blow):
        depth = 0.22 * np.sin(u * 44 + 2 * np.sin(u * 9)) * (0.6 + 0.4 * v)
        wave = blow * (1 - v) ** 1.5 * (0.9 + 0.35 * np.sin(u * 5 - t * 2.4) + 0.25 * np.sin(v * 6 + t * 3.1))
        x = a + (b - a) * (u + 0.05 * np.sin(v * 3 + u * 5) * (1 - v)) + wave * 0.25
        return np.stack([x, WALL_Y - 0.9 - depth - wave, -4.6 + v * 18.0], -1).reshape(-1, 3)

    obj = craft.mesh("Curtain", shape(0, 0.5), craft.grid_faces(150, 60), linen)
    from flight import Flight

    flight = Flight(ctx.params["world"], ctx.fps, ctx.start)
    obj.shape_key_add(name="Basis")
    keys, frames = obj.data.shape_keys, list(range(ctx.start - 30, ctx.end + 31, 6))
    keys.animation_data_create().action = bpy.data.actions.new("Draught")
    for f in frames:
        beat = flight.beat(f)
        blow = 0.55 + 1.5 * math.exp(-(((beat - 11.3) / 1.4) ** 2)) + 1.2 * math.exp(-(((beat - 52.2) / 1.5) ** 2))
        key = obj.shape_key_add(name=f"k{f}")
        key.data.foreach_set("co", shape(beat * 0.667, blow).astype(np.float32).ravel())
        curve = keys.animation_data.action.fcurve_ensure_for_datablock(keys, f'key_blocks["k{f}"].value')
        curve.keyframe_points.add(3)
        curve.keyframe_points.foreach_set("co", [f - 6, 0, f, 1, f + 6, 0])
        curve.keyframe_points.foreach_set("interpolation", [1, 1, 1])
        curve.update()


BOOKS = ["#7A2E22", "#C9B48A", "#24476B", "#D8CDB6", "#3E5B4A", "#A65A2E", "#2B2A33", "#8C6A9E", "#B8432E", "#E3D9C3", "#56707A", "#6B3B4A"]


def _book(heap_cover, heap_pages, matrix, wide, deep, thick, color):
    """Lying on its side: covers, spine and the paper between them. `matrix`: middle of the book, z = thickness."""
    c = craft.rgb(color)
    for z in (-1, 1):
        heap_cover.box(matrix @ _shift(0, 0, z * (thick / 2 - 0.018)), (wide, deep, 0.036), c)
    heap_cover.box(matrix @ _shift(-wide / 2 + 0.018, 0, 0), (0.036, deep, thick), c)
    for y in (-0.36, -0.3, 0.34):
        heap_cover.box(matrix @ _shift(-wide / 2 - 0.002, y * deep, 0), (0.012, 0.02 * deep, thick * 0.96), craft.rgb("#D9B25E"))
    heap_pages.box(matrix @ _shift(0.01, 0, 0), (wide - 0.09, deep - 0.09, thick - 0.07), 0.0)


def _shift(x, y, z):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def _cover():
    material, tree, shader = craft.principled("Cover", "#888888", roughness=0.62)
    n = Nodes(tree)
    n.put(shader.inputs["Base Color"], n.mix(n.math("MULTIPLY", n.noise(n.coordinates(), 9, 5), 0.5), n.attribute("tint")[0], "#1A1410"))
    n.put(shader.inputs["Normal"], n.bump(n.noise(n.coordinates(), 70, 2), 0.12, 0.01))
    return material


def _pages():
    material, tree, shader = craft.principled("Pages", "#E6D9BD", roughness=0.9)
    n = Nodes(tree)
    lines = n.noise(n.vector("MULTIPLY", n.coordinates(), (0.4, 0.4, 90)), 1.0, 1)
    n.put(shader.inputs["Base Color"], n.ramp(lines, [(0.35, "#BFAE8C"), (0.6, "#EFE4CC")]))
    return material


def bookcase():
    """The left wall, seen when the plane comes home."""
    rng = np.random.default_rng(21)
    covers, pages, wood = Heap(), Heap(), Heap()
    walnut = looks.wood("#5B3A25", scale=0.5, axis="Y", name="Shelf")
    y0, y1 = -14.0, 13.0
    for z in np.arange(-4.6, 14, 2.45):
        wood.box(place((LEFT_X + 0.9, (y0 + y1) / 2, z), (1, 0, 0), (0, 1, 0)), (1.8, y1 - y0, 0.14))
        for y in np.arange(y0, y1 + 0.1, 4.5):
            wood.box(place((LEFT_X + 0.9, y, z + 1.2), (1, 0, 0), (0, 1, 0)), (1.8, 0.14, 2.45))
            at = y + 0.12
            while at < min(y + 4.3, y1):
                if rng.random() < 0.07:
                    at += rng.uniform(0.5, 1.4)
                    continue
                thick, tall, deep = rng.uniform(0.13, 0.42), rng.uniform(1.15, 1.95), rng.uniform(0.95, 1.35)
                lean = rng.uniform(-0.05, 0.05)
                axis = np.array([0, math.cos(lean), math.sin(lean)])
                m = place((LEFT_X + 0.35 + deep / 2 + 0.2, at + thick / 2, z + 0.07 + tall / 2), None, np.cross(axis, (-1.0, 0, 0)) * 1.0, axis)
                _book(covers, pages, m, deep, tall, thick, rng.choice(BOOKS))
                at += thick + 0.015
    covers.build("Shelf books", _cover(), tag="tint")
    pages.build("Shelf pages", _pages())
    wood.build("Shelves", walnut)
    back = Heap()
    back.box(place((LEFT_X - 0.1, 0, 5), (1, 0, 0), (0, 1, 0)), (0.2, 34, 24))
    back.build("Left wall", craft.principled("Plaster", "#B9AE9D", roughness=0.9)[0])


def prints():
    """The wall behind the desk: seven small prints, one for each world."""
    frames, mats, art = Heap(), Heap(), Heap()
    pairs = (("#D88A5A", "#F7D9B0"), ("#2A1F55", "#FF5FA8"), ("#B8472A", "#FFC27A"), ("#4A3118", "#D9A441"), ("#0E4A6E", "#5FE0D0"), ("#17305C", "#59E6A0"), ("#7A4A38", "#F0EADC"))
    for k, (ground, mark) in enumerate(pairs * 3):
        x, z = LEFT_X + 2.6 + (k % 7) * 3.1, -2.6 + (k // 7) * 3.7
        at = np.array([x, -17.36, z])
        side, up = np.array([-1.0, 0, 0]), UP
        frames.box(place(at, side, up), (2.3, 3.0, 0.10))
        mats.box(place(at + (0, 0.05, 0), side, up), (2.12, 2.82, 0.03))
        art.box(place(at + (0, 0.07, 0), side, up), (1.5, 2.1, 0.02), craft.rgb(ground))
        t = np.arange(40) * 2 * math.pi / 40
        high = 0.45 - 0.25 * (k % 3)
        disc = at + (0, 0.085, 0) + np.outer(np.cos(t), side) * 0.42 + np.outer(np.sin(t), up) * 0.42 + UP * high
        art.add(np.vstack([disc, at + (0, 0.085, 0) + UP * high]), [(40, i, i + 1, (i + 2) % 40) for i in range(0, 40, 2)], None, craft.rgb(mark))
        tri = at + (0, 0.09, 0) + np.array([(-0.6, 0, -0.85), (0.62, 0, -0.1), (0.05, 0, -0.75)])  # the plane, small
        art.add(tri, [(0, 1, 2, 2)], None, craft.rgb("#F6F1E4"))
    frames.build("Print frames", looks.wood("#3B2618", scale=0.5, name="Frame wood"))
    mats.build("Print mats", craft.principled("Mat", "#E9E1D0", roughness=0.9)[0])
    paint, tree, shader = craft.principled("Print", "#888888", roughness=0.7)
    n = Nodes(tree)
    n.put(shader.inputs["Base Color"], n.attribute("tint")[0])
    art.build("Print art", paint, tag="tint")
    lamp = craft.light("AREA", "Bookcase lamp", (LEFT_X + 7, -11, 10), 420, "#FFD6AC", (LEFT_X + 1, -10, 1), size=3)
    lamp.visible_camera = lamp.visible_glossy = False


def _lathe(profile, sides=72):
    """(radius, height) points turned around Z."""
    p, a = np.asarray(profile, float), np.arange(sides) * 2 * math.pi / sides
    v = np.stack([np.outer(p[:, 0], np.cos(a)), np.outer(p[:, 0], np.sin(a)), np.repeat(p[:, 1:2], sides, 1)], -1)
    return v.reshape(-1, 3), craft.grid_faces(len(p), sides, True)


def things(ctx):
    rng = np.random.default_rng(4)
    covers, pages = Heap(), Heap()
    # books: a low pile near, a tall one behind, one open valley to fly through
    for x, y, count, turn in ((-3.6, 3.1, 5, 0.25), (-5.4, 6.4, 8, -0.15), (4.6, 5.0, 4, 0.35), (5.9, 1.2, 2, -0.3)):
        z = 0.0
        for _ in range(count):
            wide, deep, thick = rng.uniform(1.15, 1.5), rng.uniform(1.6, 2.1), rng.uniform(0.2, 0.42)
            a = turn + rng.normal(0, 0.13)
            m = place((x + rng.normal(0, 0.05), y + rng.normal(0, 0.05), z + thick / 2), (math.cos(a), math.sin(a), 0), (-math.sin(a), math.cos(a), 0))
            _book(covers, pages, m, wide, deep, thick, rng.choice(BOOKS))
            z += thick + 0.004
    covers.build("Books", _cover(), tag="tint")
    pages.build("Book pages", _pages())
    ceramic = looks.ceramic("#2F5D73", 0.2)
    mug = [(0.0, 0.02), (0.30, 0.0), (0.36, 0.05), (0.38, 0.4), (0.39, 0.9), (0.375, 0.93), (0.35, 0.9), (0.34, 0.4), (0.32, 0.1), (0.0, 0.08)]
    cup = craft.mesh("Mug", *_lathe(mug), ceramic)
    cup.location = (-1.75, 4.3, 0)
    ear = Heap()
    t = np.linspace(-0.2, math.pi + 0.2, 30)
    ear.tube(np.stack([0.38 + 0.22 * np.sin(t), t * 0, 0.48 + 0.27 * np.cos(t)], 1), 0.045, 12)
    handle = ear.build("Handle", ceramic, True)
    handle.location, handle.rotation_euler = cup.location, (0, 0, 2.6)
    for k, color in enumerate(("#E0A526", "#C7402D", "#2E5E8C", "#E0A526", "#33363D", "#4C7A56")):
        a = k * 1.05
        pencil(np.array([-1.75 + 0.2 * math.cos(a), 4.3 + 0.2 * math.sin(a), 0.1]), np.array([0.28 * math.cos(a), 0.28 * math.sin(a), 1.0]), 1.35 + 0.12 * (k % 3), color)
    pencil(np.array([0.92, -0.62, 0.035]), np.array([-0.22, 1.0, 0.0]), 1.25, "#C7402D")
    ink()
    watch()
    lamp()
    # the worlds, asleep
    import canyon_stone
    import glass_coral

    glass_coral.sample((-2.35, 1.75, 0.0), 0.85)
    canyon_stone.sample((2.9, 2.9, 0.0), 0.62)
    houses(rng)
    balloon()
    for x, y, r in ((2.4, 0.7, 0.21), (-4.6, 0.9, 0.24), (3.5, 6.6, 0.22)):
        crumpled((x, y, r * 0.8), r, rng)


def pencil(foot, way, length, color):
    way = way / np.linalg.norm(way)
    body, wood, lead = Heap(), Heap(), Heap()
    body.tube([foot, foot + way * length * 0.86], 0.036, 6)
    wood.tube([foot + way * length * 0.86, foot + way * length * 0.965], [0.036, 0.012], 12)
    lead.tube([foot + way * length * 0.965, foot + way * length], [0.012, 0.002], 8)
    body.build("Pencil", craft.principled("Lacquer", color, roughness=0.25, coat_weight=0.5)[0])
    wood.build("Pencil wood", craft.principled("Cedar", "#D8B080", roughness=0.8)[0], True)
    lead.build("Lead", craft.principled("Graphite", "#26262A", roughness=0.4)[0], True)


def ink():
    glass = craft.principled("Bottle", "#DDEBF5", roughness=0.02, transmission_weight=1.0, ior=1.45)[0]
    bottle = [(0.0, 0.0), (0.27, 0.0), (0.31, 0.04), (0.31, 0.34), (0.27, 0.42), (0.13, 0.46), (0.13, 0.56), (0.0, 0.56)]
    craft.mesh("Ink bottle", *_lathe(bottle), glass).location = (1.95, 1.75, 0.004)
    craft.mesh("Ink", *_lathe([(0, 0.05), (0.26, 0.05), (0.27, 0.3), (0, 0.3)]), craft.principled("Ink", "#16235E", roughness=0.1)[0]).location = (1.95, 1.75, 0.004)
    craft.mesh("Cap", *_lathe([(0, 0.55), (0.16, 0.55), (0.16, 0.74), (0.14, 0.76), (0, 0.76)]), craft.principled("Cap", "#15151A", roughness=0.3)[0]).location = (1.95, 1.75, 0.004)


def watch():
    """A pocket watch, open beside the sheet."""
    gold = looks.metal("gold", 0.2)
    at = craft.Vector((-1.12, 0.55, 0.0))
    craft.mesh("Watch", *_lathe([(0.01, 0.0), (0.3, 0.0), (0.4, 0.05), (0.42, 0.10), (0.4, 0.15), (0.36, 0.165), (0.345, 0.13), (0.01, 0.13)], 96), gold).location = at
    face = craft.mesh("Face", *_lathe([(0.35, 0.146), (0.002, 0.146)], 96), craft.principled("Enamel", "#F6F1E4", roughness=0.25, coat_weight=1.0)[0])
    face.location = at
    marks = Heap()
    for h in range(60):
        w, big = h * math.pi / 30, h % 5 == 0
        way = np.array([math.sin(w), math.cos(w), 0])
        marks.box(place(way * (0.27 if big else 0.31) + UP * 0.15, np.cross(way, UP), way), (0.018 if big else 0.005, 0.075 if big else 0.02, 0.003))
    for w, r, wide in ((-0.95, 0.17, 0.02), (0.75, 0.27, 0.013)):
        way = np.array([math.sin(w), math.cos(w), 0])
        marks.box(place(way * r * 0.42 + UP * 0.155, np.cross(way, UP), way), (wide, r * 1.15, 0.004))
    marks.build("Watch marks", craft.principled("Black", "#17171C", roughness=0.4)[0]).location = at
    chain = Heap()
    t = np.linspace(0, 1, 46)
    line = np.stack([-0.1 - 1.5 * t, 0.46 + 0.35 * np.sin(t * 5.2) + 0.5 * t, 0 * t + 0.03], 1)
    for i in range(1, 45):
        a = np.arange(14) * 2 * math.pi / 14
        way = line[i + 1] - line[i - 1]
        way /= np.linalg.norm(way)
        side = np.cross(UP, way) if i % 2 else UP
        chain.tube(line[i] + np.outer(np.cos(a), way) * 0.03 + np.outer(np.sin(a), side) * 0.02, 0.007, 6, closed=True)
    chain.build("Chain", gold, True).location = at


def lamp():
    brass, green = looks.metal("brass", 0.25), craft.principled("Shade", "#1F4A3C", roughness=0.25, coat_weight=0.8)[0]
    base = np.array([-6.3, 3.6, 0.0])
    craft.mesh("Lamp foot", *_lathe([(0, 0), (0.75, 0), (0.75, 0.08), (0.6, 0.14), (0.1, 0.2), (0.07, 0.3), (0, 0.3)]), brass).location = base
    arm = Heap()
    arm.tube([base + UP * 0.2, base + (0.3, -0.3, 2.9)], 0.055, 14)
    arm.tube([base + (0.3, -0.3, 2.9), base + (2.0, 0.5, 4.3)], 0.05, 14)
    arm.build("Lamp arm", brass, True)
    for p in ((0.3, -0.3, 2.9), (2.0, 0.5, 4.3)):
        stage.sphere(tuple(base + p), 0.12, 3, "Joint").data.materials.append(brass)
    shade = craft.mesh("Lamp shade", *_lathe([(0.16, 0.5), (0.3, 0.45), (0.62, -0.25), (0.6, -0.25), (0.28, 0.41), (0.14, 0.45)]), green)
    shade.location, shade.rotation_euler = base + (2.25, 0.5, 4.05), (0.1, -0.35, 0)


def houses(rng):
    """The city, as long as nobody dreams it: painted blocks with paper windows."""
    walls, lit = Heap(), Heap()
    for x, y, w, h in ((5.0, 7.7, 0.8, 2.3), (5.9, 8.2, 0.7, 1.5), (4.15, 8.3, 0.65, 1.8), (6.5, 7.4, 0.6, 1.1), (3.6, 7.6, 0.5, 1.0)):
        walls.box(place((x, y, h / 2), (1, 0, 0), (0, 1, 0)), (w, w, h))
        for side in ((0, -1), (-1, 0), (1, 0), (0, 1)):
            out = np.array([*side, 0.0])
            along = np.cross(UP, out)
            for z in np.arange(0.2, h - 0.12, 0.2):
                for u in np.arange(-w / 2 + 0.12, w / 2 - 0.05, 0.16):
                    if rng.random() < 0.7:
                        lit.box(place(np.array([x, y, z]) + out * w / 2 + along * u, along, UP), (0.075, 0.1, 0.012))
    walls.build("Houses", craft.principled("Slate paint", "#23263F", roughness=0.5)[0])
    lit.build("House windows", craft.glow("Window glow", "#FF8FB4", 0.9))


def balloon():
    """The balloon, hanging from the ceiling on a thread."""
    rows, columns = 40, 72
    a, b = np.meshgrid(np.linspace(0.02, 1, rows), np.arange(columns) * 2 * math.pi / columns, indexing="ij")
    ribs = 1 + 0.045 * np.abs(np.sin(b * 9))
    r = np.where(a < 0.55, np.sin(a / 0.55 * math.pi / 2), np.cos((a - 0.55) / 0.45 * 1.33)) * ribs
    z = np.where(a < 0.55, np.cos(a / 0.55 * math.pi / 2), -1.35 * np.sin((a - 0.55) / 0.45 * 1.33) / 0.971)
    v = np.stack([r * np.cos(b), r * np.sin(b), z], -1).reshape(-1, 3) * 0.85
    silk, tree, shader = craft.principled("Silk", "#E0672E", roughness=0.55)
    n = Nodes(tree)
    x, y, _ = n.split(n.coordinates())
    stripe = n.math("GREATER_THAN", n.math("SINE", n.math("MULTIPLY", n.math("ARCTAN2", y, x), 9.0)), 0.0)
    n.put(shader.inputs["Base Color"], n.mix(stripe, "#D9582A", "#F6E3C4"))
    through = n.new("ShaderNodeBsdfTranslucent")
    n.put(through.inputs[0], n.mix(stripe, "#D9582A", "#F6E3C4"))
    output = next(q for q in tree.nodes if q.type == "OUTPUT_MATERIAL")
    tree.links.new(n.mix_shader(0.45, shader.outputs[0], through.outputs[0]), output.inputs["Surface"])
    at = np.array([-3.4, 10.2, 5.6])
    craft.mesh("Toy balloon", v, craft.grid_faces(rows, columns, True), silk).location = at
    rest = Heap()
    rest.box(place(at - UP * 1.7, (1, 0, 0), (0, 1, 0)), (0.3, 0.3, 0.22))
    for sx in (-1, 1):
        for sy in (-1, 1):
            rest.tube([at + (sx * 0.14, sy * 0.14, -1.62), at + (sx * 0.17, sy * 0.17, -1.12)], 0.008, 4)
    rest.tube([at + UP * 0.8, at + UP * 11], 0.008, 4)
    rest.build("Toy basket", craft.principled("Wicker", "#7A5230", roughness=0.8)[0])


def crumpled(at, radius, rng):
    seed = int(rng.integers(100))
    a, b = np.meshgrid(np.linspace(0.02, math.pi - 0.02, 60), np.arange(90) * 2 * math.pi / 90, indexing="ij")
    p = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], -1)
    r = radius * (0.72 + 0.55 * fbm(*(p[..., i] * 2.4 + 9 for i in range(3)), octaves=4, seed=seed, ridged=True))
    craft.mesh("Crumpled", (p * r[..., None]).reshape(-1, 3), craft.grid_faces(60, 90, True), looks.paper("#EFE8DA"), smooth=False).location = at


def outside():
    """Old roofs in the morning mist, chimneys smoking light."""
    rng = np.random.default_rng(8)
    walls, tiles, lit = Heap(), Heap(), Heap()
    for _ in range(420):
        x, y = rng.uniform(-150, 140), rng.uniform(48, 330)
        w, d, h = rng.uniform(8, 17), rng.uniform(8, 13), rng.uniform(8, 17) + 0.035 * y
        a = rng.choice([0.2, 0.2 + math.pi / 2]) + rng.normal(0, 0.08)
        m = place((x, y, -36 + h / 2), (math.cos(a), math.sin(a), 0), (-math.sin(a), math.cos(a), 0))
        walls.box(m, (w, d, h))
        rise = d * rng.uniform(0.38, 0.6)
        v = np.array([(-w / 2 - 0.4, -d / 2 - 0.4, h / 2), (w / 2 + 0.4, -d / 2 - 0.4, h / 2), (w / 2 + 0.4, d / 2 + 0.4, h / 2), (-w / 2 - 0.4, d / 2 + 0.4, h / 2), (-w / 2 - 0.4, 0, h / 2 + rise), (w / 2 + 0.4, 0, h / 2 + rise)])
        v = v @ m[:3, :3].T + m[:3, 3]
        tiles.add(v, [(0, 1, 5, 4), (2, 3, 4, 5)])
        walls.add(v, [(1, 2, 5, 5), (3, 0, 4, 4)])
        for _ in range(rng.integers(1, 4)):
            walls.box(m @ _shift(rng.uniform(-0.4, 0.4) * w, rng.uniform(-0.2, 0.2) * d, h / 2 + rise), (1.0, 1.0, 3.2))
        for u in np.arange(-w / 2 + 1.5, w / 2 - 1, 2.6):  # dormers and windows, a few already awake
            walls.box(m @ _shift(u, -d * 0.3, h / 2 + rise * 0.35), (1.2, 1.6, 1.7))
            if rng.random() < 0.28:
                lit.box(m @ _shift(u, -d * 0.3 - 0.82, h / 2 + rise * 0.38), (0.8, 0.05, 1.0))
    walls.build("Houses outside", craft.principled("Render", "#C9AC98", roughness=0.9)[0])
    tiles.build("Roofs", craft.principled("Tiles", "#7A3F3C", roughness=0.8)[0])
    lit.build("Early windows", craft.glow("Early", "#FFC060", 5))
