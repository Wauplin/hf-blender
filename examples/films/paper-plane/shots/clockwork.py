"""Inside a clock tower: wheels as large as houses against the lit dials, all in mesh, all ticking on the half beat."""

import math

import bpy
import craft
import numpy as np
from craft import Heap, Nodes, Rail, place
from plane import Hero

UP = np.array([0, 0, 1.0])


def build(ctx):
    scene, rng = ctx.scene, ctx.rng
    hero = Hero(ctx, fstop=4.0)
    flight = hero.flight
    points, _ = flight.path(after=1.0)
    rail = Rail(points, step=0.25, before=30, after=60, soft=3)
    metals = {k: metal(k, *v) for k, v in {
        "brass": ("#D9A441", 0.22), "gold": ("#F2C063", 0.16), "steel": ("#C3C8CF", 0.16),
        "copper": ("#D98A62", 0.24), "dark": ("#3B3A40", 0.3), "blued": ("#2A4FA8", 0.15)}.items()}  # fmt: skip
    ruby = craft.principled("Ruby", "#C4122F", roughness=0.05, transmission_weight=0.55, ior=1.76)[0]
    tree = ruby.node_tree.nodes["Principled BSDF"]
    tree.inputs["Emission Color"].default_value, tree.inputs["Emission Strength"].default_value = (0.8, 0.02, 0.06, 1), 0.35
    shop = Shop(ctx, flight, metals, ruby)
    walls(shop, rail, rng)
    s_of = lambda beat: rail.nearest(*flight.position(flight.at_beat(beat))[:2])[0][0]  # noqa: E731
    gateway(shop, flight, 33.7, 11.0, 5, "gold")
    balance(shop, rail, s_of(30.6), flight)
    frame(shop, rail, metals)
    near = dial(ctx, shop, flight, 29.4, 46, 21, (-3.0, 4.0))
    dial(ctx, shop, flight, 35.4, 52, 19, (5.0, 8.0))
    dust(ctx, points)
    craft.sky(studio)
    lamps(rail, flight)
    craft.haze("#3E2A1A", 0.017, start=8, most=0.93, sun=near, sun_color="#D9A05C", skip=("Paper", "Dial", "Dust"))
    hero.light("Key", (-1.0, 2.6, 1.8), 34, "#FFE6C8", 1.8)
    hero.light("Rim", (0.8, 1.4, -2.0), 110, "#FFC888", 1.6)
    scene.cycles.max_bounces, scene.cycles.glossy_bounces, scene.cycles.diffuse_bounces = 6, 5, 2
    scene.view_settings.exposure = 0.15


def studio(n, d):
    """Soft boxes that only reflections see: metal is made of what surrounds it."""
    x, y, z = n.split(d)
    band = n.math("ADD", n.math("SINE", n.math("ADD", n.math("MULTIPLY", z, 7.0), n.math("MULTIPLY", x, 2.0))), n.math("SINE", n.math("MULTIPLY", y, 5.0)))
    warm = n.ramp(n.range(z, -1, 1), [(0.0, "#1C130C"), (0.45, "#6E5238"), (0.75, "#F2D2A6"), (1.0, "#FFF6E8")])
    rays = n.new("ShaderNodeLightPath").outputs
    strength = n.range(band, 0.3, 1.3, 0.03, 0.75, True)
    return n.mix(rays["Is Camera Ray"], warm, "#3E2A1A"), n.math("ADD", n.math("MULTIPLY", strength, n.math("SUBTRACT", 1.0, rays["Is Camera Ray"])), rays["Is Camera Ray"])


def metal(name, color, roughness):
    """Turned metal: fine circles around the axis of the part, a few stains."""
    material, tree, shader = craft.principled(name.title(), color, metallic=1.0, roughness=roughness)
    n = Nodes(tree)
    where = n.coordinates()
    x, y, z = n.split(where)
    radius = n.math("SQRT", n.math("ADD", n.math("MULTIPLY", x, x), n.math("MULTIPLY", y, y)))
    lines = n.noise(n.join(radius, 0.0, 0.0), 34, 3)
    stain = n.noise(where, 1.3, 5)
    n.put(shader.inputs["Roughness"], n.math("ADD", n.range(stain, 0.3, 0.7, roughness * 0.8, roughness * 1.35), n.math("MULTIPLY", lines, 0.08)))
    n.put(shader.inputs["Normal"], n.bump(lines, 0.10, 0.02))
    dark = tuple(c * 0.72 for c in craft.rgb(color))
    n.put(shader.inputs["Base Color"], n.mix(n.range(stain, 0.55, 0.8), color, dark))
    return material


