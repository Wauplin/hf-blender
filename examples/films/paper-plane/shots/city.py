"""Neon rain. A narrow street at night, wet asphalt, signs in an alphabet that does not exist, and a gate of light."""

import math

import bpy
import craft
import numpy as np
from craft import Heap, Nodes, Rail, place
from plane import Hero

UP = np.array([0, 0, 1.0])
NEON = ["#FF2E63", "#FF7A2F", "#1FE0E8", "#7A5CFF", "#FF4FD0", "#FFC24A", "#35F2A0", "#3E8BFF"]
CELL = (1.35, 2.35)  # one window: width, height of a floor


def build(ctx):
    scene, rng = ctx.scene, ctx.rng
    hero = Hero(ctx, fstop=3.2)
    flight = hero.flight
    points, _ = flight.path(after=1.0)
    ground = points[:, 2].min() - 3.3
    rail = Rail(points, before=50, after=230, soft=9, drift=-0.12)
    facade, dark, metal = facades(), concrete(), steel()
    towers(ctx, rail, ground, facade, dark)
    street(rail, ground)
    signs(ctx, rail, ground, metal)
    overhead(ctx, rail, ground, metal)
    cars(ctx, rail, ground)
    gate(ctx, hero, metal)
    rain(ctx, rail, ground)
    craft.sky(lambda n, d: (
        n.ramp(n.math("ADD", n.split(d)[2], 0.02), [(0.0, "#5A3A86"), (0.18, "#2A2560"), (0.7, "#0A0B1E")]), 0.5))  # fmt: skip
    craft.haze("#33256A", 0.0085, start=9, most=0.96, low=ground + 6, high=ground + 75, skip=("Paper", "Rain"))
    hero.light("Rim", (1.6, 1.2, -1.9), 48, "#FF8CC8", 1.4)
    hero.light("Rim left", (-2.2, 0.7, -1.2), 90, "#35D8FF", 1.4)
    hero.light("Key", (-1.4, 2.4, 1.6), 78, "#FFF0DE", 2.2)
    scene.view_settings.exposure = 0.35
    scene.cycles.max_bounces, scene.cycles.diffuse_bounces = 5, 2


# --- buildings


def facades():
    """Windows from one node tree: which are lit, their colour and what hangs in them come from the number of the cell."""
    material, tree, shader = craft.principled("Facade", "#10121C", roughness=0.35)
    n = Nodes(tree)
    uv = n.coordinates("UV")
    u, v, _ = n.split(uv)
    seed = n.attribute("seed")[2]
    column, row = n.math("DIVIDE", u, CELL[0]), n.math("DIVIDE", v, CELL[1])
    cu, cv = n.math("FLOOR", column), n.math("FLOOR", row)
    fu, fv = n.math("SUBTRACT", column, cu), n.math("SUBTRACT", row, cv)

    def dice(shift):
        node = n.new("ShaderNodeTexWhiteNoise", noise_dimensions="4D")
        n.put(node.inputs["Vector"], n.join(cu, cv, shift))
        n.put(node.inputs["W"], seed)
        return node.outputs["Value"]

    def inside(x, a, b):
        return n.math("MULTIPLY", n.math("GREATER_THAN", x, a), n.math("LESS_THAN", x, b))

    glass = n.math("MULTIPLY", inside(fu, 0.13, 0.87), inside(fv, 0.24, 0.86))
    bar = n.math("GREATER_THAN", n.math("ABSOLUTE", n.math("SUBTRACT", fu, 0.5)), 0.018)
    glass = n.math("MULTIPLY", glass, bar)
    lit = n.math("GREATER_THAN", dice(1.0), 0.60)
    tone = n.ramp(dice(2.0), [(0.0, "#FFB765"), (0.45, "#FFD9A0"), (0.7, "#BFE3FF"), (0.86, "#FF6FA8"), (1.0, "#5FE6E0")])
    blind = n.math("GREATER_THAN", fv, n.math("ADD", 0.3, n.math("MULTIPLY", dice(3.0), 0.9)))
    slats = n.math("GREATER_THAN", n.math("FRACT", n.math("MULTIPLY", fv, 16.0)), 0.45)
    shade = n.math("SUBTRACT", 1.0, n.math("MULTIPLY", blind, n.math("MULTIPLY", slats, 0.75)))
    room = n.noise(n.vector("SCALE", uv, 1.7), 1.0, 2)
    power = n.math("MULTIPLY", n.math("MULTIPLY", n.math("MULTIPLY", glass, lit), shade), n.range(room, 0.3, 0.7, 0.35, 1.2))
    power = n.math("MULTIPLY", power, n.range(dice(4.0), 0, 1, 0.5, 3.2))
    n.put(shader.inputs["Emission Color"], tone)
    n.put(shader.inputs["Emission Strength"], power)
    grime = n.noise(n.vector("MULTIPLY", uv, (0.6, 0.12, 1)), 1.0, 5)
    wall = n.ramp(grime, [(0.3, "#0D0F18"), (0.7, "#2A2B3B")])
    n.put(shader.inputs["Base Color"], n.mix(glass, wall, "#05060A"))
    n.put(shader.inputs["Roughness"], n.mix(glass, n.range(grime, 0.3, 0.7, 0.25, 0.6), (0.05, 0.05, 0.05)))
    n.put(shader.inputs["Normal"], n.bump(n.math("SUBTRACT", 1.0, glass), 0.6, 0.12))
    return material


