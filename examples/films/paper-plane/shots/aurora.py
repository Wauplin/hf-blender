"""Above everything: a sea of clouds in moonlight, peaks like islands, balloons like lanterns, and the sky on fire."""

import math

import craft
import numpy as np
from craft import Heap, Nodes, Rail, fbm, noise, place, smoothstep
from plane import Hero

UP = np.array([0, 0, 1.0])
AIR = "#1C3B63"


def build(ctx):
    scene = ctx.scene
    hero = Hero(ctx)
    flight = hero.flight
    points, _ = flight.path(after=2.0)
    level = -3.2
    look = math.radians(flight._at(flight.look + flight.azimuth, flight.at_beat(48.6)))
    clouds(ctx, points, level)
    peaks(points, level, look)
    curtains(points, look)
    balloons(ctx, flight, points, level, look)
    craft.sky(_night)
    moon = np.array([-math.sin(look + 1.9), math.cos(look + 1.9), 0.42])
    craft.light("SUN", "Moon", tuple(moon), 2.6, "#C4D2FF", target=(0, 0, 0), angle=1.5)
    # the light of the aurora comes from where it hangs
    front = np.array([-math.sin(look), math.cos(look), 0.0])
    craft.light("SUN", "Aurora", tuple(front + UP * 0.55), 0.8, "#4DFFB0", target=(0, 0, 0), angle=50)
    craft.light("SUN", "Violet", tuple(np.array([-math.sin(look - 1.2), math.cos(look - 1.2), 0.5])), 1.1, "#A65CFF", target=(0, 0, 0), angle=60)
    craft.haze(AIR, 0.0052, start=10, most=0.97, sun=tuple(front), sun_color="#2B7488", low=level + 1, high=level + 45, skip=("Paper", "Curtain", "Lantern"))
    hero.light("Key", (-1.2, 2.4, 1.5), 26, "#CFE0FF", 2.0)
    hero.light("Rim", (0.6, 1.6, -2.0), 90, "#6BFFC0", 1.8)
    hero.light("Violet", (2.4, 0.2, -0.8), 34, "#C07BFF", 1.4)
    scene.view_settings.exposure = 0.35
    scene.cycles.max_bounces, scene.cycles.diffuse_bounces = 4, 2


def _night(n, d):
    z = n.split(d)[2]
    base = n.ramp(z, [(0.0, "#23527A"), (0.1, "#143158"), (0.4, "#0A1430"), (1.0, "#04060F")], True)
    power = None
    for scale, size in ((90, 0.055), (170, 0.075)):
        cell = n.new("ShaderNodeTexVoronoi", feature="F1")
        n.put(cell.inputs["Vector"], d)
        cell.inputs["Scale"].default_value = scale
        lucky = n.math("POWER", n.split(cell.outputs["Color"])[0], 5.0)
        star = n.math("MULTIPLY", n.range(cell.outputs["Distance"], size, 0.0, 0.0, 1.0, True), n.math("MULTIPLY", lucky, 14.0))
        power = star if power is None else n.math("ADD", power, star)
    milky = n.math("MULTIPLY", n.range(n.noise(d, 3.0, 8, 0.4), 0.5, 0.8), 0.25)
    power = n.math("MULTIPLY", n.math("ADD", power, milky), n.range(z, 0.03, 0.3))
    return n.mix(n.math("MINIMUM", power, 1.0), base, "#EAF1FF"), n.math("ADD", 0.55, power)


