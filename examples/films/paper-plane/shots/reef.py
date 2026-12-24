"""A reef blown out of glass. Light comes down in shafts, caustics crawl over the sand, the surface waits above."""

import math

import bpy
import craft
import numpy as np
from craft import Heap, Nodes, Rail, fbm
from plane import Hero

UP = np.array([0, 0, 1.0])
GLASS = {
    "rose": ("#FFB3C6", "#FF3D77"), "amber": ("#FFE0A8", "#FF9A2E"), "violet": ("#D9C2FF", "#8A4DFF"),
    "aqua": ("#C8FFF6", "#18D6C8"), "coral": ("#FFC9B0", "#FF5A36"), "pearl": ("#FFFFFF", "#CFE6FF"),
}  # fmt: skip


def build(ctx):
    scene, rng = ctx.scene, np.random.default_rng(12)
    hero = Hero(ctx, fstop=2.8)
    flight = hero.flight
    points, _ = flight.path(after=1.0)
    rail = Rail(points, step=0.5, before=40, after=60, soft=3)
    top = float(flight.position(flight.at_beat(43.75))[2])
    floor = points[:, 2].min() - 3.6
    ground = lambda x, y: _ground(rail, floor, x, y)  # noqa: E731
    seabed(rail, ground)
    glass = {name: blown(name, *pair) for name, pair in GLASS.items()}
    garden(rail, ground, glass, rng)
    fish(ctx, flight, rng)
    bubbles(ctx, points, floor, rng)
    surface(rail, top)
    shafts(rail, top, floor, rng)
    sun = np.array([-0.25, 0.55, 0.8])
    sun /= np.linalg.norm(sun)
    craft.sky(lambda n, d: (n.ramp(n.range(n.split(d)[2], -0.6, 1.0), [(0.0, "#020B24"), (0.42, "#06305C"), (0.75, "#1E9CC0"), (1.0, "#C6FFF4")]), 0.7))
    craft.light("SUN", "Sun", tuple(sun), 2.6, "#BFF3FF", target=(0, 0, 0), angle=3)
    craft.haze("#06305E", 0.050, start=3, most=0.985, sun=tuple(sun), sun_color="#3FC3D6", skip=("Paper", "Shaft", "Surface"))
    hero.light("Key", (-1.0, 2.6, 1.6), 44, "#F2FFF6", 1.8)
    hero.light("Rim", (1.0, 1.4, -2.0), 70, "#9FFFF0", 1.6)
    scene.cycles.max_bounces, scene.cycles.transmission_bounces, scene.cycles.diffuse_bounces = 9, 9, 2
    scene.view_settings.exposure = 0.1


def _ground(rail, floor, x, y):
    _, beside = rail.nearest(x, y, 2)
    beside = np.abs(beside.reshape(np.shape(x)))
    dunes = 0.55 * fbm(np.asarray(x) * 0.16, np.asarray(y) * 0.16, octaves=4, seed=4)
    bank = 5.5 * craft.smoothstep(3.0, 22, beside) * (0.45 + 1.1 * fbm(np.asarray(x) * 0.1, np.asarray(y) * 0.1, octaves=3, seed=9))
    return floor + dunes + bank