def concrete():
    material, tree, shader = craft.principled("Trim", "#191A26", roughness=0.45)
    n = Nodes(tree)
    n.put(shader.inputs["Roughness"], n.range(n.noise(n.position, 0.7, 4), 0.3, 0.7, 0.2, 0.6))
    return material


def steel():
    return craft.principled("Rig", "#22232E", metallic=0.9, roughness=0.35)[0]


def towers(ctx, rail, ground, facade, dark):
    rng = ctx.rng
    walls, trims = Heap(), Heap()
    for side in (-1, 1):
        s = 0.0
        while s < rail.s[-1] - 12:
            wide = rng.uniform(7, 13)
            deep, tall = rng.uniform(10, 16), rng.choice([16, 22, 28, 36, 50, 64]) * rng.uniform(0.85, 1.15)
            p, along, right = rail.at(s + wide / 2)
            face = p + right * side * (8.6 + rng.uniform(-0.9, 1.1)) + UP * (ground - p[2])
            _tower(walls, trims, face, along * side, right * side, wide, deep, tall, rng)
            if rng.random() < 0.8:  # a second row, higher
                back = face + right * side * (deep + 2)
                _tower(walls, trims, back, along * side, right * side, wide * 1.3, 14, tall * rng.uniform(1.4, 2.2), rng)
            s += wide + rng.choice([0.25, 0.25, 0.4, 2.4])
    walls.build("Towers", facade, tag="seed")
    trims.build("Trims", dark)


def _tower(walls, trims, face, along, out, wide, deep, tall, rng):
    a, b = face - along * wide / 2, face + along * wide / 2
    seed = rng.random() * 100
    ring = [a, b, b + out * deep, a + out * deep]
    u = rng.randrange(40) * CELL[0]
    for i in range(4):
        p, q = ring[i], ring[(i + 1) % 4]
        length = np.linalg.norm(q - p)
        uv = [(u, 0), (u + length, 0), (u + length, tall), (u, tall)]
        walls.add([p, q, q + UP * tall, p + UP * tall], [(0, 1, 2, 3)], uv, seed)
        u += round(length / CELL[0] + 3) * CELL[0]
    top = place(face + out * deep / 2 + UP * (tall + 0.3), along, out)
    trims.box(top, (wide + 0.5, deep + 0.5, 0.7))
    trims.box(top @ _shift(rng.uniform(-2, 2), 0, 1.6), (2.6, 2.6, 2.8))
    for z in np.arange(4.1, tall, CELL[1] * rng.choice([1, 2, 3])):  # ledges, balconies, boxes of air conditioning
        trims.box(place(face - out * 0.12 + UP * z, along, out), (wide, 0.5, 0.16))
    for _ in range(int(tall / 5)):
        x, z = rng.uniform(-wide / 2 + 0.8, wide / 2 - 0.8), rng.randrange(1, max(int(tall / CELL[1]), 2)) * CELL[1] + 1.0
        trims.box(place(face + along * x - out * 0.35 + UP * z, along, out), (0.95, 0.6, 0.7))
    for x in (-wide / 2 + 0.2, wide / 2 - 0.2):
        trims.box(place(face + along * x - out * 0.1 + UP * tall / 2, along, out), (0.35, 0.4, tall))


