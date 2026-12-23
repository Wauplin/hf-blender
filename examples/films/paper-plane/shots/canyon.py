"""Golden hour in a canyon: two walls of eroded strata around the flight, a river far below, the sun through a breach."""

import math

import craft
import numpy as np
from craft import Nodes, Rail, fbm, noise, smoothstep
from plane import Hero

AIR, SUN_AIR = "#8E84A8", "#FFC27A"


def build(ctx):
    scene = ctx.scene
    hero = Hero(ctx)
    flight = hero.flight
    points, beats = flight.path(after=1.5)
    floor = points[:, 2].min() - 27
    rail = Rail(points, step=0.5, before=70, after=420, soft=14, drift=0.16)
    s_of = lambda beat: rail.nearest(*flight.position(flight.at_beat(beat))[:2])[0][0]  # noqa: E731
    # the sun stands where the camera looks when it has swung beside the plane
    look = math.radians(flight._at(flight.look + flight.azimuth, flight.at_beat(25.6)) - 9)
    up = math.radians(9.5)
    sun = np.array([-math.sin(look) * math.cos(up), math.cos(look) * math.cos(up), math.sin(up)])
    rock = strata(floor)
    breach = s_of(25.7)
    for side in (-1, 1):
        wall(ctx, rail, side, floor, rock, breach if side == -1 else None)
    arch(rail, flight, s_of(24.3), floor, rock)
    mesas(rail, floor, rock, look)
    river(rail, floor)
    trees(ctx, rail, floor)
    birds(ctx, flight, sun)
    craft.sky(lambda n, d: _sky(n, d, sun))
    craft.light("SUN", "Sun", tuple(sun), 7.5, "#FFA868", target=(0, 0, 0), angle=1.2)
    craft.haze(AIR, 0.0034, start=12, most=0.95, sun=sun, sun_color=SUN_AIR, low=floor + 30, high=floor + 130, skip=("Paper",))
    hero.light("Key", (-1.2, 2.2, 1.8), 34, "#FFD2A0", 2.0)
    hero.light("Rim", (0.4, 1.0, -2.2), 60, "#FFB066", 1.6)
    scene.view_settings.exposure = 0.1
    scene.cycles.max_bounces, scene.cycles.diffuse_bounces = 5, 3


def _sky(n, d, sun):
    z = n.split(d)[2]
    base = n.ramp(n.math("ADD", z, 0.03), [(0.0, "#F4B98C"), (0.10, "#DDA49A"), (0.28, "#8E9CCB"), (0.9, "#34589E")], True)
    toward = n.math("MAXIMUM", n.vector("DOT_PRODUCT", d, tuple(sun)), 0.0)
    halo = n.mix(n.math("POWER", toward, 9.0), base, "#FFC98A")
    x, y, _ = n.split(d)
    flat = n.math("ADD", n.math("ABSOLUTE", z), 0.09)
    clouds = n.noise(n.join(n.math("DIVIDE", x, flat), n.math("DIVIDE", y, flat), 0.0), 0.55, 7, 0.6)
    streak = n.math("MULTIPLY", n.range(clouds, 0.5, 0.74, 0, 1, True), n.range(z, 0.03, 0.2))
    halo = n.mix(n.math("MULTIPLY", streak, 0.75), halo, "#FFD9B0")
    disc = n.range(toward, 0.99935, 0.9997, 0.0, 26.0, True)
    glow = n.math("MULTIPLY", n.math("POWER", toward, 140.0), 2.2)
    return halo, n.math("ADD", n.math("ADD", 0.72, disc), glow)