def caustics(n, position):
    """Bright net of light on whatever lies below the waves."""
    x, y, z = n.split(position)
    where = n.join(n.math("ADD", x, n.math("MULTIPLY", z, 0.35)), n.math("SUBTRACT", y, n.math("MULTIPLY", z, 0.6)), 0.0)
    time, nets = n.seconds, []
    for scale, speed, shift in ((0.62, 0.55, 0.0), (1.05, -0.7, 5.0)):
        sway = n.new("ShaderNodeTexNoise", noise_dimensions="4D")
        n.put(sway.inputs["Vector"], where)
        n.put(sway.inputs["W"], n.math("ADD", n.math("MULTIPLY", time, 0.4), shift))
        sway.inputs["Scale"].default_value, sway.inputs["Detail"].default_value = 0.9, 2
        cell = n.new("ShaderNodeTexVoronoi", voronoi_dimensions="4D", feature="DISTANCE_TO_EDGE")
        n.put(cell.inputs["Vector"], n.vector("ADD", where, n.vector("SCALE", sway.outputs["Color"], 1.5)))
        n.put(cell.inputs["W"], n.math("MULTIPLY", time, speed))
        cell.inputs["Scale"].default_value = scale
        line = n.math("SUBTRACT", 1.0, n.math("MULTIPLY", cell.outputs["Distance"], 1.9), clamp=True)
        nets.append(n.math("ADD", n.math("POWER", line, 14.0), n.math("MULTIPLY", n.math("POWER", line, 3.0), 0.22)))
    return n.math("ADD", n.math("MULTIPLY", nets[0], 0.75), n.math("MULTIPLY", nets[1], n.math("ADD", 0.35, nets[0])))


