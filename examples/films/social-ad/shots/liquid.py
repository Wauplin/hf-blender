"""Liquid without a simulation: thousands of points on ballistic paths, joined into one smooth skin by geometry nodes.

The paths are baked as absolute shape keys, one per frame, so every worker and every sub-frame sees the same liquid.
"""

import math

import bpy
import numpy as np
from can import FLAVOURS
from shapes import Nodes, link, material, mesh_object, rgb


def juice(ctx, flavour="yuzu", name=None, color=None):
    """Cloudy citrus: glossy, light bleeds through thin parts."""
    color = color or FLAVOURS[flavour][3]
    bounce = 0.80 if ctx.engine == "cycles" else 1.0  # a real liquid absorbs: without this, bounces wash it out
    m = material(name or f"Juice {flavour}", base_color=tuple(c * bounce for c in rgb(color)), roughness=0.04, ior=1.35)
    m.put(m.sockets["subsurface_weight"], 0.25)
    m.put(m.sockets["subsurface_radius"], (1.0, 0.6, 0.15))
    m.put(m.sockets["subsurface_scale"], 0.09)
    m.put(m.sockets["coat_weight"], 0.6)
    m.put(m.sockets["coat_roughness"], 0.02)
    m.put(m.sockets["emission_color"], rgb(color))
    m.put(m.sockets["emission_strength"], 0.05)
    return m.material


def play(obj, positions, first):
    """One shape key per frame, from the scene frame `first` on."""
    for i, coordinates in enumerate(positions):
        key = obj.shape_key_add(name=f"{i}", from_mix=False)
        key.data.foreach_set("co", np.asarray(coordinates, np.float32).ravel())
    if len(positions) > 1:
        keys = obj.data.shape_keys
        keys.use_relative = False
        times = [block.frame for block in keys.key_blocks]
        action = bpy.data.actions.new(f"{obj.name} time")
        keys.animation_data_create().action = action
        curve = action.fcurve_ensure_for_datablock(keys, "eval_time")
        curve.keyframe_points.add(2)
        curve.keyframe_points.foreach_set("co", [first, times[0], first + len(positions) - 1, times[-1]])
        curve.keyframe_points.foreach_set("interpolation", [1, 1])
        curve.update()


def skin(name, positions, radii, first, mat, voxel=0.012, blur=3, parent=None):
    """`positions`: (frames, points, 3) from the scene frame `first` on; `radii`: (points,). Returns the object."""
    count = positions.shape[1]
    data = bpy.data.meshes.new(name)
    data.vertices.add(count)
    data.vertices.foreach_set("co", positions[0].astype(np.float32).ravel())
    data.attributes.new("size", "FLOAT", "POINT").data.foreach_set("value", np.asarray(radii, np.float32))
    obj = link(bpy.data.objects.new(name, data), parent)
    play(obj, positions, first)
    group = bpy.data.node_groups.new(name, "GeometryNodeTree")
    group.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    group.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n = Nodes(group)
    start, end = n("NodeGroupInput", out=None), n("NodeGroupOutput", out=None)
    size = n("GeometryNodeInputNamedAttribute", {"Name": "size"}, out="Attribute", data_type="FLOAT")
    points = n("GeometryNodeMeshToPoints", {"Mesh": start.outputs[0], "Radius": size})
    volume = n("GeometryNodePointsToVolume", out=None)
    _menu(volume, "Resolution Mode", "Size", "resolution_mode", "VOXEL_SIZE")
    n.put(volume.inputs["Points"], points)
    n.put(volume.inputs["Voxel Size"], voxel)
    n.put(volume.inputs["Density"], 1.0)
    n.put(volume.inputs["Radius"], size)
    surface = n("GeometryNodeVolumeToMesh", out=None)
    n.put(surface.inputs["Volume"], volume.outputs[0])
    n.put(surface.inputs["Threshold"], 0.1)
    n.put(surface.inputs["Adaptivity"], 0.0)
    here = n("GeometryNodeInputPosition")
    soft = n("GeometryNodeBlurAttribute", out=None, data_type="FLOAT_VECTOR")
    n.put(next(s for s in soft.inputs if s.name == "Value" and s.enabled), here)
    n.put(soft.inputs["Iterations"], blur)
    moved = n("GeometryNodeSetPosition", {"Geometry": surface.outputs[0], "Position": next(s for s in soft.outputs if s.enabled)})
    shaded = n("GeometryNodeSetShadeSmooth", {0: moved, "Shade Smooth": True})
    painted = n("GeometryNodeSetMaterial", {"Geometry": shaded, "Material": mat})
    n.put(end.inputs[0], painted)
    obj.modifiers.new("Skin", "NODES").node_group = group
    # The mesh is new in every frame: the motion blur of Cycles would join points that have nothing in common.
    obj.cycles.use_deform_motion = False
    return obj