class Shop:
    """Cuts wheels, and keeps them in step."""

    MODULE = 0.105  # size of a tooth: all wheels of one plane mesh

    def __init__(self, ctx, flight, metals, ruby):
        self.ctx, self.flight, self.metals, self.ruby = ctx, flight, metals, ruby
        self.cache = {}
        self.frames = np.arange(ctx.start - 28, ctx.end + 29, 0.5)
        beats = np.array([flight.beat(f) for f in self.frames])
        part = (beats * 2) % 1
        snap = np.clip(part / 0.34, 0, 1)
        snap = 1 + 2.2 * (snap - 1) ** 3 + 1.2 * (snap - 1) ** 2  # goes a little too far, settles
        self.ticks = np.floor(beats * 2) + snap  # one per half beat

    def radius(self, teeth, module=MODULE):
        return teeth * module

    def mesh(self, teeth, thick, spokes, module):
        key = (teeth, round(thick, 3), spokes, module)
        if key in self.cache:
            return self.cache[key]
        r, heap = teeth * module, Heap()
        steps = 10
        a = np.arange(teeth * steps) * 2 * math.pi / (teeth * steps)
        phase = (np.arange(teeth * steps) % steps) / steps  # 0 = middle of a tooth
        away = np.minimum(phase, 1 - phase)
        tooth = 1 - craft.smoothstep(0.10, 0.36, away)
        outer = r - 1.15 * module + 2.15 * module * tooth
        solid = teeth < 14
        rim = min(3.2 * module + 0.05 * r, 0.3 * r)
        inner = np.full_like(outer, r - 1.15 * module - rim)
        if solid:
            inner[:] = 0.12 * r
        self._ring(heap, a, inner, outer, thick)
        if not solid:
            fine = np.arange(96) * 2 * math.pi / 96
            hub = 0.16 * r + 0.1
            self._ring(heap, fine, np.full(96, 0.05), np.full(96, hub), thick * 1.5)
            self._ring(heap, fine, np.full(96, 0.05), np.full(96, hub * 0.55), thick * 2.3)
            for k in range(spokes):
                angle = 2 * math.pi * k / spokes
                t = np.linspace(0, 1, 14)
                rr = hub * 0.8 + t * (inner[0] + 0.05 * r - hub * 0.8)
                half = 0.052 * r * (1 + 1.5 * (2 * t - 1) ** 4) * (1.15 - 0.4 * t)
                bend = angle + 0.22 * np.sin(t * math.pi) * (spokes < 7)
                way = np.stack([np.cos(bend), np.sin(bend)], 1)
                side = np.stack([-np.sin(bend), np.cos(bend)], 1)
                ring = []
                for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    q = way * rr[:, None] + side * (half * sx)[:, None]
                    ring.append(np.concatenate([q, np.full((14, 1), sz * thick * 0.33)], 1))
                heap.add(np.stack(ring, 1).reshape(-1, 3), craft.grid_faces(14, 4, True))
        obj = heap.build("Wheel")
        data = obj.data
        bpy.data.objects.remove(obj)
        self.cache[key] = data
        return data

    @staticmethod
    def _ring(heap, a, inner, outer, thick):
        c, s, h = np.cos(a), np.sin(a), thick / 2
        bevel = min(0.018, thick * 0.12)
        loops = [(inner, -h), (outer - bevel, -h), (outer, -h + bevel), (outer, h - bevel), (outer - bevel, h), (inner, h)]
        v = np.stack([np.stack([c * r, s * r, np.full_like(a, z)], 1) for r, z in loops])
        heap.add(v.reshape(-1, 3), craft.grid_faces(6, len(a), True))
        i, k = np.arange(len(a)), len(a)
        heap.add(np.concatenate([v[5], v[0]]), np.stack([i, (i + 1) % k, k + (i + 1) % k, k + i], 1))

    def wheel(self, at, axis, up, teeth, material, thick=0.24, spokes=5, phase=0.0, rate=0.0, module=MODULE, pin=True):
        """`rate`: teeth per tick, positive or negative. `phase`: angle of a tooth at tick 0."""
        data = self.mesh(teeth, thick, spokes, module)
        obj = bpy.data.objects.new("Wheel", data.copy() if data.users else data)
        bpy.context.scene.collection.objects.link(obj)
        obj.data.materials.clear()
        obj.data.materials.append(self.metals[material])
        x = np.cross(up, axis)
        x /= np.linalg.norm(x)
        base = craft.matrix3(np.stack([x, np.cross(axis, x), axis], 1))
        obj.rotation_mode = "QUATERNION"
        obj.location = at
        if rate:
            turns = []
            from mathutils import Quaternion

            for tick in self.ticks:
                q = base.to_quaternion() @ Quaternion((0, 0, 1), phase + tick * rate * 2 * math.pi / teeth)
                turns.append(-q if turns and q.dot(turns[-1]) < 0 else q)
            craft.bake(obj, "rotation_quaternion", self.frames.tolist(), turns)
        else:
            from mathutils import Quaternion

            obj.rotation_quaternion = base.to_quaternion() @ Quaternion((0, 0, 1), phase)
        if pin:
            self.pin(at, axis, teeth * module, thick)
        return obj

    def pin(self, at, axis, radius, thick):
        from hf_blender.kit import stage

        r = min(0.05 * radius + 0.05, 0.4)
        turn = craft.Vector(axis).to_track_quat("Z", "Y")
        for side in (1, -1):
            stone = stage.sphere((0, 0, 0), r, 3, "Jewel")
            stone.data.materials.append(self.ruby)
            stone.scale, stone.rotation_mode, stone.rotation_quaternion = (1, 1, 0.55), "QUATERNION", turn
            stone.location = np.asarray(at) + np.asarray(axis) * side * thick * 1.2
            collar = stage.torus((0, 0, 0), r * 1.25, r * 0.28, 48, "Collar")
            collar.data.materials.append(self.metals["gold"])
            collar.rotation_mode, collar.rotation_quaternion, collar.location = "QUATERNION", turn, stone.location

    def train(self, at, axis, up, rng, sizes, metals, thick=0.24, rate=1.0, start=None, module=MODULE):
        """Wheels that mesh, one after the other, wandering along `x`."""
        x = np.cross(up, axis)
        x /= np.linalg.norm(x)
        teeth, phase = sizes[0], rng.uniform(0, 1)
        at = np.asarray(at, float)
        self.wheel(at, axis, up, teeth, metals[0], thick, rng.choice([4, 5, 6]), phase, rate, module)
        turn = start if start is not None else rng.uniform(-0.6, 0.6)
        for k, following in enumerate(sizes[1:], 1):
            way = turn + rng.uniform(-0.85, 0.85)
            at = at + (x * math.cos(way) + up * math.sin(way)) * (teeth + following) * module
            phase = way + math.pi + math.pi / following - (phase - way) * teeth / following
            rate = -rate
            self.wheel(at, axis, up, following, metals[k % len(metals)], thick, rng.choice([4, 5, 6]), phase, rate, module)
            teeth = following
        return at