def seabed(rail, ground):
    middle = rail.points[len(rail.points) // 2]
    t = np.linspace(-1, 1, 520)
    axis = np.sign(t) * np.abs(t) ** 1.5 * 75
    x, y = np.meshgrid(axis + middle[0], axis + middle[1], indexing="ij")
    z = ground(x, y)
    material, tree, shader = craft.principled("Sand", "#D9C7A0", roughness=0.9, specular_ior_level=0.2)
    n = Nodes(tree)
    p = n.position
    a, b, _ = n.split(p)
    ripple = n.math("SINE", n.math("MULTIPLY", n.math("ADD", n.math("ADD", a, n.math("MULTIPLY", b, 0.4)), n.math("MULTIPLY", n.noise(p, 0.6, 3), 2.2)), 9.0))
    grain = n.noise(p, 40, 2)
    n.put(shader.inputs["Base Color"], n.ramp(n.noise(p, 0.5, 5), [(0.3, "#2C3858"), (0.7, "#6C7694")]))
    n.put(shader.inputs["Normal"], n.bump(n.math("ADD", n.math("MULTIPLY", ripple, 0.5), n.math("MULTIPLY", grain, 0.3)), 0.35, 0.08))
    n.put(shader.inputs["Emission Color"], "#C6F5DC")
    n.put(shader.inputs["Emission Strength"], n.math("MULTIPLY", caustics(n, p), 0.95))
    craft.mesh("Sand", np.stack([x, y, z], -1).reshape(-1, 3), craft.grid_faces(520, 520), material)


def blown(name, pale, deep):
    """Tinted glass: pale at the root, deep and slightly glowing at the tips, with an oily film."""
    material, tree, shader = craft.principled(f"Glass {name}", pale, roughness=0.02, transmission_weight=1.0, ior=1.46, coat_weight=1.0)
    n = Nodes(tree)
    tip = n.attribute("tip")[2]
    n.put(shader.inputs["Base Color"], n.mix(n.range(tip, 0.0, 0.9), "#F4FBFF", pale))
    # the edge of a glass rod gathers the light of the whole rod: a thin bright line, the middle stays clear
    edge = n.new("ShaderNodeLayerWeight")
    edge.inputs["Blend"].default_value = 0.5
    rim = n.math("POWER", edge.outputs["Facing"], 3.5)
    n.put(shader.inputs["Emission Color"], n.mix(n.math("MULTIPLY", rim, 0.45), deep, "#FFFFFF"))
    heart = n.math("MULTIPLY", n.math("POWER", tip, 5.0), 0.35)
    n.put(shader.inputs["Emission Strength"], n.math("ADD", heart, n.math("MULTIPLY", rim, n.range(tip, 0.0, 1.0, 0.25, 1.25))))
    for socket, value in (("Thin Film Thickness", 420.0), ("Thin Film IOR", 1.5)):
        shader.inputs[socket].default_value = value
    return material


# --- species. Each returns a mesh of unit size, standing on the origin


def staghorn(rng, spread=0.5, levels=5):
    heap = Heap()

    def grow(at, way, length, radius, level):
        bend = way + rng.normal(0, 0.18, 3)
        bend /= np.linalg.norm(bend)
        end = at + (way + bend) / 2 * length
        mid = at + way * length * 0.5
        t = np.linspace(0, 1, 6)[:, None]
        line = (1 - t) ** 2 * at + 2 * t * (1 - t) * mid + t**2 * end
        tip = level / levels
        r = np.linspace(radius, radius * 0.72, 6)
        if level == levels:
            r = radius * np.array([1, 0.95, 0.9, 0.95, 1.05, 0.35])
        heap.tube(line, r, 8, tip)
        if level < levels:
            for _ in range(2 if rng.random() < 0.8 else 3):
                new = bend + rng.normal(0, spread, 3) + UP * 0.28
                grow(end, new / np.linalg.norm(new), length * rng.uniform(0.72, 0.9), radius * 0.72, level + 1)

    for _ in range(3):
        way = UP + rng.normal(0, 0.45, 3)
        grow(np.zeros(3), way / np.linalg.norm(way), 0.29, 0.072, 0)
    return heap


def fan(rng):
    heap = Heap()

    def grow(x, y, angle, length, radius, level):
        x2, y2 = x + math.sin(angle) * length, y + math.cos(angle) * length
        wave = lambda a, b: (a, 0.05 * math.sin(a * 5) + 0.04 * math.sin(b * 6), b)  # noqa: E731
        mx, my = (x + x2) / 2 + rng.normal(0, 0.01), (y + y2) / 2
        heap.tube([wave(x, y), wave(mx, my), wave(x2, y2)], [radius, radius * 0.92, radius * 0.85], 6, level / 7)
        if level < 7:
            for turn in (-1, 1) if rng.random() < 0.86 else (rng.choice([-1, 1]),):
                grow(x2, y2, angle * 0.94 + turn * rng.uniform(0.13, 0.34), length * rng.uniform(0.84, 0.97), radius * 0.83, level + 1)

    grow(0, 0, 0, 0.19, 0.046, 0)
    return heap


def tubes(rng):
    heap = Heap()
    for _ in range(11):
        x, y = rng.normal(0, 0.16, 2)
        tall, r = rng.uniform(0.35, 1.0), rng.uniform(0.05, 0.10)
        t = np.linspace(0, 1, 16)
        line = np.stack([x * (1 + 0.8 * t**2), y * (1 + 0.8 * t**2), t * tall], 1)
        width = r * (0.62 + 0.38 * t + 0.35 * np.exp(-(((t - 1) / 0.08) ** 2)))
        inside = np.concatenate([line, line[::-1][:12] - (0, 0, 0.004)])
        heap.tube(inside, np.concatenate([width, width[::-1][:12] * 0.8]), 20, np.repeat(np.concatenate([t, t[::-1][:12]]), 20).mean() * 0 + 0.55)
    return heap


def anemone(rng):
    heap = Heap()
    for _ in range(70):
        a, lean = rng.uniform(0, 2 * math.pi), rng.uniform(0.05, 1.0)
        way = np.array([math.cos(a), math.sin(a), 0])
        t = np.linspace(0, 1, 10)[:, None]
        line = way * (0.12 * lean + 0.55 * lean * t**1.3) + UP * (0.75 * t * (1.2 - 0.55 * lean * t))
        line += np.array([math.cos(a * 3), math.sin(a * 5), 0]) * 0.05 * np.sin(t * 5)
        heap.tube(line, 0.022 * np.array([1.1, 1, 0.95, 0.9, 0.85, 0.8, 0.8, 1.0, 1.7, 0.6]), 8, 0.9)
    return heap


def dome(rng):
    """Brain coral: folds that wander over a dome."""
    heap = Heap()
    rows, columns = 90, 220
    a, b = np.meshgrid(np.linspace(0.02, 1.75, rows), np.arange(columns) * 2 * math.pi / columns, indexing="ij")
    p = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], -1)
    k = float(rng.uniform(0, 50))
    folds = np.abs(np.sin(14 * fbm(p[..., 0] * 2 + k, p[..., 1] * 2, p[..., 2] * 2, octaves=2, seed=2)))
    r = 0.5 * (1 + 0.10 * folds**0.6)
    heap.add((p * r[..., None] * (1.15, 1.0, 0.8) + UP * 0.05).reshape(-1, 3), craft.grid_faces(rows, columns, True), None, 0.35)
    return heap