def clouds(ctx, points, level):
    """A real volume: a slab of air in which noise on noise decides where the droplets are."""
    middle = points[len(points) // 2]
    material, n, _ = craft.bare("Clouds")
    p = n.position
    x, y, z = n.split(p)
    drift = n.math("MULTIPLY", n.seconds, 0.5)
    where = n.join(n.math("ADD", x, drift), y, n.math("MULTIPLY", z, 1.25))
    flat = n.join(n.math("ADD", x, drift), y, 0.0)
    swell = n.noise(flat, 0.013, 2)
    heads = n.range(n.noise(flat, 0.028, 2), 0.5, 0.72, 0, 1, True)
    warp = n.vector("ADD", where, n.vector("SCALE", n.new("ShaderNodeTexNoise").outputs["Color"], 2.0))

    def cells(vector, scale, detail):
        node = n.new("ShaderNodeTexVoronoi", feature="F1", normalize=True)
        n.put(node.inputs["Vector"], vector)
        for key, value in (("Scale", scale), ("Detail", detail), ("Roughness", 0.45), ("Lacunarity", 2.3)):
            node.inputs[key].default_value = value
        return n.math("SUBTRACT", 1.0, node.outputs["Distance"])

    puff = n.math("SUBTRACT", cells(warp, 0.055, 3.0), 0.55)
    top = n.math("ADD", level + 0.5, n.math("ADD", n.range(swell, 0.3, 0.7, -7.0, 5.0), n.math("MULTIPLY", heads, 7.0)))
    inside = n.math("SUBTRACT", top, z)
    shape = n.math("ADD", inside, n.math("MULTIPLY", puff, n.math("ADD", 9.0, n.math("MULTIPLY", heads, 7.0))))
    crumbs = n.math("SUBTRACT", n.noise(where, 0.42, 4, rough=0.62), 0.5)  # the edge frays
    shape = n.math("ADD", shape, n.math("MULTIPLY", crumbs, 5.0))
    density = n.math("MULTIPLY", n.range(shape, 0.0, 1.6, 0.0, 1.0, True), DENSITY)
    fog = n.math("MULTIPLY", n.range(z, level - 6, level + 9, 1.0, 0.0, True), 0.004)
    volume = n.new("ShaderNodeVolumePrincipled")
    n.put(volume.inputs["Density"], n.math("ADD", density, fog))
    n.put(volume.inputs["Color"], (0.98, 0.985, 1.0))
    volume.inputs["Anisotropy"].default_value = 0.35
    # what the eighth bounce would bring: a little light of its own, more towards the tops
    n.put(volume.inputs["Emission Color"], "#33508F")
    n.put(volume.inputs["Emission Strength"], n.math("MULTIPLY", density, n.range(z, level - 9, level + 10, 0.006, 0.075)))
    output = next(q for q in material.node_tree.nodes if q.type == "OUTPUT_MATERIAL")
    material.node_tree.links.new(volume.outputs[0], output.inputs["Volume"])
    from hf_blender.kit import stage

    box = stage.box((middle[0], middle[1], level - 2), (1400, 1400, 44), 0, "Clouds")
    box.data.materials.append(material)
    cycles = ctx.scene.cycles
    cycles.volume_bounces = 1
    cycles.samples, cycles.adaptive_threshold = 64, 0.05


DENSITY = 0.9


def peaks(points, level, look):
    """Mountains that pierce the clouds: the only solid ground in sight."""
    material, tree, shader = craft.principled("Peak", "#1B2230", roughness=0.8)
    n = Nodes(tree)
    slope = n.split(n.new("ShaderNodeNewGeometry").outputs["Normal"])[2]
    snow = n.range(n.math("ADD", slope, n.math("MULTIPLY", n.noise(n.position, 0.22, 6), 0.5)), 0.72, 0.86, 0, 1, True)
    n.put(shader.inputs["Base Color"], n.mix(snow, "#10151F", "#E8F0FF"))
    n.put(shader.inputs["Normal"], n.bump(n.noise(n.position, 0.5, 8, rough=0.65), 0.6, 1.0))
    middle = points[len(points) // 2]
    for turn, far, wide, tall, seed in ((0.42, 210, 85, 62, 1), (0.16, 330, 120, 88, 2), (-0.34, 260, 95, 58, 3), (-0.72, 380, 140, 100, 4), (0.85, 290, 120, 84, 5), (-0.05, 520, 200, 104, 6)):
        a = look + turn
        center = middle + np.array([-math.sin(a), math.cos(a), 0]) * far
        axis = np.linspace(-1, 1, 260, dtype=np.float32)
        u, v = np.meshgrid(axis, axis, indexing="ij")
        ridge = fbm(u * 2.2 + seed * 7, v * 2.2, octaves=7, seed=seed, ridged=True, gain=0.52)
        cone = np.clip(1 - np.hypot(u + 0.25 * (noise(u * 2, v * 2, seed=seed) - 0.5), v), 0, 1)
        z = level - 14 + tall * (cone**1.35 * (0.62 + 0.75 * ridge))
        craft.mesh("Peak", np.stack([center[0] + u * wide, center[1] + v * wide, z], -1).reshape(-1, 3), craft.grid_faces(260, 260), material)


def curtains(points, look):
    """Folded ribbons of light. Rays run along them; their lower edge is sharp, their top dissolves."""
    material, n, out = craft.bare("Curtain")
    u, v, _ = n.split(n.coordinates("UV"))
    seed, time = n.attribute("tag")[2], n.seconds
    flow = n.math("ADD", u, n.math("MULTIPLY", time, 0.012))
    rays = n.noise(n.join(n.math("MULTIPLY", flow, 90.0), n.math("MULTIPLY", v, 0.35), seed), 1.0, 5, w=n.math("MULTIPLY", time, 0.55))
    broad = n.noise(n.join(n.math("MULTIPLY", flow, 9.0), 0.0, seed), 1.0, 3, w=n.math("MULTIPLY", time, 0.4))
    lift = n.math("MULTIPLY", n.math("SUBTRACT", rays, 0.5), 0.10)
    high = n.math("SUBTRACT", v, lift)
    foot = n.range(high, 0.03, 0.12, 0, 1, True)
    fall = n.math("EXPONENT", n.math("MULTIPLY", n.math("MAXIMUM", high, 0.0), n.range(broad, 0.3, 0.7, -4.6, -1.7)))
    power = n.math("MULTIPLY", n.math("MULTIPLY", foot, fall), n.math("MULTIPLY", n.range(rays, 0.32, 0.72, 0.18, 1.35), n.range(broad, 0.36, 0.64, 0.02, 1.35)))
    ends = n.math("MULTIPLY", n.range(u, 0.06, 0.24, 0, 1, True), n.range(u, 0.90, 0.68, 0, 1, True))
    power = n.math("MULTIPLY", n.math("MULTIPLY", power, ends), n.range(v, 1.0, 0.75, 0, 1, True))
    # where a fold turns away from the eye the ribbon would end in a hard line: let it dissolve instead
    side = n.math("ABSOLUTE", n.vector("DOT_PRODUCT", n.new("ShaderNodeNewGeometry").outputs["Incoming"], n.new("ShaderNodeNewGeometry").outputs["Normal"]))
    power = n.math("MULTIPLY", power, n.range(side, 0.03, 0.38, 0, 1, True))
    color = n.ramp(high, [(0.03, "#FF2F9E"), (0.13, "#3DFF9A"), (0.24, "#18F58C"), (0.36, "#1BA7D9"), (0.52, "#6A4DFF"), (1.0, "#B03DFF")])
    add = n.new("ShaderNodeAddShader")
    n.tree.links.new(n.new("ShaderNodeBsdfTransparent").outputs[0], add.inputs[0])
    n.tree.links.new(n.emission(color, n.math("MULTIPLY", power, 0.46)), add.inputs[1])
    out(add.outputs[0])
    middle = points[len(points) // 2]
    front, right = np.array([-math.sin(look), math.cos(look), 0]), np.array([math.cos(look), math.sin(look), 0])
    for k, (far, low, tall, shift, tilt) in enumerate(((330, 62, 190, -40, 0.35), (420, 80, 250, 90, -0.25), (520, 70, 300, -190, 0.15), (260, 88, 150, 170, 0.6), (620, 60, 330, 60, -0.05))):
        t = np.linspace(-1, 1, 420)
        x = t * 900 + shift
        y = far + tilt * x + 60 * np.sin(t * 4.2 + k * 2) + 26 * np.sin(t * 11 + k) + 9 * np.sin(t * 31 + 3 * k)
        spine = middle + right * x[:, None] + front * y[:, None]
        rows = np.linspace(0, 1, 24)
        p = spine[None] + UP * (low + rows[:, None, None] * tall) + right * (rows[:, None, None] * 30)
        uv = np.stack(np.broadcast_arrays((t[None] + 1) / 2, rows[:, None]), -1)
        obj = craft.mesh("Curtain", p.reshape(-1, 3), craft.grid_faces(24, 420), material, uv=uv.reshape(-1, 2))
        craft.colors(obj, "tag", np.full(24 * 420, 7.3 * k))
        obj.visible_shadow = obj.visible_diffuse = False


def balloons(ctx, flight, points, level, look):
    """Paper lanterns as large as houses, breathing with their burners."""
    middle = points[len(points) // 2]
    basket = craft.principled("Basket", "#20140E", roughness=0.8)[0]
    rows, columns = 40, 72
    a, b = np.meshgrid(np.linspace(0.02, 1, rows), np.arange(columns) * 2 * math.pi / columns, indexing="ij")
    ribs = 1 + 0.045 * np.abs(np.sin(b * 9))
    r = np.where(a < 0.55, np.sin(a / 0.55 * math.pi / 2), np.cos((a - 0.55) / 0.45 * 1.33)) * ribs
    z = np.where(a < 0.55, np.cos(a / 0.55 * math.pi / 2) * 1.0, -1.35 * np.sin((a - 0.55) / 0.45 * 1.33) / 0.971)
    shape = np.stack([r * np.cos(b), r * np.sin(b), z], -1).reshape(-1, 3)
    places = []
    for turn, far, high, size, color in ((0.30, 62, 9.5, 3.4, "#FF8A3C"), (-0.10, 105, 17, 3.6, "#FFB35A"), (0.52, 120, 14, 3.4, "#FF6A4A"), (-0.42, 84, 7.5, 3.0, "#FFC46B"), (0.12, 170, 25, 3.8, "#FF7A45"), (-0.62, 150, 20, 3.4, "#FF9A50")):  # fmt: skip
        w = look + turn
        at = middle + np.array([-math.sin(w), math.cos(w), 0]) * far
        places.append((np.array([at[0], at[1], level + high]), size, color))
    for beat, side, up, size, color in ((46.7, -7.6, 2.6, 3.1, "#FF7A3C"), (48.6, 8.2, 2.0, 3.4, "#FFA64D"), (50.6, -8.0, 1.6, 2.8, "#FF6A4A")):  # so near that the plane slaloms
        f = flight.at_beat(beat)
        h = math.radians(flight._at(flight.look, f))
        places.append((flight.position(f) + np.array([math.cos(h), math.sin(h), 0]) * side + UP * up, size, color))
    for k, (at, size, color) in enumerate(places):
        material, n, out = craft.bare("Lantern")
        height = n.split(n.coordinates())[2]
        stripe = n.math("GREATER_THAN", n.math("SINE", n.math("MULTIPLY", n.math("ARCTAN2", n.split(n.coordinates())[1], n.split(n.coordinates())[0]), 9.0)), 0.0)
        glow = n.range(height, -size * 1.3, size, 3.4, 0.45, True)
        burn = n.math("ADD", 0.85, n.math("MULTIPLY", n.math("SINE", n.math("ADD", n.math("MULTIPLY", n.seconds, 2.6), k * 1.7)), 0.25))
        n_color = n.mix(n.math("MULTIPLY", stripe, 0.55), color, "#FFE9C8")
        out(n.emission(n_color, n.math("MULTIPLY", glow, burn)))
        obj = craft.mesh("Balloon", shape * size, craft.grid_faces(rows, columns, True), material)
        heap = Heap()
        heap.box(place((0, 0, -size * 1.95), (1, 0, 0), (0, 1, 0)), (size * 0.34, size * 0.34, size * 0.26))
        for sx in (-1, 1):
            for sy in (-1, 1):
                heap.tube([(sx * size * 0.16, sy * size * 0.16, -size * 1.85), (sx * size * 0.2, sy * size * 0.2, -size * 1.3)], size * 0.01, 4)
        load = heap.build("Basket", basket)
        load.parent = obj
        first, last = ctx.start - 28, ctx.end + 28
        craft.bake(obj, "location", [first, last], [tuple(at - UP * 0.8), tuple(at + UP * 0.8 + np.array([1.2, 0.4, 0]))])
        craft.light("POINT", "Burner", tuple(at - UP * size), 900, color, size=size * 0.6)