def _shift(x, y, z):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


# --- the street


def street(rail, ground):
    cross = np.linspace(-9.5, 9.5, 39)
    p = rail.points[:, None] + rail.right[:, None] * cross[None, :, None]
    height = np.where(np.abs(cross) > 6.2, 0.16, 0.0) - 0.012 * np.abs(cross) ** 1.2 * (np.abs(cross) <= 6.2)
    p[..., 2] = ground + height
    uv = np.stack(np.broadcast_arrays(rail.s[:, None], cross[None]), -1)
    faces = craft.grid_faces(len(rail.s), len(cross))
    material, tree, shader = craft.principled("Asphalt", "#0A0B10", roughness=0.3, specular_ior_level=0.7)
    n = Nodes(tree)
    position, coordinates = n.position, n.coordinates("UV")
    along, beside, _ = n.split(coordinates)
    pools = n.range(n.noise(position, 0.33, 4), 0.46, 0.56, 0.0, 1.0, True)  # 1 = standing water
    grit = n.noise(position, 26, 3)
    side = n.math("ABSOLUTE", beside)
    dash = n.math("MULTIPLY", n.math("LESS_THAN", side, 0.1), n.math("LESS_THAN", n.math("FRACT", n.math("DIVIDE", along, 5.0)), 0.5))
    edge = n.math("LESS_THAN", n.math("ABSOLUTE", n.math("SUBTRACT", side, 5.6)), 0.07)
    zebra = n.math("MULTIPLY", n.math("LESS_THAN", n.math("FRACT", n.math("DIVIDE", along, 46.0)), 0.085), n.math("LESS_THAN", n.math("FRACT", n.math("DIVIDE", beside, 1.3)), 0.5))
    zebra = n.math("MULTIPLY", zebra, n.math("LESS_THAN", side, 5.2))
    paint = n.math("MULTIPLY", n.math("MAXIMUM", n.math("MAXIMUM", dash, edge), zebra), n.range(grit, 0.35, 0.55))
    n.put(shader.inputs["Base Color"], n.mix(paint, n.ramp(grit, [(0.3, "#08090D"), (0.7, "#171821")]), "#8F8E92"))
    n.put(shader.inputs["Roughness"], n.math("SUBTRACT", n.range(grit, 0.3, 0.7, 0.17, 0.34), n.math("MULTIPLY", pools, 0.2), clamp=True))
    ripples = n.noise(position, 5.0, 2, w=n.math("MULTIPLY", n.seconds, 5.0))
    height = n.math("ADD", n.math("MULTIPLY", grit, n.math("SUBTRACT", 1.0, pools)), n.math("MULTIPLY", ripples, n.math("MULTIPLY", pools, 0.55)))
    n.put(shader.inputs["Normal"], n.bump(height, 0.3, 0.03))
    n.put(shader.inputs["Coat Weight"], pools)
    shader.inputs["Coat Roughness"].default_value = 0.02
    craft.mesh("Street", p.reshape(-1, 3), faces, material, uv=uv.reshape(-1, 2))


# --- signs


def _glyph(rng):
    """Strokes of an invented letter in a unit square: a few lines on a grid, one of them bent."""
    strokes, xs, ys = [], (0.1, 0.5, 0.9), (0.08, 0.36, 0.64, 0.92)
    for _ in range(rng.choice([3, 4, 4, 5])):
        kind = rng.random()
        if kind < 0.42:
            y = rng.choice(ys)
            strokes.append([(xs[0], y), (xs[2], y)])
        elif kind < 0.74:
            x = rng.choice(xs)
            a, b = sorted(rng.sample(range(4), 2))
            strokes.append([(x, ys[a]), (x, ys[b])])
        elif kind < 0.9:
            y, z = rng.sample(ys, 2)
            strokes.append([(rng.choice(xs[:2]), y), (rng.choice(xs[1:]), y), (xs[rng.randrange(3)], z)])
        else:
            c, r = (0.5, rng.choice(ys[1:3])), 0.3
            strokes.append([(c[0] + r * math.cos(a), c[1] + r * math.sin(a)) for a in np.linspace(0, 6.28, 14)])
    return strokes