def walls(shop, rail, rng):
    """Trains of wheels in three planes beside the flight, far enough apart to read as space. The camera looks left."""
    for offset, spacing, sizes, thick, heights, module in (
        (-9.0, 21, (24, 42), 0.4, (-4.6, 5.6), 0.13), (-17.5, 30, (34, 52), 0.8, (-8.0, 10.5), 0.21),
        (-29.0, 52, (46, 60), 1.2, (-13.0, 15.0), 0.3),
    ):  # fmt: skip
        for z in heights:
            s = 6 + rng.uniform(0, spacing * 0.6)
            while s < rail.s[-1] - 6:
                p, along, right = rail.at(s)
                at = p + right * (offset + rng.uniform(-0.4, 0.4)) + UP * (z + rng.uniform(-1, 1))
                chain = [rng.randrange(*sizes), rng.randrange(10, 18), rng.randrange(*sizes)][: rng.choice([2, 3, 3])]
                shop.train(at, right, UP, rng, chain, rng.sample(["brass", "gold", "steel", "copper", "brass", "dark"], 4), thick, rng.choice([0.5, -0.5]), module=module)
                s += spacing * rng.uniform(1.0, 1.35)
    for s in np.arange(18, rail.s[-1] - 10, 11.0):  # below, lying flat
        p, along, right = rail.at(s)
        shop.wheel(p + right * rng.uniform(-6, 2) - UP * rng.uniform(5.5, 7.5), UP, along, rng.randrange(26, 48), rng.choice(["brass", "steel", "copper"]), 0.5, 6, 0.0, rng.choice([0.5, -0.5]), 0.15)
    for s in np.arange(20, rail.s[-1] - 4, 17.0):  # the right side, seen when the camera looks ahead
        p, along, right = rail.at(s)
        shop.train(p + right * rng.uniform(12, 15) + UP * rng.uniform(-4, 6), -right, UP, rng, [rng.randrange(30, 52), rng.randrange(12, 20)], ["gold", "steel", "brass"], 0.7, 0.5, module=0.2)