def strata(floor):
    material, tree, shader = craft.principled("Rock", "#B5562F", roughness=0.92, specular_ior_level=0.15)
    n = Nodes(tree)
    p = n.position
    x, y, z = n.split(p)
    warp = n.math("MULTIPLY", n.noise(p, 0.035, 4), 7.0)
    level = n.math("ADD", n.math("SUBTRACT", z, floor), warp)
    broad = n.noise(n.join(0.0, 0.0, level), 0.16, 1)
    fine = n.noise(n.join(n.math("MULTIPLY", x, 0.05), n.math("MULTIPLY", y, 0.05), level), 1.5, 4)
    bands = n.math("ADD", n.math("MULTIPLY", broad, 0.62), n.math("MULTIPLY", fine, 0.38))
    tone = n.ramp(bands, [(0.30, "#7C2F1C"), (0.42, "#B4532C"), (0.49, "#D27A45"), (0.54, "#EBBE8A"), (0.58, "#C2653A"), (0.70, "#8F3B24")])
    streaks = n.noise(n.vector("MULTIPLY", p, (0.8, 0.8, 0.06)), 1.0, 5)
    tone = n.mix(n.range(streaks, 0.52, 0.72, 0, 0.6), tone, "#4A2018")
    flat = n.math("ABSOLUTE", n.split(n.new("ShaderNodeNewGeometry").outputs["Normal"])[2])
    tone = n.mix(n.range(flat, 0.62, 0.9, 0, 0.75), tone, "#C98A5C")
    n.put(shader.inputs["Base Color"], tone)
    rough = n.math("ADD", n.math("MULTIPLY", n.noise(p, 1.6, 8, rough=0.62), 0.6), n.math("MULTIPLY", fine, 0.5))
    n.put(shader.inputs["Normal"], n.bump(n.math("ADD", rough, n.math("MULTIPLY", n.noise(p, 7.0, 6, rough=0.7), 0.22)), 0.85, 0.5))
    return material


def _profile(heights, rng, rise):
    """How far the wall has stepped back at each height: steep hard layers, soft slopes between them."""
    z, out, knots = 0.0, 0.0, [(0.0, 0.0)]
    while z < rise * 1.6:
        soft = rng.uniform(1.0, 2.6)
        out += soft * rng.uniform(0.7, 1.5)
        z += soft
        knots.append((z, out))
        hard = rng.uniform(2.5, 8.0)
        out += hard * rng.uniform(0.02, 0.10)
        z += hard
        knots.append((z, out))
    knots = np.array(knots)
    return np.interp(heights, knots[:, 0], knots[:, 1])


def wall(ctx, rail, side, floor, rock, breach):
    s = np.arange(4, rail.s[-1] - 4, 0.42)
    near = (s > rail.start - 40) & (s < rail.start + 260)
    s = np.concatenate([s[near], s[~near][::3]])
    s.sort()
    rise = 43 + 9 * (fbm(s * 0.02, octaves=3, seed=5 + side) - 0.5) * 2
    if breach:
        rise = rise * (1 - 0.62 * np.exp(-(((s - breach - 4) / 27) ** 2)))
    up = np.concatenate([np.linspace(0, 1, 230), 1 + np.linspace(0.004, 1, 150) ** 1.7])
    S, T = s[:, None], up[None]
    h = np.minimum(T, 1) * rise[:, None]
    base = 6.5 + 5 * fbm(s * 0.03, octaves=2, seed=21 + side)[:, None]
    back = base + _profile(h, np.random.default_rng(40 + side), 50)
    # buttresses and gullies, deeper towards the top, then the grain of the rock
    big = fbm(S * 0.045, h * 0.012, octaves=4, seed=60 + side, ridged=True)
    gully = fbm(S * 0.16, h * 0.02, octaves=4, seed=80 + side, ridged=True)
    back = back + (big - 0.45) * 13 * smoothstep(0, 14, h) + (gully - 0.45) * 4.2 * smoothstep(0, 9, h)
    ledges = noise(h * 0.9 + 3 * noise(S * 0.05, seed=3), S * 0.03, seed=90) - 0.5
    grain = fbm(S * 0.55, h * 0.8, octaves=5, seed=33 + side) - 0.5
    back = back + ledges * 1.9 + grain * 2.4
    # the plane must always have air around it
    clear = 11.0
    back = np.where(h > 14, np.maximum(back, clear + 1.2 * grain), back)
    over = np.clip(T - 1, 0, None) * 260
    back = back + over
    relief = 16 * (fbm(S * 0.012, over * 0.012, octaves=5, seed=12 + side) - 0.42) * smoothstep(0, 40, over)
    # the plateau is a flight of steps too: the same hard layers, seen from above
    step = 2.6
    part = relief / step - np.floor(relief / step)
    relief = (np.floor(relief / step) + smoothstep(0.62, 0.95, part) + 0.12 * part) * step + 0.5 * grain
    relief = relief * smoothstep(0, 6, over)
    p, _, right = rail.at(s)
    vertices = p[:, None] + right[:, None] * side * back[..., None]
    vertices[..., 2] = floor + h + relief + 0.6 * grain * smoothstep(0, 2, h)
    faces = craft.grid_faces(len(s), len(up))
    craft.mesh("Wall", vertices.reshape(-1, 3), faces if side < 0 else faces[:, ::-1], rock)
    ctx.params.setdefault("ledges", []).append((vertices, h, rise))