def signs(ctx, rail, ground, metal):
    rng = ctx.rng
    tubes = {c: Heap() for c in NEON}
    panels = {c: Heap() for c in NEON}
    frames = Heap()
    s = 12.0
    while s < rail.s[-1] - 40:
        for side in (-1, 1):
            p, along, right = rail.at(s + rng.uniform(-2, 2))
            out = right * side
            color = rng.choice(NEON)
            z = ground + rng.uniform(4.8, 15)
            if rng.random() < 0.72:  # a blade that stands out of the wall, read while flying along
                size, count = rng.uniform(1.5, 2.5), rng.choice([2, 3, 3, 4])
                middle = p + out * (7.7 - size / 2) + UP * (z - p[2] + size * count / 2)
                board = place(middle, out * -side, UP)  # x across the street, y up, z along
                frames.box(board, (size + 0.3, size * count + 0.3, 0.34))
                full = rng.random() < 0.3
                if full:
                    panels[color].box(board, (size + 0.1, size * count + 0.1, 0.4))
                for k in range(count):
                    for stroke in _glyph(rng):
                        for face in (-1, 1):
                            q = [((x - 0.5) * size * 0.84, (y - 0.5 + k - (count - 1) / 2) * size * 0.9, face * 0.26) for x, y in stroke]
                            q = np.array(q) @ board[:3, :3].T + board[:3, 3]
                            heap = frames if full else tubes[color]
                            heap.tube(_dense(q), 0.055 if not full else 0.07, 6)
            else:  # a wide one on the wall
                size, count = rng.uniform(1.2, 2.0), rng.choice([4, 5, 6])
                board = place(p + out * 7.8 + UP * (z - p[2]), along * side, UP)
                frames.box(board, (size * count + 0.4, size + 0.5, 0.2))
                for k in range(count):
                    for stroke in _glyph(rng):
                        q = [((x - 0.5 + k - (count - 1) / 2) * size * 0.9, (y - 0.5) * size * 0.85, 0.2) for x, y in stroke]
                        q = np.array(q) @ board[:3, :3].T + board[:3, 3]
                        tubes[color].tube(_dense(q), 0.055, 6)
            # lit shop front below
            shop = place(p + out * 8.0 + UP * (ground + 1.75 - p[2]), along * side, UP)
            panels[rng.choice(["#FFC24A", "#FFC24A", "#1FE0E8", "#FF7A2F", "#FF4FD0"])].box(shop, (rng.uniform(3, 6), 2.5, 0.1))
            for k in range(-3, 4):
                frames.box(shop @ _shift(k * 1.1, 0, -0.1), (0.12, 2.9, 0.3))
        s += rng.uniform(5.0, 8.5)
    for color in NEON:
        core = craft.rgb(color)
        hot = tuple(0.18 + 0.82 * c for c in core)
        tubes[color].build("Tubes", craft.glow("Neon", hot, 16), smooth=True)
        panels[color].build("Panels", shopfront(color))
    frames.build("Sign frames", metal)


def shopfront(color):
    """Lit glass with things behind it: shelves, bottles, somebody's back."""
    material, n, out = craft.bare("Panel")
    p = n.position
    x, y, z = n.split(p)
    along = n.math("ADD", x, y)
    shelf = n.math("GREATER_THAN", n.math("FRACT", n.math("MULTIPLY", z, 1.25)), 0.12)
    cell = n.new("ShaderNodeTexWhiteNoise", noise_dimensions="2D")
    n.put(cell.inputs["Vector"], n.join(n.math("FLOOR", n.math("MULTIPLY", along, 4.5)), n.math("FLOOR", n.math("MULTIPLY", z, 1.25)), 0.0))
    tall = n.math("GREATER_THAN", n.math("FRACT", n.math("MULTIPLY", z, 1.25)), n.math("MULTIPLY", cell.outputs["Value"], 0.95))
    soft = n.range(n.noise(p, 0.45, 3), 0.3, 0.7, 0.35, 1.5)
    power = n.math("MULTIPLY", n.math("MULTIPLY", soft, n.math("ADD", 0.22, n.math("MULTIPLY", tall, 0.78))), n.math("ADD", 0.15, n.math("MULTIPLY", shelf, 0.85)))
    out(n.emission(n.mix(n.math("MULTIPLY", soft, 0.3), color, "#FFF3DC"), n.math("MULTIPLY", power, 2.6)))
    return material