def garden(rail, ground, glass, rng):
    from hf_blender.kit import scatter

    kinds = {
        "Staghorn": (staghorn, 4, 230, (1.0, 3.4), ("rose", "coral", "violet", "amber")),
        "Fan": (fan, 4, 130, (1.2, 3.0), ("violet", "coral", "rose", "aqua")),
        "Tubes": (tubes, 3, 130, (0.9, 2.6), ("amber", "aqua", "pearl")),
        "Anemone": (anemone, 3, 170, (0.6, 1.5), ("aqua", "rose", "pearl")),
        "Dome": (dome, 3, 90, (0.7, 2.2), ("aqua", "amber", "violet")),
    }
    for number, (name, (make, variants, count, sizes, tints)) in enumerate(kinds.items()):
        spots = _spots(rail, ground, count, rng, number)
        for v in range(variants):
            body = make(np.random.default_rng(100 * number + v)).build(name, glass[tints[v % len(tints)]], True, "tip")
            chosen = spots[v::variants]
            for p in chosen:
                obj = bpy.data.objects.new(name, body.data)
                bpy.context.scene.collection.objects.link(obj)
                near = min(1.0, 0.45 + p[3] / 9)  # small ones beside the way, tall ones on the banks
                size = rng.uniform(*sizes) * near
                obj.location, obj.scale = p[:3] - UP * 0.05 * size, (size,) * 3
                obj.rotation_euler = (rng.normal(0, 0.12), rng.normal(0, 0.12), rng.uniform(0, 6.28))
            body.hide_render = body.hide_viewport = True
    stone = craft.principled("Stone", "#2C3550", roughness=0.8)[0]
    a, b = np.meshgrid(np.linspace(0.02, math.pi - 0.02, 40), np.arange(70) * 2 * math.pi / 70, indexing="ij")
    p = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], -1)
    r = 0.5 + 0.7 * fbm(*(p[..., i] * 1.6 + 5 for i in range(3)), octaves=5, seed=6)
    rock = craft.mesh("Rock", (p * r[..., None] * (1.2, 0.9, 0.7)).reshape(-1, 3), craft.grid_faces(40, 70, True), stone)
    scatter.instances(rock, [tuple(q[:3]) for q in _spots(rail, ground, 260, rng, 9)], scale=(0.4, 2.0), seed=2)


def _spots(rail, ground, count, rng, seed):
    """Clumps along both sides, none in the way."""
    s, side = rng.uniform(12, rail.s[-1] - 8, count * 6), rng.choice([-1, 1], count * 6)
    beside = 1.7 + rng.gamma(1.6, 3.6, count * 6)
    p, _, right = rail.at(s)
    x, y = (p + right * (side * beside)[:, None])[:, :2].T
    clump = craft.noise(x * 0.33 + seed * 9.1, y * 0.33, seed=seed)
    keep = np.argsort(-(clump + rng.uniform(0, 0.35, len(x))))[:count]
    x, y = x[keep], y[keep]
    return np.stack([x, y, ground(x, y), beside[keep]], 1)


# --- life