def arch(rail, flight, s, floor, rock):
    """A natural bridge over the flight."""
    p, along, right = rail.at(s)
    here = flight.position(flight.at_beat(24.3))
    t, a = np.linspace(-0.12, 1.12, 260), np.arange(90) * 2 * math.pi / 90
    angle = math.pi * t
    span, tall = 14.5, 8.0
    spine = p[None] + right * (np.cos(angle)[:, None] * span) + np.array([0, 0, 1]) * (np.sin(angle)[:, None] * tall)
    spine[:, 2] += here[2] - 1.5 - p[2]
    out = right * np.cos(angle)[:, None] + np.array([0, 0, 1]) * np.sin(angle)[:, None]
    thick = 2.3 + 2.2 * np.abs(np.cos(angle)) ** 2
    T, A = np.meshgrid(t * 40, a, indexing="ij")
    rough = 1 + 0.75 * (fbm(T * 0.35, np.cos(A) * 1.2, np.sin(A) * 1.2, octaves=5, seed=4) - 0.5) * 2 * 0.6
    ring = (np.cos(A)[..., None] * out[:, None] * 0.9 + np.sin(A)[..., None] * along * 1.7) * (thick[:, None] * rough)[..., None]
    vertices = spine[:, None] + ring
    craft.mesh("Arch", vertices.reshape(-1, 3), craft.grid_faces(len(t), len(a), True), rock)


def mesas(rail, floor, rock, look):
    """Silhouettes far away, where the sun is."""
    rng = np.random.default_rng(3)
    middle = rail.points[len(rail.points) // 4]
    for _ in range(26):
        turn, far = look + rng.uniform(-1.1, 1.1), rng.uniform(170, 620)
        center = middle + np.array([-math.sin(turn), math.cos(turn), 0]) * far
        radius, tall = rng.uniform(14, 46), rng.uniform(24, 62) * (0.7 + far / 900)
        a, h = np.arange(150) * 2 * math.pi / 150, np.linspace(0, 1, 60)
        H, A = np.meshgrid(h, a, indexing="ij")
        seed = int(rng.integers(1000))
        wide = 1 + 0.55 * (fbm(np.cos(A) * 1.5 + 9, np.sin(A) * 1.5, octaves=5, seed=seed, ridged=True) - 0.4)
        step = 1.9 - 0.9 * smoothstep(0, 0.55, H) - 0.12 * np.floor(H * 5) / 5 + 0.05 * noise(H * 22, seed=seed)
        r = radius * wide * step * np.where(H > 0.985, 0.02, 1)
        v = np.stack([center[0] + np.cos(A) * r, center[1] + np.sin(A) * r, floor - 6 + H * tall * (1 + 0.05 * wide)], -1)
        craft.mesh("Mesa", v.reshape(-1, 3), craft.grid_faces(60, 150, True), rock)


def river(rail, floor):
    cross = np.linspace(-17, 17, 60)
    p = rail.points[::2, None] + rail.right[::2, None] * cross[None, :, None]
    p[..., 2] = floor + 0.35
    material, tree, shader = craft.principled("River", "#16302E", roughness=0.04, specular_ior_level=0.7)
    n = Nodes(tree)
    flow = n.noise(n.position, 0.9, 5, w=n.math("MULTIPLY", n.seconds, 0.9))
    n.put(shader.inputs["Normal"], n.bump(flow, 0.35, 0.25))
    craft.mesh("River", p.reshape(-1, 3), craft.grid_faces(p.shape[0], len(cross)), material)


def trees(ctx, rail, floor):
    """Junipers on the ledges and along the rim: they give the size of everything else."""
    from hf_blender.kit import scatter

    rng = np.random.default_rng(11)
    spots = []
    for vertices, h, _ in ctx.params["ledges"]:
        dz = np.gradient(vertices[..., 2], axis=1)
        dr = np.linalg.norm(np.gradient(vertices[..., :2], axis=1), axis=-1)
        flat = (dr > 1.1 * np.abs(dz)) & (h > 1.0)
        index = np.argwhere(flat)
        index = index[rng.random(len(index)) < min(1, 9000 / len(index))]
        spots.append(vertices[index[:, 0], index[:, 1]])
    spots = np.concatenate(spots)
    keep = noise(spots[:, 0] * 0.12, spots[:, 1] * 0.12, seed=77) > 0.45
    v, f = [], []
    for k in range(7):
        ball, faces = _ball(rng, np.array([rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), rng.uniform(0.25, 0.95)]), rng.uniform(0.3, 0.5))
        f.append(faces + sum(map(len, v)))
        v.append(ball)
    material, tree, shader = craft.principled("Juniper", "#3C4A26", roughness=0.95)
    n = Nodes(tree)
    n.put(shader.inputs["Base Color"], n.ramp(n.noise(n.coordinates(), 5, 3), [(0.35, "#26331C"), (0.65, "#6B7038")]))
    bush = craft.mesh("Bush", np.concatenate(v), np.concatenate(f), material)
    scatter.instances(bush, spots[keep].tolist(), scale=(0.25, 0.95), seed=3)