def _dense(points):
    points = np.asarray(points, float)
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        out += [a + (b - a) * 0.04, a + (b - a) * 0.96, b]
    return np.array(out[:-1] + [points[-1]])


def overhead(ctx, rail, ground, metal):
    rng, wires, lamps = ctx.rng, Heap(), Heap()
    for s in np.arange(20, rail.s[-1] - 40, 5.5):
        p, along, right = rail.at(s + rng.uniform(-2, 2))
        way = p[2]
        p[2] = ground + rng.uniform(9.5, 17)
        if -1.5 < p[2] - way < 4.2:  # never across the lens
            p[2] = way + 4.2
        t = np.linspace(-1, 1, 24)[:, None]
        sag, lean = rng.uniform(0.6, 1.8), rng.uniform(-4, 4)
        line = p + right * t * 8.8 + along * t * lean - UP * sag * (1 - t**2)
        wires.tube(line, 0.035, 5)
        if rng.random() < 0.35:
            for q in line[3:-3:3]:
                ball = craft_ball(q - UP * 0.34, 0.27)
                lamps.add(*ball)
    wires.build("Wires", metal, smooth=True)
    lamps.build("Lanterns", craft.glow("Lantern", "#FF8A3C", 7), smooth=True)


def craft_ball(center, radius, rows=9, columns=12):
    a, b = np.meshgrid(np.linspace(0.02, math.pi - 0.02, rows), np.arange(columns) * 2 * math.pi / columns, indexing="ij")
    v = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], -1).reshape(-1, 3) * radius + center
    return v, craft.grid_faces(rows, columns, True)


# --- traffic


def cars(ctx, rail, ground):
    rng = ctx.rng
    paint = craft.principled("Car paint", "#0C0E16", roughness=0.18, coat_weight=1.0)[0]
    red, white = craft.glow("Tail light", "#FF1A2A", 22), craft.glow("Head light", "#FFF0D8", 30)
    body = _car()
    for side in (-1, 1):
        s = rng.uniform(5, 14)
        while s < rail.s[-1] - 60:
            shell = craft.mesh("Car", *body, paint)
            shell.modifiers.new("Round", "SUBSURF").render_levels = 2
            lights = [(red, -2.12, 0.62, (0.5, 0.05, 0.12)), (white, 2.13, 0.55, (0.34, 0.05, 0.16))]
            parts = [shell]
            for material, y, z, size in lights:
                heap = Heap()
                for x in (-0.62, 0.62):
                    heap.box(place((x, y, z), (1, 0, 0), (0, 1, 0)), size)
                parts.append(heap.build("Light", material))
            speed = rng.uniform(4, 8) * (1 if side == 1 else -1)
            if rng.random() < 0.45:
                speed, lane = 0.0, 5.0
            else:
                lane = 2.7
            keys = []
            for f in (ctx.start - 30, ctx.start, ctx.end, ctx.end + 30):
                keys.append(s + speed * (f - ctx.start) / ctx.fps)
            frames = range(ctx.start - 28, ctx.end + 29, 2)
            path = [rail.at(np.clip(s + speed * (f - ctx.start) / ctx.fps, 1, rail.s[-1] - 2)) for f in frames]
            where = [tuple(p + r * lane * side + UP * (ground + 0.05 - p[2])) for p, _, r in path]
            turn = [(math.atan2(-a[0], a[1]) + (0 if side == 1 else math.pi),) for _, a, _ in path]
            turn = [(float(x),) for x in np.unwrap([t[0] for t in turn])]
            root = craft.link("Car root", None)
            for part in parts:
                part.parent = root
            craft.bake(root, "location", frames, where)
            craft.bake(root, "rotation_euler", frames, [(0.0, 0.0, t[0]) for t in turn])
            s += rng.uniform(9, 22)