def fish(ctx, flight, rng):
    """Schools of glass fish that turn together as the plane comes through."""
    profile = np.array([(0.5, 0.0), (0.42, 0.055), (0.25, 0.11), (0.05, 0.13), (-0.15, 0.095), (-0.32, 0.04), (-0.38, 0.022)])
    v, a = [], np.arange(10) * 2 * math.pi / 10
    for y, r in profile:
        v += [(math.cos(w) * max(r, 0.004) * 0.42, y, math.sin(w) * max(r, 0.004)) for w in a]
    f = craft.grid_faces(len(profile), 10, True)
    n0 = len(v)
    v += [(0, -0.36, 0.02), (0, -0.56, 0.13), (0, -0.48, 0.0), (0, -0.56, -0.13), (0, -0.36, -0.02), (0, 0.15, 0.12), (0, -0.12, 0.21), (0, -0.15, 0.09)]
    f = [tuple(q) for q in f] + [(n0, n0 + 1, n0 + 2), (n0, n0 + 2, n0 + 4), (n0 + 4, n0 + 2, n0 + 3), (n0 + 5, n0 + 6, n0 + 7)]
    data = bpy.data.meshes.new("Fish")
    data.from_pydata(v, [], f)
    data.shade_smooth()
    skins = []
    for color, glow in (("#FFD27A", 0.25), ("#7FF5FF", 0.3)):
        material, _, shader = craft.principled("Fish", color, roughness=0.12, metallic=0.55, coat_weight=1.0)
        shader.inputs["Emission Color"].default_value, shader.inputs["Emission Strength"].default_value = (*craft.rgb(color), 1), glow
        shader.inputs["Thin Film Thickness"].default_value = 380
        skins.append(material)
    frames = list(range(ctx.start - 28, ctx.end + 29, 2))
    for number, (beat, away, color, count) in enumerate(((38.0, (-2.6, 5.5, 0.4), 0, 90), (40.5, (4.6, 6.0, 1.2), 1, 110), (42.6, (-3.5, 5.0, 1.0), 0, 90))):
        f0 = flight.at_beat(beat)
        h = math.radians(flight._at(flight.look, f0))
        ahead, right = np.array([-math.sin(h), math.cos(h), 0]), np.array([math.cos(h), math.sin(h), 0])
        center = flight.position(f0) + right * away[0] + ahead * away[1] + UP * away[2]
        way = (right * -math.copysign(0.8, away[0]) + ahead * 0.9) * 1.6
        mesh_ = data.copy()
        mesh_.materials.append(skins[color])
        for _ in range(count):
            offset = rng.normal(0, 1, 3) * (1.7, 1.7, 0.75)
            phase, size = rng.uniform(0, 6.28), rng.uniform(0.35, 0.7)
            obj = craft.link("Fish", mesh_)
            obj.scale = (size,) * 3
            where = []
            for fr in frames:
                t = (fr - f0) / ctx.fps
                swirl = 0.55 * t
                o = np.array([offset[0] * math.cos(swirl) - offset[1] * math.sin(swirl), offset[0] * math.sin(swirl) + offset[1] * math.cos(swirl), offset[2]])
                scare = 1 + 0.75 * craft.smoothstep(-0.4, 0.9, t)  # they open like a curtain
                where.append(center + way * t + o * scare + UP * 0.12 * math.sin(phase + t * 2))
            where = np.array(where)
            step = np.gradient(where, axis=0)
            yaw = np.unwrap(np.arctan2(-step[:, 0], step[:, 1])) + 0.18 * np.sin(phase + np.array(frames) * 0.9)
            craft.bake(obj, "location", frames, [tuple(p) for p in where])
            craft.bake(obj, "rotation_euler", frames, [(float(d), 0.0, float(w)) for w, d in zip(yaw, np.clip(step[:, 2] * 4, -0.5, 0.5))])


def bubbles(ctx, points, floor, rng):
    from hf_blender.kit import stage

    material = craft.principled("Bubble", "#FFFFFF", roughness=0.0, transmission_weight=1.0, ior=1.15)[0]
    ball = stage.sphere((0, 0, 0), 1, 3, "Bubble")
    ball.data.materials.append(material)
    first, last = ctx.start - 28, ctx.end + 28
    seconds = (last - first) / ctx.fps
    for k in range(420):
        p = points[rng.integers(0, len(points))] + rng.normal(0, 2.6, 3) * (1, 1, 0.6)
        size = float(rng.gamma(2.0, 0.012) + 0.008)
        obj = craft.link("Bubble", ball.data)
        obj.scale = (size,) * 3
        rise = 0.5 + 6 * size
        craft.bake(obj, "location", [first, last], [tuple(p - UP * rise * seconds * 0.5), tuple(p + UP * rise * seconds * 0.5 + rng.normal(0, 0.2, 3) * (1, 1, 0))])
    ball.hide_render = True