def _ball(rng, center, radius):
    a, b = np.meshgrid(np.linspace(0.02, math.pi - 0.02, 10), np.arange(14) * 2 * math.pi / 14, indexing="ij")
    v = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], -1).reshape(-1, 3)
    v = v * radius * (0.72 + 0.6 * noise(*(v.T * 3.3 + 7 * rng.random()), seed=1))[:, None]
    return v + center, craft.grid_faces(10, 14, True)


def birds(ctx, flight, sun):
    """A flock crosses the sun, wings beating out of step."""
    import bpy

    rng = np.random.default_rng(5)
    material = craft.principled("Bird", "#2A1A16", roughness=0.8)[0]
    beat = flight.at_beat(25.6)
    eye = flight.camera(beat)[0]
    right = np.cross(sun, (0, 0, 1.0))
    middle = eye + sun * 62 + right * 5 + np.array([0, 0, -2.5])
    way = right * 0.95 + sun * 0.2
    way[2] = 0.08
    for i in range(15):
        row = (i + 1) // 2 * (1 if i % 2 else -1)
        start = middle - way * (2.0 * abs(row) + rng.uniform(-0.6, 0.6)) + sun * row * 2.4 + np.array([0, 0, rng.uniform(-0.8, 0.8) + 0.18 * row])
        v = np.array([(0, 0.55, 0), (0, -0.5, 0), (0.62, 0.12, 0), (0.62, -0.22, 0), (1.3, -0.12, 0), (-0.62, 0.12, 0), (-0.62, -0.22, 0), (-1.3, -0.12, 0), (0.12, -0.78, 0), (-0.12, -0.78, 0)])
        data = bpy.data.meshes.new("Bird")
        data.from_pydata((v * 0.62).tolist(), [], [(0, 1, 3, 2), (2, 3, 4), (0, 5, 6, 1), (5, 7, 6), (1, 9, 8)])
        bird = craft.link("Bird", data, material)
        bird.rotation_euler = (0.05, 0, math.atan2(-way[0], way[1]))
        frames = range(ctx.start - 28, ctx.end + 29)
        craft.bake(bird, "location", frames, [tuple(start + way * 7.5 * (f - beat) / ctx.fps) for f in frames])
        bird.shape_key_add(name="Basis")
        for name, lift in (("up", 0.62), ("down", -0.42)):
            key = bird.shape_key_add(name=name)
            span = np.abs(v[:, 0])
            key.data.foreach_set("co", ((v + np.stack([-np.sign(v[:, 0]) * span * 0.12, 0 * span, lift * span], 1)) * 0.62).astype(np.float32).ravel())
        keys, phase = data.shape_keys, rng.uniform(0, 6.28)
        wave = [math.sin(phase + 2 * math.pi * 2.7 * f / ctx.fps) for f in frames]
        keys.animation_data_create().action = bpy.data.actions.new("Beat")
        for name, sign in (("up", 1), ("down", -1)):
            curve = keys.animation_data.action.fcurve_ensure_for_datablock(keys, f'key_blocks["{name}"].value')
            curve.keyframe_points.add(len(wave))
            curve.keyframe_points.foreach_set("co", [x for f, w in zip(frames, wave) for x in (f, max(sign * w, 0))])
            curve.keyframe_points.foreach_set("interpolation", [1] * len(wave))
            curve.update()