def _menu(node, socket, value, attribute, old):
    """Node options became menu sockets in Blender 5; either way."""
    if socket in node.inputs:
        node.inputs[socket].default_value = value
    else:
        setattr(node, attribute, old)


def ripple(theta, rng, waves, strength):
    """A smooth random function around a circle, about -strength..strength."""
    total = np.zeros_like(theta)
    for k in waves:
        total = total + np.sin(k * theta + rng.uniform(0, 6.28)) * rng.uniform(0.5, 1.0)
    return total * strength / math.sqrt(len(waves))


def respaced(strands):
    """Points at equal distances on each strand (strands, points, 3): stretched liquid must not fall into beads."""
    count = strands.shape[1]
    steps = np.linalg.norm(np.diff(strands, axis=1), axis=2) + 1e-7
    length = np.concatenate([np.zeros((len(strands), 1)), np.cumsum(steps, 1)], 1)
    even = np.linspace(0, 1, count)
    result = np.empty_like(strands)
    for i, (strand, at) in enumerate(zip(strands, length / length[:, -1:])):
        for axis in range(3):
            result[i, :, axis] = np.interp(even, at, strand[:, axis])
    return result


def crown(times, radius=0.47, up=2.55, out=0.95, gravity=5.2, emit=0.62, fingers=25, seed=1, density=1.0):
    """The crown that rises around something that falls into a pool. `times`: seconds since the impact, one per frame.

    A sheet leaves the ring at a speed that dies out during `emit` seconds. Its rim gathers into fingers of unequal
    strength, and drops leave the fingers. Returns (positions, radii) for `skin`.
    """
    rng = np.random.default_rng(seed)
    around, along = int(1500 * density), int(96 * density)
    # Fingers: bumps at irregular places, some strong, some weak.
    centers = (np.arange(fingers) + rng.uniform(-0.33, 0.33, fingers)) * 2 * math.pi / fingers
    power = rng.uniform(0.3, 1.0, fingers)
    broad = rng.uniform(0.030, 0.052, fingers)
    lean = rng.normal(0, 0.22, fingers)

    def profile(ring):
        gap = (ring[:, None] - centers[None] + math.pi) % (2 * math.pi) - math.pi
        return gap, power[None] * np.exp(-((gap / broad[None]) ** 2))

    # Strands at equal distances along the zigzag of the rim, not around the circle: steep sides need many.
    fine = np.linspace(0, 2 * math.pi, 20000)
    walk = np.concatenate([[0], np.cumsum(np.hypot(np.diff(fine), 0.55 * np.diff(profile(fine)[1].max(1))))])
    ring = np.interp(np.arange(around) / around * walk[-1], walk, fine)
    gap, bumps = profile(ring)
    finger, which = bumps.max(1), bumps.argmax(1)
    pull = -gap[np.arange(around), which] * finger  # the liquid of a finger comes from both sides
    uneven = 1 + ripple(ring, rng, (1, 2, 3, 5), 0.15) + ripple(ring, rng, (8, 13), 0.03)

    column = lambda v: np.repeat(v[:, None], along, 1)  # noqa: E731
    late = np.repeat((np.linspace(0, 1, along) ** 2.1)[None], around, 0)
    begun = late * emit
    theta, uneven2 = column(ring), column(uneven)
    tip = np.exp(-late * 13)
    speed = up * uneven2 * (1 - late) ** 0.8 * (1 + (0.36 * column(finger) - 0.04) * tip)
    away = out * (1.25 * tip**0.5 + 0.55 * (1 - late)) * (0.7 + 0.3 * uneven2) * (1 + 0.25 * column(finger) * tip)
    gather = column(pull) * tip * 1.0
    drift = column(lean[which] * finger) * tip
    place = np.linspace(0, 1, along)[None]  # along each strand, from the rim to the pool: see `respaced`
    size = 0.0115 + 0.012 * np.exp(-place * 28) + 0.012 * place + 0.010 * column(finger) * np.exp(-place * 7)
    wobble = ripple(theta, rng, (9, 14, 23), 0.03) * np.sin(late * 9 + 1)

    d_theta, d_speed, d_out, d_size = [], [], [], []
    for k, center in enumerate(centers):  # thrown by the tip of each finger, each faster than the one behind
        near = np.argmin(np.abs(ring - center % (2 * math.pi)))
        for j in range(rng.integers(2, 7)):
            d_theta.append(center + lean[k] * 0.25 + rng.normal(0, 0.04))
            d_speed.append(speed[near, 0] * (1.04 + 0.06 * j + rng.uniform(0, 0.04)))
            d_out.append(away[near, 0] * rng.uniform(0.95, 1.3))
            d_size.append(rng.uniform(0.010, 0.030) * (1.1 - 0.08 * j))
    for _ in range(int(170 * density)):  # fine spray
        d_theta.append(rng.uniform(0, 6.28))
        d_speed.append(up * rng.uniform(0.5, 1.75))
        d_out.append(out * rng.uniform(0.8, 2.6))
        d_size.append(0.006 + 0.012 * rng.power(0.5))
    d_theta, d_speed, d_out, d_size = map(np.array, (d_theta, d_speed, d_out, d_size))

    positions = []
    for t in times:
        age = np.maximum(t - begun, 0)
        r = radius + away * age + wobble * np.minimum(age * 4, 1)
        z = np.maximum(speed * age - gravity / 2 * age**2, -0.12)
        a = theta + (gather * 1.25 + drift) * np.minimum(age * 1.6, 1)
        z = np.where(t < begun, -0.12, z)
        sheet = np.stack([r * np.cos(a), r * np.sin(a), z], -1)
        sheet = respaced(sheet).reshape(-1, 3)
        fly = max(t, 0)
        r = radius + d_out * fly
        z = np.maximum(d_speed * fly - gravity / 2 * fly**2, -0.12) if t > 0 else np.full_like(r, -0.12)
        positions.append(np.concatenate([sheet, np.stack([r * np.cos(d_theta), r * np.sin(d_theta), z], -1)]))
    return np.array(positions), np.concatenate([size.ravel(), d_size])