def _car():
    """A low box model, rounded by subdivision: outline from the side, tucked in at the top."""
    side = [(-2.1, 0.3), (-2.15, 0.75), (-1.7, 0.92), (-1.15, 1.35), (0.35, 1.38), (1.15, 0.9), (2.05, 0.74), (2.12, 0.3)]
    v, f = [], []
    for y, z in side:
        half = 0.9 if z < 1 else 0.68
        v += [(-half, y, z), (-half * 0.5, y, z + 0.02), (half * 0.5, y, z + 0.02), (half, y, z)]
    for i in range(len(side)):
        j = (i + 1) % len(side)
        for k in range(3):
            f.append((i * 4 + k, i * 4 + k + 1, j * 4 + k + 1, j * 4 + k))
    for k in (0, 3):  # flanks
        ring = [i * 4 + k for i in range(8)]
        for a, b, c, d in ((0, 1, 6, 7), (1, 2, 5, 6), (2, 3, 4, 5)):
            face = [ring[a], ring[b], ring[c], ring[d]]
            f.append(tuple(face if k == 0 else face[::-1]))
    return v, f


# --- the gate to the next world, and the rain


def gate(ctx, hero, metal):
    """Three rings of light around the flight; the camera goes through them on the last beat."""
    flight = hero.flight
    for beat, radius, color, power in ((18.9, 4.3, "#7A5CFF", 9), (19.35, 3.9, "#FF4FD0", 12), (19.8, 3.4, "#FFB45A", 26)):
        f = flight.at_beat(beat)
        center, m = flight.position(f), flight.rotation(f)
        ahead = m[:, 1] * (1, 1, 0.3)
        ahead /= np.linalg.norm(ahead)
        right = np.cross(ahead, UP)
        right /= np.linalg.norm(right)
        up = np.cross(right, ahead)
        a = np.linspace(0, 2 * math.pi, 120, endpoint=False)[:, None]
        circle = lambda r, d=0.0: center + ahead * d + r * (np.cos(a) * right + np.sin(a) * up)  # noqa: E731
        tube, frame = Heap(), Heap()
        for r, d in ((radius, 0), (radius + 0.28, 0.1)):
            tube.tube(circle(r, d), 0.07, 10, closed=True)
        frame.tube(circle(radius + 0.55, 0.15), 0.24, 10, closed=True)
        for k in range(4):
            angle = math.pi / 4 + k * math.pi / 2
            way = math.cos(angle) * right + math.sin(angle) * up
            frame.tube([center + way * (radius + 0.6), center + way * (radius + 12)], 0.09, 6)
        hot = tuple(0.12 + 0.88 * c for c in craft.rgb(color))
        tube.build("Gate", craft.glow("Neon", hot, power), smooth=True)
        frame.build("Gate frame", metal, smooth=True)


def rain(ctx, rail, ground):
    rng = np.random.default_rng(7)
    count, fall = 42000, 24.0
    seconds = (ctx.end + 28 - ctx.start + 28) / ctx.fps
    s = rng.uniform(20, rail.start + 190, count)
    p, along, right = rail.at(s)
    tall = 26 + fall * seconds
    base = p + right * rng.uniform(-8, 8, count)[:, None]
    base[:, 2] = ground + rng.uniform(0, tall, count)
    length, thick = rng.uniform(0.25, 0.6, count), rng.uniform(0.006, 0.013, count)
    v, f = [], []
    corners = np.array([(1, 0), (-0.5, 0.87), (-0.5, -0.87)])
    ring = np.stack([base + np.concatenate([np.outer(thick, c), np.zeros((count, 1))], 1) for c in corners], 1)
    top = base + np.stack([length * 0.05, length * 0, length], 1)
    low = base - np.stack([length * 0.02, length * 0, length * 0.3], 1)
    v = np.concatenate([ring, top[:, None], low[:, None]], 1).reshape(-1, 3)
    k = np.arange(count)[:, None] * 5
    f = np.concatenate([k + np.array(t) for t in ((0, 1, 3), (1, 2, 3), (2, 0, 3), (1, 0, 4), (2, 1, 4), (0, 2, 4))])
    material, n, out = craft.bare("Rain")
    clear = n.new("ShaderNodeBsdfTransparent").outputs[0]
    gloss = n.new("ShaderNodeBsdfGlossy")
    gloss.inputs["Roughness"].default_value = 0.25
    out(n.mix_shader(0.42, clear, n.mix_shader(0.22, gloss.outputs[0], n.emission("#9FB4FF", 1.0))))
    obj = craft.mesh("Rain", v, f, material)
    obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
    first, last = ctx.start - 28, ctx.end + 28
    craft.bake(obj, "location", [first, last], [(0, 0, 0), (0, 0, -fall * seconds)])
    bpy.context.view_layer.update()
