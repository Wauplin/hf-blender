"""The can: turned aluminium, printed label, stay-on tab, cold droplets. 1 unit is about 7 cm; it stands on z = 0."""

import math

import bpy
import numpy as np
from shapes import Nodes, curve_through, empty, lathe, link, material, mesh_object, rgb

RADIUS, HEIGHT = 0.40, 2.10
PANEL = 2.045  # height of the lid inside of its rim
LABEL = (0.17, 1.94)

# body, accent ink, foil tint, liquid, pulp (dark, light), peel
FLAVOURS = {
    "yuzu": ("#FFCB05", "#E8371E", "#FFE58A", "#FFB70A", "#F2A400", "#FFE36B", "#FFC61A"),
    "lime": ("#19B45A", "#D9F24B", "#A8F0B4", "#B6E03A", "#8CBF1F", "#DDF08A", "#3E9E2C"),
    "mandarin": ("#FF6A13", "#FFE14A", "#FFC08A", "#FF8A1F", "#F06400", "#FFB54A", "#FF7A12"),
    "pomelo": ("#FF4F7B", "#7A0F3C", "#FFB9C9", "#FF6F8A", "#E8365C", "#FF9DAA", "#FFB65C"),
}
CREAM = "#FFF6E4"

WALL = curve_through(
    [(0.0, 0.115), (0.12, 0.105), (0.215, 0.065), (0.268, 0.012), (0.284, 0.0), (0.302, 0.010), (0.340, 0.070),
     (0.384, 0.135), (0.398, 0.185), (0.40, 0.230), (0.40, 0.230), (0.40, 1.775), (0.40, 1.775), (0.396, 1.830),
     (0.380, 1.895), (0.352, 1.960), (0.334, 1.995), (0.330, 2.030), (0.336, 2.060)], 10,
)  # fmt: skip
SEAM = curve_through(
    [(0.330, 2.020), (0.346, 2.022), (0.351, 2.040), (0.351, 2.085), (0.343, 2.102), (0.329, 2.102), (0.321, 2.088),
     (0.312, 2.030), (0.304, 1.998), (0.294, 1.992), (0.285, 2.000), (0.279, 2.030), (0.270, 2.043), (0.262, PANEL)], 8,
)  # fmt: skip


def wall_radius(z):
    outer = WALL[WALL[:, 1].argmin() :]
    return np.interp(z, outer[:, 1], outer[:, 0])


def printed(ctx, flavour):
    """Lacquer over aluminium: colours keep a metallic depth, cream ink is flat, the foil is bare metal with a tint."""
    body, accent, foil, *_ = FLAVOURS[flavour]
    m = material(f"Label {flavour}", roughness=0.30, coat_weight=0.55, coat_roughness=0.07)
    image = bpy.data.images.load(str(ctx.asset(f"label-{flavour}.png")), check_existing=True)
    image.colorspace_settings.name = "Non-Color"
    texture = m("ShaderNodeTexImage", {}, image=image, interpolation="Cubic", extension="EXTEND")
    masks = m("ShaderNodeSeparateColor", {0: texture}, out=None).outputs
    color = m.mix(masks[2], rgb(body), rgb(foil))
    color = m.mix(masks[0], color, rgb(CREAM))
    color = m.mix(masks[1], color, rgb(accent))
    m.put(m.sockets["base_color"], color)
    ink = m.math("MAXIMUM", masks[0], masks[1])
    metal = m.math("ADD", 0.25, m.math("MULTIPLY", masks[2], 0.75))
    m.put(m.sockets["metallic"], m.math("MULTIPLY", metal, m.math("SUBTRACT", 1.0, ink)))
    flakes = m("ShaderNodeTexNoise", {"Scale": 7.0, "Detail": 3.0})
    rough = m.ramp(flakes, 0.3, 0.7, 0.24, 0.33)
    m.put(m.sockets["roughness"], m.math("SUBTRACT", rough, m.math("MULTIPLY", masks[2], 0.06)))
    step = m.math("ADD", ink, m.math("MULTIPLY", masks[2], -0.6))  # inks have a thickness
    m.put(m.sockets["normal"], m("ShaderNodeBump", {"Height": step, "Strength": 0.25, "Distance": 0.0015}))
    return m.material