def slow_motion(frames, fps, points):
    """Real seconds at each frame: `points` are (frame, speed), speed 1 is real time."""
    speeds = np.interp(np.arange(frames), *zip(*points))
    return np.concatenate([[0], np.cumsum(speeds)[:-1]]) / fps


def ribbon(phases, turns=1.35, radius=0.62, low=0.25, high=1.65, thick=0.055, seed=3, density=1.0):
    """A band of liquid that winds around the can and sheds drops. `phases`: how far it has flowed, one per frame."""
    rng = np.random.default_rng(seed)
    along, across = int(900 * density), 22
    s = np.repeat(np.linspace(0, 1, along)[:, None], across, 1)
    w = np.repeat(np.linspace(-1, 1, across)[None], along, 0)
    phase1, phase2, phase3 = rng.uniform(0, 6.28, 3)
    positions, size = [], None
    count = int(260 * density)
    ds, dw = rng.uniform(0, 1, count), rng.normal(0, 1, count)
    dr, dsize = rng.exponential(0.16, count), rng.uniform(0.007, 0.030, count) ** 1.0
    lift = rng.normal(0, 0.10, count)
    for p in phases:
        taper = np.sin(np.pi * np.clip(s, 0, 1)) ** 0.55
        wide = 0.15 * taper * (1 + 0.45 * np.sin(s * 21 - p * 5 + phase1) + 0.25 * np.sin(s * 47 - p * 9 + phase2))
        angle = 2 * math.pi * turns * s + p * 1.1
        r = radius + 0.10 * np.sin(s * 9 + phase3 - p * 2) + 0.05 * w * np.sin(s * 31 - p * 6) + 0.10 * np.abs(w) ** 3
        z = low + (high - low) * s + w * wide + 0.05 * np.sin(s * 13 - p * 3)
        band = np.stack([r * np.cos(angle), r * np.sin(angle), z], -1).reshape(-1, 3)
        da = 2 * math.pi * turns * ds + p * 1.1 + 0.05 * dw
        d = radius + 0.03 + dr
        dz = low + (high - low) * ds + lift + 0.10 * np.sign(lift)
        drops = np.stack([d * np.cos(da), d * np.sin(da), dz], -1)
        positions.append(np.concatenate([band, drops]))
        if size is None:
            band_size = thick * (0.30 + 0.70 * np.abs(w) ** 4 * 0.6 + 0.12) * (0.35 + 0.65 * taper)
            size = np.concatenate([band_size.ravel(), dsize])
    return np.array(positions), size