def gateway(shop, flight, beat, radius, spokes, metal):
    """A great wheel across the way. It turns so that a gap is there when the plane is."""
    f = flight.at_beat(beat)
    at, m = flight.position(f), flight.rotation(f)
    ahead = m[:, 1] * (1, 1, 0)
    ahead /= np.linalg.norm(ahead)
    module = 0.2
    teeth = int(radius / module)
    right = np.cross(ahead, UP)
    drop = 0.62 * radius  # the plane passes above the axle, in the middle of a gap
    tick = np.interp(f, shop.frames, shop.ticks)
    x = np.cross(UP, ahead)
    rate = 0.4
    gap = math.pi / 2 + math.pi / spokes - 0.0  # up, seen in the frame of the wheel (x, up)
    phase = gap - tick * rate * 2 * math.pi / teeth
    shop.wheel(at - UP * drop + right * 1.3, ahead, UP, teeth, metal, 0.8, spokes, phase, rate, module)
    del x


def balance(shop, rail, s, flight):
    """The heart: a gold ring that swings back and forth, and its hairspring."""
    p, along, right = rail.at(s)
    at = p + right * -6.4 + UP * 1.2
    ring = Heap()
    a = np.linspace(0, 2 * math.pi, 160, endpoint=False)
    ring.tube(np.stack([np.cos(a) * 2.5, np.sin(a) * 2.5, a * 0], 1), 0.17, 16, closed=True)
    for k in range(3):
        w = k * 2 * math.pi / 3
        ring.tube([(0, 0, 0), (math.cos(w) * 2.5, math.sin(w) * 2.5, 0)], 0.09, 10)
    for k in range(18):
        w = k * 2 * math.pi / 18 + 0.1
        ring.tube([(math.cos(w) * r, math.sin(w) * r, 0) for r in (2.5, 2.78)], 0.1, 12)
    spring = Heap()
    t = np.linspace(0.6, 11.5 * 2 * math.pi, 900)
    r = 0.22 + t / (11.5 * 2 * math.pi) * 1.45
    spring.tube(np.stack([np.cos(t) * r, np.sin(t) * r, 0.24 + 0 * t], 1), 0.022, 6)
    wheel, coil = ring.build("Balance", shop.metals["gold"], True), spring.build("Hairspring", shop.metals["blued"], True)
    x = np.cross(UP, right)
    base = craft.matrix3(np.stack([x, np.cross(right, x), right], 1)).to_quaternion()
    from mathutils import Quaternion

    swing = [1.9 * math.sin(math.pi * flight.beat(f)) for f in shop.frames]
    for obj, share in ((wheel, 1.0), (coil, 0.45)):
        obj.rotation_mode, obj.location = "QUATERNION", at
        craft.bake(obj, "rotation_quaternion", shop.frames.tolist(), [base @ Quaternion((0, 0, 1), w * share) for w in swing])
    shop.pin(at, right, 4.5, 0.4)