def surface(rail, top):
    """The skin of the sea from below: a mirror with a bright window in it."""
    s, cross = np.arange(0, rail.s[-1], 1.0), np.linspace(-60, 60, 121)
    p, _, right = rail.at(s)
    v = p[:, None] + right[:, None] * cross[None, :, None]
    v[..., 2] = top
    material, n, out = craft.bare("Surface")
    where = n.position
    time = n.seconds
    waves = n.math("ADD", n.noise(where, 0.17, 3, w=n.math("MULTIPLY", time, 0.6)), n.math("MULTIPLY", n.noise(where, 0.6, 2, w=n.math("MULTIPLY", time, 1.1)), 0.45))
    normal = n.bump(waves, 1.0, 2.2)
    facing = n.math("ABSOLUTE", n.vector("DOT_PRODUCT", n.new("ShaderNodeNewGeometry").outputs["Incoming"], normal))
    window = n.range(facing, 0.30, 0.72, 0.0, 1.0, True)
    far = n.new("ShaderNodeCameraData").outputs["View Distance"]
    window = n.math("MULTIPLY", window, n.math("EXPONENT", n.math("MULTIPLY", far, -0.045)))
    window = n.math("ADD", window, n.math("MULTIPLY", n.math("EXPONENT", n.math("MULTIPLY", far, -0.42)), 0.9), clamp=True)  # daylight, once it is near
    color = n.ramp(window, [(0.0, "#07406E"), (0.35, "#1C8FB8"), (0.7, "#8CF0E8"), (1.0, "#FFFFFF")])
    out(n.emission(color, n.range(window, 0, 1, 0.4, 2.2)))
    obj = craft.mesh("Surface", v.reshape(-1, 3), craft.grid_faces(len(s), 121), material)
    obj.visible_shadow = obj.visible_diffuse = False


def shafts(rail, top, floor, rng):
    material, n, out = craft.bare("Shaft")
    u, v, _ = n.split(n.coordinates("UV"))
    side = n.math("SUBTRACT", 1.0, n.math("ABSOLUTE", n.math("SUBTRACT", n.math("MULTIPLY", u, 2.0), 1.0)))
    streak = n.noise(n.join(n.math("MULTIPLY", u, 3.0), n.math("MULTIPLY", n.seconds, 0.25), n.attribute("tag")[2]), 2.0, 3)
    fade = n.math("MULTIPLY", n.math("POWER", v, 1.3), n.range(v, 0.9, 1.0, 1.0, 0.5))
    power = n.math("MULTIPLY", n.math("MULTIPLY", n.math("POWER", side, 1.6), fade), n.range(streak, 0.35, 0.7, 0.05, 0.5))
    add = n.new("ShaderNodeAddShader")
    n.tree.links.new(n.new("ShaderNodeBsdfTransparent").outputs[0], add.inputs[0])
    n.tree.links.new(n.emission("#A8FFF0", power), add.inputs[1])
    out(add.outputs[0])
    heap = Heap()
    for _ in range(46):
        p, along, right = rail.at(rng.uniform(14, rail.s[-1]))
        side_ = rng.uniform(3, 17) * rng.choice([-1, 1])
        head = p * (1, 1, 0) + right * side_ + UP * top
        foot = head + np.array([0.25, -0.55, -1.0]) * (top - floor + 1) * 1.05
        wide = rng.uniform(0.5, 1.7)
        a = rng.uniform(0, math.pi)
        w = np.array([math.cos(a), math.sin(a), 0]) * wide
        for w_ in (w, np.array([-w[1], w[0], 0])):
            heap.add([foot - w_ * 1.5, foot + w_ * 1.5, head + w_, head - w_], [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)], rng.uniform(0, 50))
    obj = heap.build("Shaft", material, tag="tag")
    obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = obj.visible_transmission = False