def far_glow(mat, color, near=3.0, far=14.0):
    """The pool becomes one flat colour towards the horizon, instead of a mirror of the studio."""
    n = Nodes(mat.node_tree)
    shader = next(x for x in n.tree.nodes if x.type == "BSDF_PRINCIPLED")
    output = next(x for x in n.tree.nodes if x.type == "OUTPUT_MATERIAL")
    away = n("ShaderNodeVectorMath", {0: n("ShaderNodeTexCoord", out="Object")}, out="Value", operation="LENGTH")
    flat = n("ShaderNodeEmission", {"Color": rgb(color)})
    share = n.ramp(away, near, far, smooth=True)
    if bpy.context.scene.render.engine == "CYCLES":  # seen, but it must not light the can like a second sun
        share = n.math("MULTIPLY", share, n("ShaderNodeLightPath", out="Is Camera Ray"))
    n.put(output.inputs[0], n("ShaderNodeMixShader", {0: share, 1: shader.outputs[0], 2: flat}))
    return mat


def column(phases, height=0.86, radius=0.25, seed=2):
    """A pillar of drink without its can: it wobbles, its top splashes, drops turn around it."""
    rng = np.random.default_rng(seed)
    around, along = 260, 190
    a = np.repeat(np.linspace(0, 2 * math.pi, around, endpoint=False)[:, None], along, 1)
    s = np.repeat(np.linspace(0, 1, along)[None], around, 0)
    crest = 0.10 + 0.13 * np.clip(np.cos(a * 5 + 1 + 0.6 * np.sin(a * 2)), 0, 1) ** 1.5 + 0.05 * np.cos(a * 3)
    count = 130
    da, dz, dr = rng.uniform(0, 6.28, count), rng.uniform(-0.05, 1.25, count) * height, 0.33 + rng.exponential(0.09, count)
    out = []
    for p in phases:
        r = radius * (1 + 0.10 * np.sin(s * 7 - p * 3 + a) + 0.07 * np.sin(s * 12 + 2 * a + p * 4) + 0.05 * np.sin(3 * a - s * 5 + p * 2))
        r = r * np.clip(s / 0.10, 0.02, 1) ** 0.5 * (1 + 0.45 * np.clip((s - 0.82) / 0.18, 0, 1) ** 2)
        z = height * s + np.clip((s - 0.72) / 0.28, 0, 1) ** 1.5 * crest
        shell = np.stack([r * np.cos(a + 0.5 * s), r * np.sin(a + 0.5 * s), z], -1).reshape(-1, 3)
        turn = da + p * (0.5 + 0.4 * np.sin(da * 3))
        drops = np.stack([dr * np.cos(turn), dr * np.sin(turn), dz + 0.03 * np.sin(p * 3 + da)], -1)
        out.append(np.concatenate([shell, drops]))
    size = np.concatenate([np.full(around * along, 0.017), 0.006 + 0.020 * rng.power(0.5, count)])
    return np.array(out), size


def pool(ctx, mat, times, radius=0.5, size=60.0):
    """The surface of the pool, with rings that run away from the impact. A dense centre, a cheap outside."""
    rings, sides = 260, 200
    r = np.concatenate([np.linspace(0.0, 7.0, rings - 12) , np.geomspace(7.5, size, 12)])
    a = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    x, y = np.outer(r, np.cos(a)), np.outer(r, np.sin(a))
    rng = np.random.default_rng(5)
    chop = ripple(x * 2.1 + 0.4 * y, rng, (1, 2, 3), 0.006) + ripple(y * 2.6 - 0.5 * x, rng, (1, 2, 3), 0.006)
    keys = []
    for t in times:
        front = radius + 1.5 * max(t, 0) + 0.05
        wave = 0.075 * np.sin((r - front) * 9.0) * np.exp(-np.abs(r - front + 0.5) * 1.5) * min(max(t, 0) * 6, 1)
        z = wave[:, None] + chop * np.exp(-r / 9)[:, None]
        keys.append(np.stack([x, y, z], -1).reshape(-1, 3))
    i, j = np.meshgrid(np.arange(rings - 1), np.arange(sides), indexing="ij")
    p, q = (i * sides + j).ravel(), (i * sides + (j + 1) % sides).ravel()
    obj = mesh_object("Pool", keys[0], np.stack([p, p + sides, q + sides, q], 1), mat)
    play(obj, keys, ctx.start)
    return obj