def aluminium(name="Aluminium", roughness=0.22, brushed=False):
    m = material(name, base_color=rgb("#DDE0E3"), metallic=1.0, roughness=roughness)
    if brushed:  # the rolling lines of the sheet, all in one direction
        where = m("ShaderNodeTexCoord", out="Object")
        lines = m("ShaderNodeTexNoise", {
            "Vector": m("ShaderNodeMapping", {"Vector": where, "Scale": (3, 260, 3)}), "Scale": 2.0, "Detail": 4.0})  # fmt: skip
        m.put(m.sockets["roughness"], m.ramp(lines, 0.3, 0.7, roughness * 0.75, roughness * 1.35))
        m.put(m.sockets["normal"], m("ShaderNodeBump", {"Height": lines, "Strength": 0.10, "Distance": 0.002}))
    return m.material


def ellipse(cx, cy, rx, ry, n=48, power=2.0, reverse=False):
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    if reverse:
        a = a[::-1]
    c, s = np.cos(a), np.sin(a)
    return np.stack([cx + rx * np.sign(c) * np.abs(c) ** (2 / power), cy + ry * np.sign(s) * np.abs(s) ** (2 / power)], 1)


def sheet(name, outlines, thickness, bevel, mat, parent, location=(0, 0, 0)):
    """A flat piece of metal from outlines (the first one outside, then holes), with rolled edges."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.fill_mode = "2D", "BOTH"
    curve.extrude, curve.bevel_depth, curve.bevel_resolution, curve.offset = thickness / 2, bevel, 4, -bevel
    for outline in outlines:
        spline = curve.splines.new("POLY")
        spline.points.add(len(outline) - 1)
        spline.points.foreach_set("co", np.c_[outline, np.zeros(len(outline)), np.ones(len(outline))].ravel())
        spline.use_cyclic_u = True
    curve.materials.append(mat)
    obj = link(bpy.data.objects.new(name, curve), parent)
    obj.location = location
    return obj


def lid(parent, brushed=True):
    """Rim, panel with its mouth, tongue and tab. The tab turns around `tab.pivot`, the tongue around `tongue.hinge`."""
    metal, sheet_metal = aluminium("Rim", 0.16), aluminium("Panel", 0.24, brushed)
    top = empty("Lid", parent)
    lathe("Seam", SEAM, metal, top)
    mouth = dict(cx=0.0, cy=-0.135, rx=0.118, ry=0.088, power=2.3)
    outer = ellipse(0, 0, 0.264, 0.264, 128)
    sheet("Panel", [outer, ellipse(**mouth)], 0.004, 0.003, sheet_metal, top, (0, 0, PANEL - 0.004))
    # The bead pressed around the mouth, and the shallow dish in which the finger goes.
    bead = curve_through([(0.0, 0.0), (0.0035, 0.0045), (0.009, 0.006), (0.0145, 0.0045), (0.018, 0.0)], 4)
    ring = ellipse(0.0, -0.135, 1, 1, 96, 2.3) - (0.0, -0.135)
    vertices, faces, n = [], [], len(ring)
    for r, z in bead:
        vertices += [((0.124 + r) * x, -0.135 + (0.094 + r) * y, PANEL + z) for x, y in ring]
    for i in range(len(bead) - 1):
        faces += [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for j in range(n)]
    mesh_object("Bead", vertices, faces, sheet_metal, top)

    hinge = empty("Tongue hinge", top)
    hinge.location = (0, -0.135 + 0.080, PANEL - 0.004)
    tongue = sheet("Tongue", [ellipse(0, -0.080, 0.1155, 0.0855, 48, 2.3)], 0.004, 0.003, sheet_metal, hinge)

    pivot = empty("Tab pivot", top)
    pivot.location = (0, -0.012, PANEL + 0.016)
    outline = ellipse(0, 0.075, 0.083, 0.155, 64, 2.6)
    outline[:, 0] *= 1 - 0.18 * np.clip((outline[:, 1] - 0.05) / 0.18, 0, 1)
    finger = ellipse(0, 0.150, 0.050, 0.050, 40, 2.4, True)
    slot = ellipse(0, 0.012, 0.034, 0.030, 32, 2.0, True)
    tab_metal = aluminium("Tab", 0.17)
    tab = sheet("Tab", [outline, finger, slot], 0.010, 0.0085, tab_metal, pivot)
    sheet("Tab tongue", [ellipse(0, 0.014, 0.026, 0.030, 32)], 0.003, 0.002, tab_metal, pivot, (0, 0, -0.004))
    rivet = curve_through([(0.0, 0.0085), (0.012, 0.008), (0.0165, 0.004), (0.0175, -0.004), (0.024, -0.012)], 6)
    lathe("Rivet", rivet, metal, pivot, 48).location = (0, 0.012, 0)
    # The well behind the finger hole, dark enough to draw the tab.
    top["tab"], top["tongue"] = pivot.name, hinge.name
    return top, pivot, hinge, tongue, tab


def can(ctx, flavour="yuzu", drops=2600, seed=0, brushed=True, name="Can", clear=None):
    """The whole can under one empty. Returns (root, parts). `drops` is the number of droplets on the wall."""
    root = empty(name)
    wall = lathe("Wall", WALL, printed(ctx, flavour), root, 192, LABEL)
    # Under the label's edge and on the neck the metal is bare.
    wall.data.materials.append(aluminium("Bare", 0.2))
    z = np.empty(len(wall.data.vertices) * 3, np.float32)
    wall.data.vertices.foreach_get("co", z)
    faces = np.empty(len(wall.data.polygons) * 4, np.int32)
    wall.data.polygons.foreach_get("vertices", faces)
    middle = z.reshape(-1, 3)[faces.reshape(-1, 4)][:, :, 2].mean(1)
    foot = np.arange(len(middle)) < len(middle) * 0.13
    wall.data.polygons.foreach_set("material_index", ((middle > LABEL[1] - 0.004) | (middle < LABEL[0]) | foot).astype(np.int32))
    top, tab, tongue, *_ = lid(root, brushed)
    parts = {"wall": wall, "lid": top, "tab": tab, "tongue": tongue}
    if drops:
        parts["drops"] = droplets(ctx, drops, seed, root, clear)
    return root, parts


# --- condensation -----------------------------------------------------------------------------------------------------


def water(ctx, name="Water", tint="#FFFFFF"):
    """Clear drops. Cycles bends the light; EEVEE gets the look of it: a rim, a highlight and what lies behind."""
    if ctx.engine == "cycles":
        m = material(name, base_color=rgb(tint), roughness=0.0, transmission_weight=1.0, ior=1.33)
        see_through(m, 0.86)
        return m.material
    return fake_glass(name, 0.07, 1.0, rgb(tint))


def fake_glass(name, veil, edge, tint=(1, 1, 1), bump=None):
    """For EEVEE, which has no refraction of what is close behind: transparent, reflecting more towards the edges.

    `veil` is how much of the drop always reflects, `edge` how dark its outline gets.
    """
    m = material(name)
    normal = {"Normal": bump(m)} if bump else {}
    facing = m("ShaderNodeLayerWeight", {"Blend": 0.42, **normal}, out="Facing")
    rim = m.math("POWER", facing, 1.3)
    shade = m.mix(m.math("MULTIPLY", rim, edge), tint, tuple(0.22 * c for c in tint))
    clear = m("ShaderNodeBsdfTransparent", {"Color": shade})
    gloss = m("ShaderNodeBsdfAnisotropic", {"Color": (1, 1, 1), "Roughness": 0.03, **normal})
    share = m.math("ADD", veil, m.math("MULTIPLY", m.math("POWER", facing, 3.0), 0.55))
    m.put(m.output.inputs[0], m("ShaderNodeMixShader", {0: share, 1: clear, 2: gloss}))
    m.material.surface_render_method = "BLENDED"
    m.material.use_transparency_overlap = False
    return m.material


def see_through(m, amount=0.9, tint=(1, 1, 1)):
    """Lets light through towards what is behind: without caustics, Cycles would give glass a black shadow."""
    path = m("ShaderNodeLightPath", out=None).outputs
    hidden = m.math("MULTIPLY", m.math("MAXIMUM", path["Is Shadow Ray"], path["Is Diffuse Ray"]), amount)
    clear = m("ShaderNodeBsdfTransparent", {"Color": tint})
    m.put(m.output.inputs[0], m("ShaderNodeMixShader", {0: hidden, 1: m.shader.outputs[0], 2: clear}))


def cap(rings, sides, sag):
    """A drop of radius 1 on a wall: x across, y up along the wall, z away from it. Gravity makes it heavier below."""
    vertices = [(0, 0, 0.46)]
    for i in range(1, rings + 1):
        t = i / rings
        r, h = math.sin(t * math.pi / 2), 0.46 * math.cos(t * math.pi / 2) ** 0.75
        if i == rings:
            h = -0.12  # goes into the wall, so that no light leaks at the edge
        for j in range(sides):
            a = 2 * math.pi * j / sides
            x, y = r * math.cos(a), r * math.sin(a)
            stretch = 1 + sag * (0.35 if y < 0 else 0.75) * abs(y)
            vertices.append((x * (1 - 0.16 * sag * max(y, 0)), y * stretch, h * (1 - 0.35 * sag * y)))
    faces = [(0, 1 + j, 1 + (j + 1) % sides) for j in range(sides)]
    for i in range(rings - 1):
        a, b = 1 + i * sides, 1 + (i + 1) * sides
        faces += [(a + j, b + j, b + (j + 1) % sides, a + (j + 1) % sides) for j in range(sides)]
    return np.array(vertices), faces


def place_drops(count, seed, low=0.24, high=1.90, sizes=(0.0035, 0.021), clear=None):
    """(angle, z, radius) of drops that do not touch: large ones first, small ones fill what is left."""
    rng = np.random.default_rng(seed)
    radii = np.sort(sizes[0] + (sizes[1] - sizes[0]) * rng.power(0.28, count))[::-1]
    cell, table, kept = 0.05, {}, []
    for radius in radii:
        for _ in range(12):
            angle, z = rng.uniform(-math.pi, math.pi), rng.uniform(low, high)
            if clear and clear(angle, z, radius):
                continue
            x = angle * RADIUS
            i, j = int(x // cell), int(z // cell)
            near = [d for a in (-1, 0, 1) for b in (-1, 0, 1) for d in table.get((i + a, j + b), ())]
            if all((x - q[0]) ** 2 + (z - q[1]) ** 2 > (1.12 * (radius + q[2])) ** 2 for q in near):
                table.setdefault((i, j), []).append((x, z, radius))
                kept.append((angle, z, radius))
                break
    return np.array(kept)


def droplets(ctx, count, seed=0, parent=None, clear=None, sizes=(0.0035, 0.021), low=0.24, high=1.90):
    """All drops as one mesh, for speed."""
    rng = np.random.default_rng(seed + 1)
    places = place_drops(count, seed, low, high, sizes, clear)
    vertices, faces, begin = [], [], 0
    for big in (True, False):
        chosen = places[(places[:, 2] > 0.008) == big]
        shapes = [cap(*((8, 28) if big else (4, 14)), sag) for sag in (0.0, 0.25, 0.6)]
        for angle, z, radius in chosen:
            shape, polygons = shapes[rng.choice(3, p=(0.35, 0.4, 0.25)) if radius > 0.010 else rng.choice(2)]
            turn = 0.35 * rng.normal()
            x = (shape[:, 0] + 0.10 * math.sin(turn * 9) * shape[:, 0] * shape[:, 1]) * radius
            y, h = shape[:, 1] * radius, shape[:, 2] * radius
            r = wall_radius(z + y) + h
            a = angle + x / RADIUS
            vertices.append(np.stack([r * np.sin(a), -r * np.cos(a), z + y], 1))
            faces += [tuple(i + begin for i in p) for p in polygons]
            begin += len(shape)
    return mesh_object("Droplets", np.concatenate(vertices), faces, water(ctx), parent)


__all__ = ["CREAM", "fake_glass", "see_through", "FLAVOURS", "HEIGHT", "PANEL", "RADIUS", "Nodes", "aluminium", "can", "droplets", "water"]