def frame(shop, rail, metals):
    """What holds the wheels: columns, axles, riveted beams overhead, a plate floor far below with light through it."""
    rng, s = shop.ctx.rng, rail.s
    rods, beams, rivets = Heap(), Heap(), Heap()
    for k, at in enumerate(np.arange(6, s[-1] - 2, 8.5)):
        p, along, right = rail.at(at)
        for x, r in ((-10.2, 0.28), (-18.5, 0.42), (17.5, 0.42)):
            foot = p + right * (x + rng.uniform(-0.8, 0.8)) - UP * 14
            rods.tube([foot, foot + UP * 44], r, 18)
            for z in (9.0, 21.0):
                rods.tube([foot + UP * z, foot + UP * (z + 0.7)], r * 1.7, 18)
        for z in (-3.4, 5.2, 9.0):
            rods.tube([p + right * -25 + UP * (z + rng.uniform(-1, 1)), p + right * -9 + UP * z], 0.2, 12)
        if k % 2 == 0:
            for z, x0, x1 in ((13.5, -26, 18),):
                middle = p + right * (x0 + x1) / 2 + UP * (z + rng.uniform(-1, 1.5))
                matrix = place(middle, right, along)
                for dz in (-0.7, 0.7):
                    beams.box(matrix @ _up(dz), (x1 - x0, 1.1, 0.16))
                beams.box(matrix, (x1 - x0, 0.2, 1.4))
                for x in np.arange(x0, x1, 0.8):
                    for y in (-0.4, 0.4):
                        rivets.add(*_dome(matrix, x - (x0 + x1) / 2, y, -0.79))
    rods.build("Rods", metals["steel"], True)
    beams.build("Beams", metals["dark"])
    rivets.build("Rivets", metals["brass"], True)
    material, tree, shader = craft.principled("Plate", "#3A2C20", metallic=1.0, roughness=0.42)
    n = Nodes(tree)
    along, across, _ = n.split(n.coordinates("UV"))
    grid = n.math("MAXIMUM", n.math("GREATER_THAN", n.math("FRACT", n.math("DIVIDE", along, 6)), 0.985), n.math("GREATER_THAN", n.math("FRACT", n.math("DIVIDE", across, 6)), 0.985))
    n.put(shader.inputs["Base Color"], n.mix(grid, "#4A3826", "#0C0805"))
    v = np.stack([rail.points * (1, 1, 0) + rail.right * -60 - UP * 14, rail.points * (1, 1, 0) + rail.right * 20 - UP * 14], 1).reshape(-1, 3)
    uv = np.stack([np.repeat(s, 2), np.tile([-60, 20], len(s))], 1)
    craft.mesh("Floor plate", v, craft.grid_faces(len(s), 2), material, uv=uv)


def _up(z):
    m = np.eye(4)
    m[2, 3] = z
    return m


def _dome(matrix, x, y, z, r=0.09):
    a = np.arange(8) * math.pi / 4
    v = [np.stack([x + np.cos(a) * r * k, y + np.sin(a) * r * k, a * 0 + z - h * r, a * 0 + 1]) for k, h in ((1, 0), (0.7, 0.6), (0.05, 0.85))]
    return (matrix @ np.concatenate(v, 1)).T[:, :3], craft.grid_faces(3, 8, True)


def dial(ctx, shop, flight, beat, far, size, shift):
    """One face of the tower seen from behind, lit by the day. `beat`: when the camera looks at it."""
    f = flight.at_beat(beat)
    eye, m, _ = flight.camera(f)
    look = -m[:, 2] * (1, 1, 0)
    look /= np.linalg.norm(look)
    right = np.cross(look, UP)
    at = eye + look * far + right * shift[0] + UP * shift[1]
    a = np.linspace(0, 2 * math.pi, 128, endpoint=False)
    frame = place(at, -right, UP)
    v = np.concatenate([[(0, 0, 0)], np.stack([np.cos(a), np.sin(a), a * 0], 1) * size]) @ frame[:3, :3].T + at
    material, n, out = craft.bare("Dial")
    x, y, _ = n.split(n.coordinates("UV"))
    r = n.math("SQRT", n.math("ADD", n.math("MULTIPLY", x, x), n.math("MULTIPLY", y, y)))
    cloud = n.noise(n.coordinates("UV"), 2.2, 5)
    color = n.ramp(n.math("ADD", r, n.range(cloud, 0.3, 0.7, -0.12, 0.12)), [(0.0, "#FFF3D6"), (0.6, "#FFDDA2"), (1.0, "#EFA35C")])
    out(n.emission(color, n.range(r, 0, 1, 1.7, 0.95)))
    uv = np.concatenate([[(0, 0)], np.stack([np.cos(a), np.sin(a)], 1)])
    k = np.arange(128)
    craft.mesh("Dial", v, np.stack([k * 0, k + 1, (k + 1) % 128 + 1], 1), material, uv=uv)
    marks, unit = Heap(), size / 17
    front = frame.copy()
    front[:3, 3] = at - look * 0.5
    for h in range(60):
        w = h * math.pi / 30
        way = np.array([math.sin(w), math.cos(w)])
        big = h % 5 == 0
        q = np.eye(4)
        q[:2, 0], q[:2, 1] = (way[1], -way[0]), way
        q[:2, 3] = way * (13.4 if big else 15.2) * unit
        if big:
            for x in (-0.55, 0.55) if h % 15 else (-0.9, 0.0, 0.9):
                bar = np.eye(4)
                bar[0, 3] = x * unit
                marks.box(front @ q @ bar, (0.42 * unit, 3.0 * unit, 0.3))
        else:
            marks.box(front @ q, (0.14 * unit, 0.7 * unit, 0.3))
    for radius, thick in ((11.4, 0.14), (15.9, 0.14), (17.3, 0.8)):
        ring = np.stack([np.cos(a) * radius, np.sin(a) * radius, a * 0], 1) * unit
        marks.tube(ring @ front[:3, :3].T + front[:3, 3], thick * unit, 8, closed=True)
    for k in range(8):  # the iron that holds the glass
        w = k * math.pi / 4 + math.pi / 8
        way = -right * math.cos(w) + UP * math.sin(w)
        marks.tube([at - look * 0.4 + way * 2.0 * unit, at - look * 0.4 + way * 11.4 * unit], 0.09 * unit, 6)
    black = craft.principled("Hands", "#1A100A", metallic=0.6, roughness=0.4)[0]
    marks.build("Marks", black)
    wall = Heap()  # the wall around it
    hole = np.stack([np.cos(a), np.sin(a), a * 0], 1) * 17.6 * unit
    big = np.stack([np.cos(a), np.sin(a), a * 0], 1) * 80 * unit
    v = np.concatenate([hole, big]) @ frame[:3, :3].T + at
    wall.add(v, craft.grid_faces(2, 128, True))
    wall.build("Wall", craft.principled("Stone", "#3A2A1E", roughness=0.9)[0])
    from mathutils import Quaternion

    base = craft.matrix3(frame[:3, :3]).to_quaternion()
    for length, width, tick, first in ((8.6, 0.8, 1 / 60, 0.9), (13.2, 0.5, 0.5, -0.5)):
        hand = Heap()
        hand.box(place((0, (length / 2 - 1.2) * unit, 0), (1, 0, 0), (0, 1, 0)), (width * unit, (length + 2.4) * unit, 0.2))
        obj = hand.build("Hand", black)
        obj.location = at - look * (0.9 + tick)
        obj.rotation_mode = "QUATERNION"
        craft.bake(obj, "rotation_quaternion", shop.frames.tolist(), [base @ Quaternion((0, 0, 1), first + tick * math.pi / 30 * t) for t in shop.ticks])
    craft.light("AREA", "Day", tuple(at - look * 3), 30000, "#FFD09A", tuple(eye), size=size * 1.3).visible_camera = False
    return tuple(look)


def lamps(rail, flight):
    for k, s in enumerate(np.arange(16, rail.s[-1] - 10, 15)):
        p, along, right = rail.at(s)
        craft.light("AREA", "Shaft", tuple(p + UP * 13 + right * (4 - 14 * (k % 2)) - along * 4), 2600, "#FFE0B4", tuple(p - right * 7), size=2.5)
        craft.light("AREA", "Cool", tuple(p + right * 8 + UP * 6), 700, "#BFD2FF", tuple(p - right * 9), size=6)


def dust(ctx, points):
    rng = np.random.default_rng(3)
    pick = points[rng.integers(0, len(points), 2600)] + rng.normal(0, 3.0, (2600, 3))
    size = rng.uniform(0.002, 0.007, 2600)
    corners = np.array([(1, 1, 1), (-1, -1, 1), (-1, 1, -1), (1, -1, -1)])
    v = (pick[:, None] + corners[None] * size[:, None, None]).reshape(-1, 3)
    k = np.arange(2600)[:, None] * 4
    f = np.concatenate([k + np.array(t) for t in ((0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2))])
    obj = craft.mesh("Dust", v, f, craft.glow("Dust", "#FFD9A0", 0.8))
    obj.visible_shadow = obj.visible_diffuse = False
    craft.bake(obj, "location", [ctx.start - 28, ctx.end + 28], [(0, 0, 0.3), (0.3, 0.2, -0.4)])
