"""Simple people, in one smooth skin per material: soft shapes melted together (signed distances), turned into a mesh by OpenVDB.

figure.seated(), figure.child(), figure.passer_by(rng): lists of objects around the origin, in metres. Plain on purpose: a height and a place, nobody.
"""

import math

import bpy
import numpy as np
import openvdb
from mathutils import Vector

from hf_scene import kit

# ---- shapes: functions of a grid of points (..., 3) that give the distance to a surface, negative inside


def limb(a, b, ra, rb):
    """From a to b, thick at one end and thin at the other."""
    a, b = np.array(a, float), np.array(b, float)

    def distance(p):
        along = np.clip(((p - a) @ (b - a)) / max((b - a) @ (b - a), 1e-9), 0, 1)
        return np.linalg.norm(p - a - along[..., None] * (b - a), axis=-1) - (ra + (rb - ra) * along)

    return distance


def ball(centre, radii, lean=0.0):
    """An ellipsoid. `lean` turns it around Y, in radians."""
    centre, radii = np.array(centre, float), np.array(radii, float)
    c, s = math.cos(lean), math.sin(lean)

    def distance(p):
        q = p - centre
        if lean:
            q = np.stack([c * q[..., 0] - s * q[..., 2], q[..., 1], s * q[..., 0] + c * q[..., 2]], -1)
        k0, k1 = np.linalg.norm(q / radii, axis=-1), np.linalg.norm(q / radii**2, axis=-1)
        return k0 * (k0 - 1) / np.maximum(k1, 1e-9)

    return distance


def melt(*shapes, soft=0.03):
    def distance(p):
        result = shapes[0](p)
        for shape in shapes[1:]:
            other = shape(p)
            h = np.clip(0.5 + 0.5 * (other - result) / soft, 0, 1)
            result = other + (result - other) * h - soft * h * (1 - h)
        return result

    return distance


def cut(shape, other, soft=0.01):
    """The shape without the other one."""

    def distance(p):
        a, b = shape(p), -other(p)
        h = np.clip(0.5 - 0.5 * (b - a) / soft, 0, 1)
        return b + (a - b) * h + soft * h * (1 - h)

    return distance


def grow(shape, by):
    return lambda p: shape(p) - by


def below(z, tilt=0.0):
    """All that is under a plane at height z, which rises by `tilt` towards +X."""
    return lambda p: p[..., 2] - z - tilt * p[..., 0]


def mesh(name, shape, low, high, step, material):
    axes = [np.arange(a - 2 * step, b + 3 * step, step) for a, b in zip(low, high)]
    grid = openvdb.FloatGrid(4 * step)
    field = shape(np.stack(np.meshgrid(*axes, indexing="ij"), -1)).clip(-4 * step, 4 * step).astype(np.float32)
    grid.copyFromArray(field)
    points, quads = grid.convertToQuads(isovalue=0.0)
    data = bpy.data.meshes.new(name)
    data.from_pydata((points * step + [axis[0] for axis in axes]).tolist(), [], quads[:, ::-1].tolist())
    data.shade_smooth()
    data.materials.append(material)
    return data


def place(data):
    obj = bpy.data.objects.new(data.name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def cloth(color, name="Cloth"):
    """Knitted wool: only a fine grain, no pattern that a limb would stretch."""
    material = kit.material.plastic(color, roughness=0.85, name=name)
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Sheen Weight"].default_value, shader.inputs["Sheen Roughness"].default_value = 0.35, 0.5
    shader.inputs["Specular IOR Level"].default_value = 0.25
    for node in material.node_tree.nodes:
        if node.type == "TEX_NOISE":
            node.inputs["Scale"].default_value = 420
        if node.type == "BUMP":
            node.inputs["Strength"].default_value, node.inputs["Distance"].default_value = 0.10, 0.002
    return material


def skin(color):
    material = kit.material.plastic(color, roughness=0.5, name="Skin")
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Subsurface Weight"].default_value = 0.12
    shader.inputs["Subsurface Radius"].default_value, shader.inputs["Subsurface Scale"].default_value = (1.0, 0.4, 0.25), 0.012
    for node in material.node_tree.nodes:
        if node.type == "BUMP":
            node.inputs["Strength"].default_value = 0.0
    return material


def head(at, tone, hair, step=0.0028):
    """Looks to +X. `at`: the middle between the eyes, at the front of the face. A drawn face, not a portrait: eyes, a nose, a smile."""
    skull = melt(ball((-0.092, 0, 0.026), (0.097, 0.078, 0.094)), ball((-0.070, 0, -0.040), (0.068, 0.064, 0.072)), soft=0.05)
    face = melt(skull, limb((-0.004, 0, -0.012), (0.011, 0, -0.034), 0.006, 0.0105), soft=0.02)  # nose
    for side in (-1, 1):
        face = melt(face, ball((-0.034, side * 0.030, -0.038), (0.030, 0.024, 0.022)), soft=0.03)  # cheeks
        face = melt(face, ball((-0.096, side * 0.079, -0.014), (0.016, 0.0085, 0.027), 0.2), soft=0.008)  # ears
    face = melt(face, limb((-0.108, 0, -0.09), (-0.130, 0, -0.27), 0.043, 0.050), soft=0.03)
    volume = grow(melt(skull, ball((-0.120, 0, 0.020), (0.098, 0.090, 0.112)), ball((-0.150, 0, -0.055), (0.062, 0.084, 0.085)), soft=0.04), 0.013)

    def strands(p):
        """Hair combed from a parting on the left: soft ridges that run down from it."""
        turn = np.arctan2(p[..., 0] + 0.085, p[..., 1] - 0.028)
        ridges = np.sin(26 * turn + 5 * p[..., 2] / 0.1) + 0.6 * np.sin(61 * turn - 9 * p[..., 2] / 0.1)
        parting = np.exp(-(((p[..., 1] - 0.028) / 0.0035) ** 2)) * (p[..., 2] > 0.06)
        return volume(p) - 0.0011 * ridges + 0.004 * parting

    brow = melt(ball((0.030, -0.005, -0.020), (0.078, 0.067, 0.090)), ball((-0.010, 0, -0.14), (0.085, 0.105, 0.110)), soft=0.03)
    hairs = cut(strands, brow, soft=0.008)
    parts = [("Face", face, (-0.24, -0.1, -0.28), (0.04, 0.1, 0.14), step, skin(tone)), ("Hair", hairs, (-0.27, -0.13, -0.18), (0.03, 0.13, 0.17), 0.0022, cloth(hair, "Hair"))]

    def front(y, z):
        """The skin of the face at a height: where a drawn eye or mouth lies on it."""
        x = np.linspace(0.05, -0.08, 1301)
        return float(x[np.argmax(face(np.stack([x, np.full_like(x, y), np.full_like(x, z)], -1)) < 0)])

    ink, lips = kit.material.plastic("#1B1512", roughness=0.25, name="Eye"), kit.material.plastic("#7E3F33", roughness=0.6, name="Mouth")
    for side in (-1, 1):
        x = front(side * 0.030, 0.0)
        parts.append(("Eye", ball((x - 0.0015, side * 0.030, 0.0), (0.0042, 0.0062, 0.0080)), (x - 0.01, side * 0.030 - 0.01, -0.012), (x + 0.008, side * 0.030 + 0.01, 0.012), 0.0009, ink))
        points = [(y, 0.0265 - 26 * (y - 0.0285) ** 2) for y in np.linspace(0.0175, 0.0425, 13)]
        points = [(front(side * y, z) + 0.0002, side * y, z) for y, z in points]
        line = melt(*[limb(p, q, 0.0019, 0.0019) for p, q in zip(points, points[1:])], soft=0.001)
        parts.append(("Brow", line, (min(p[0] for p in points) - 0.006, min(p[1] for p in points) - 0.006, 0.012), (max(p[0] for p in points) + 0.006, max(p[1] for p in points) + 0.006, 0.032), 0.0009, kit.material.plastic(hair, roughness=0.8, name="Brow")))
    smile = [(y, -0.0645 + 13 * y * y) for y in np.linspace(-0.0205, 0.0205, 25)]
    smile = [(front(y, z) + 0.0001, y, z) for y, z in smile]
    line = melt(*[limb(p, q, 0.0018, 0.0018) for p, q in zip(smile, smile[1:])], soft=0.0005)
    parts.append(("Mouth", line, (min(p[0] for p in smile) - 0.006, -0.03, -0.072), (max(p[0] for p in smile) + 0.006, 0.03, -0.050), 0.0008, lips))
    made = [place(mesh(name, shape, low, high, size, material)) for name, shape, low, high, size, material in parts]
    for obj in made:
        obj.location = at
    return made


def seated(tone="#9A6547", hair="#1D1715", top="#2C5A70", legs="#3B3F49", hands="lap"):
    """Somebody of average height who sits: eyes 1.15 m above the floor, above (0, 0). Looks to +X. hands: lap, or wheels."""
    made = head((0.0, 0, 1.15), tone, hair)
    chest = melt(ball((-0.145, 0, 0.80), (0.105, 0.150, 0.165)), ball((-0.125, 0, 0.645), (0.112, 0.142, 0.13)), limb((-0.135, -0.125, 0.905), (-0.135, 0.125, 0.905), 0.062, 0.062), soft=0.08)
    chest = melt(chest, limb((-0.128, 0, 0.93), (-0.122, 0, 0.965), 0.066, 0.060), soft=0.03)  # collar
    lower = ball((-0.145, 0, 0.555), (0.145, 0.178, 0.085))
    skins, shoes = [], []
    for side in (-1, 1):
        shoulder, elbow = (-0.135, side * 0.168, 0.893), (-0.185 if hands == "wheels" else -0.125, side * 0.262, 0.655)
        wrist = (-0.10, side * 0.318, 0.60) if hands == "wheels" else (0.095, side * 0.155, 0.655)
        chest = melt(chest, melt(limb(shoulder, elbow, 0.054, 0.043), limb(elbow, wrist, 0.043, 0.031), soft=0.02), soft=0.03)
        w = np.array(wrist)
        way = np.array((0.055, side * 0.004, -0.02)) if hands == "wheels" else np.array((0.075, -side * 0.035, -0.012))
        skins.append(melt(limb(w, w + 0.5 * way, 0.024, 0.030), limb(w + 0.5 * way, w + 1.25 * way, 0.029, 0.017), limb(w + 0.3 * way, w + 0.8 * way + (0, -side * 0.028, 0.008), 0.012, 0.009), soft=0.018))
        hip, knee, ankle = (-0.10, side * 0.088, 0.565), (0.335, side * 0.098, 0.565), (0.395, side * 0.092, 0.165)
        lower = melt(lower, melt(limb(hip, knee, 0.086, 0.062), limb(knee, ankle, 0.062, 0.044), soft=0.03), soft=0.035)
        shoes.append(melt(limb((0.385, side * 0.092, 0.145), (0.475, side * 0.096, 0.134), 0.040, 0.036), limb((0.475, side * 0.096, 0.134), (0.545, side * 0.099, 0.130), 0.037, 0.028), soft=0.03))
    made.append(place(mesh("Sweater", chest, (-0.30, -0.37, 0.50), (0.14, 0.37, 1.04), 0.0055, cloth(top, "Sweater"))))
    made.append(place(mesh("Trousers", cut(lower, grow(chest, 0.004), 0.006), (-0.31, -0.20, 0.11), (0.42, 0.20, 0.68), 0.006, cloth(legs, "Trousers"))))
    tone = made[0].data.materials[0]
    for side, hand, shoe in zip((-1, 1), skins, shoes):
        low, high = sorted((side * 0.05, side * 0.37))
        made.append(place(mesh("Hand", hand, (-0.16, low, 0.5), (0.24, high, 0.72), 0.003, tone)))
        made.append(place(mesh("Shoe", shoe, (0.32, min(side * 0.03, side * 0.16), 0.09), (0.60, max(side * 0.03, side * 0.16), 0.21), 0.004, cloth("#D8D2C6", "Shoe"))))
    return made


def child(height=1.10, coat="#F2B21B", hat="#C8432B", bag="#2F62A8", tone="#C98F68"):
    """About six years old, waits with a school bag. Looks to +X, stands on z = 0."""
    s = height / 1.10
    body = melt(limb((0, 0, 0.72), (0, 0, 0.42), 0.088, 0.142), ball((0, 0, 0.745), (0.075, 0.105, 0.06)), soft=0.05)
    body = cut(body, below(0.375), 0.012)
    for side in (-1, 1):
        body = melt(body, melt(limb((0, side * 0.105, 0.735), (0.005, side * 0.165, 0.58), 0.040, 0.036), limb((0.005, side * 0.165, 0.58), (0.055, side * 0.150, 0.46), 0.036, 0.031), soft=0.02), soft=0.018)
    parts = [("Coat", body, (-0.18, -0.24, 0.34), (0.18, 0.24, 0.84), 0.005, cloth(coat, "Coat"))]
    face = melt(ball((0.0, 0, 0.945), (0.088, 0.080, 0.100)), limb((0, 0, 0.88), (0, 0, 0.78), 0.036, 0.040), ball((0.088, 0, 0.935), (0.013, 0.012, 0.011)), soft=0.02)
    for side in (-1, 1):
        face = melt(face, limb((0.058, side * 0.150, 0.455), (0.066, side * 0.148, 0.415), 0.022, 0.017), soft=0.01)
    flesh = skin(tone)
    parts.append(("Child skin", face, (-0.11, -0.19, 0.38), (0.12, 0.19, 1.06), 0.004, flesh))
    wool = cut(ball((-0.006, 0, 0.985), (0.100, 0.092, 0.106)), below(0.975, 0.16), 0.008)

    def roll(p):  # the turned edge, a ring that rises to the front
        flat = np.linalg.norm((p[..., :2] - (-0.006, 0)) / (1.05, 0.97), axis=-1) - 0.094
        return np.hypot(flat, (p[..., 2] - 0.982 - 0.16 * p[..., 0]) * 0.75) - 0.0125

    wool = melt(wool, roll, soft=0.006)
    parts.append(("Hat", wool, (-0.14, -0.13, 0.93), (0.13, 0.13, 1.10), 0.004, cloth(hat, "Hat")))
    trousers = melt(*[limb((0, side * 0.058, 0.42), (0, side * 0.062, 0.09), 0.056, 0.042) for side in (-1, 1)], soft=0.012)
    parts.append(("Child legs", trousers, (-0.08, -0.13, 0.05), (0.08, 0.13, 0.45), 0.005, cloth("#33405C", "Child trousers")))
    boots = melt(*[melt(limb((-0.005, side * 0.063, 0.10), (-0.005, side * 0.063, 0.045), 0.046, 0.046), limb((0, side * 0.063, 0.042), (0.075, side * 0.068, 0.036), 0.044, 0.036), soft=0.02) for side in (-1, 1)], soft=0.004)
    parts.append(("Boots", cut(boots, below(0.0), 0.003), (-0.08, -0.14, 0.0), (0.14, 0.14, 0.17), 0.004, kit.material.plastic("#A8322A", roughness=0.35, name="Boots")))
    satchel = grow(lambda p: np.linalg.norm(np.maximum(np.abs(p - (-0.150, 0, 0.62)) - (0.030, 0.085, 0.115), 0), axis=-1), 0.028)
    parts.append(("School bag", satchel, (-0.24, -0.13, 0.45), (-0.06, 0.13, 0.80), 0.005, cloth(bag, "Bag")))
    made = [place(mesh(name, shape, low, high, step, material)) for name, shape, low, high, step, material in parts]
    dark = kit.material.plastic("#1B1512", roughness=0.15, name="Child eye")
    for side in (-1, 1):
        made.append(place(mesh("Eye", ball((0.0815, side * 0.030, 0.952), (0.006, 0.0085, 0.0095)), (0.07, side * 0.03 - 0.02, 0.93), (0.1, side * 0.03 + 0.02, 0.97), 0.0015, dark)))
    for obj in made:
        obj.scale = (s, s, s)
    return made


def passer_by(rng, step=0.012):
    """A person who stands, 1.60 to 1.82 m: four meshes, to be used many times. Nobody is stopped in the middle of a step."""
    tall, wide = rng.uniform(0.94, 1.07), rng.uniform(0.92, 1.1)
    ahead, poses = rng.choice((-0.055, 0.04, 0.055)), rng.choice((("down", "phone"), ("pocket", "pocket"), ("strap", "down"), ("down", "pocket"), ("down", "down"), ("phone", "down")))
    skirt, long_hair, bag = rng.random() < 0.3, rng.random() < 0.5, rng.random() < 0.4
    top = melt(ball((0, 0, 1.26), (0.105 * wide, 0.165 * wide, 0.20)), ball((0, 0, 1.05), (0.108 * wide, 0.150 * wide, 0.15)), limb((0, -0.13, 1.41), (0, 0.13, 1.41), 0.055, 0.055), soft=0.07)
    hands = []
    for side in (-1, 1):
        elbow, wrist, tip = {  # x: forward, y: outwards, z
            "down": ((-0.03, 0.235, 1.13), (0.03, 0.235, 0.90), (0.04, 0.23, 0.80)),
            "pocket": ((-0.10, 0.275, 1.13), (0.03, 0.195, 0.95), (0.06, 0.16, 0.90)),
            "phone": ((-0.01, 0.225, 1.12), (0.19, 0.10, 1.17), (0.25, 0.05, 1.22)),
            "strap": ((0.05, 0.245, 1.13), (0.13, 0.12, 1.30), (0.11, 0.08, 1.36)),
        }[poses[side > 0]]
        elbow, wrist, tip = [(x, side * y * wide, z) for x, y, z in (elbow, wrist, tip)]
        top = melt(top, limb((0, side * 0.175 * wide, 1.39), elbow, 0.050, 0.040), limb(elbow, wrist, 0.040, 0.030), soft=0.02)
        hands.append(limb(wrist, tip, 0.028, 0.020))
    legs = [ball((0, 0, 0.94), (0.115 * wide, 0.165 * wide, 0.11))]
    for side in (-1, 1):
        x = side * ahead
        knee, ankle = (x * 0.6 + 0.015, side * 0.09, 0.50), (x, side * 0.10, 0.08)
        legs += [limb((0, side * 0.085, 0.90), knee, 0.080, 0.056), limb(knee, ankle, 0.055, 0.040), limb((x, side * 0.10, 0.045), (x + 0.12, side * 0.135, 0.040), 0.042, 0.035)]
    if skirt:
        legs.append(cut(limb((0, 0, 0.92), (0, 0, 0.55), 0.13, 0.23), below(0.55), 0.01))
    skull = melt(ball((0.005, 0, 1.615), (0.090, 0.073, 0.112)), limb((0, 0, 1.53), (-0.01, 0, 1.40), 0.048, 0.052), *hands, soft=0.02)
    hairs = cut(ball((-0.016, 0, 1.635), (0.100, 0.084, 0.108)), ball((0.085, 0, 1.575), (0.085, 0.11, 0.085)), 0.01)
    if long_hair:
        hairs = melt(hairs, ball((-0.055, 0, 1.53), (0.060, 0.080, 0.13)), soft=0.03)
    size = (-0.42, -0.36), (0.45, 0.36)
    shirts = ("#E9E4D8", "#C9553D", "#2F4B66", "#D9A441", "#7C9A8B", "#F3F0EA", "#8C3B44", "#5D7FA3", "#C7B8A0", "#39424E")
    parts = [
        ("Top", top, 0.80, 1.50, cloth(rng.choice(shirts), "Top")),
        ("Legs", melt(*legs, soft=0.03), 0.0, 1.08, cloth(rng.choice(("#2B3140", "#4A5A72", "#B9A98C", "#6B6A66", "#23252B", "#D8CFBF")), "Legs")),
        ("Skin", skull, 0.76, 1.75, skin(rng.choice(("#C98F68", "#9A6547", "#E0B08C", "#6B4531", "#D8A27C")))),
        ("Hair", hairs, 1.38, 1.76, cloth(rng.choice(("#1D1715", "#3A2618", "#7A5533", "#B9B2A8", "#221C1A")), "Hair")),
    ]
    if bag:
        satchel = grow(lambda p: np.linalg.norm(np.maximum(np.abs(p - (-0.165, 0, 1.23)) - (0.045, 0.10, 0.15), 0), axis=-1), 0.03)
        parts.append(("Backpack", satchel, 1.0, 1.46, cloth(rng.choice(("#39424E", "#8C3B44", "#C9A24A")), "Backpack")))
    return [mesh(name, shape, (*size[0], low), (*size[1], high), step, material) for name, shape, low, high, material in parts], tall


def stand(meshes, tall, x, y, turn, z=0.0):
    for data in meshes:
        obj = place(data)
        obj.location, obj.rotation_euler.z, obj.scale = (x, y, z), turn, (tall, tall, tall)


def together(objects, name):
    """One handle for many parts."""
    whole = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(whole)
    for obj in objects:
        if obj.parent is None:
            obj.parent = whole
    return whole


def rod(name, start, end, radius, material, sides=20):
    start, end = Vector(start), Vector(end)
    obj = kit.stage.cylinder((start + end) / 2, radius, (end - start).length, bevel=0, sides=sides, name=name)
    obj.rotation_euler = (end - start).to_track_quat("Z", "Y").to_euler()
    kit.material.assign(obj, material)
    return obj


def wheelchair(frame="#2A2D31"):
    """0.65 m wide, 1.10 m long with the feet. The axle of the big wheels is at x = -0.20. Eyes of the person above (0, 0)."""
    black, tube = kit.material.plastic("#1E2023", roughness=0.7, name="Rubber"), kit.material.plastic(frame, roughness=0.3, name="Frame")
    steel, pad = kit.material.metal("steel", roughness=0.25, name="Chair steel"), cloth("#26292E", "Seat cloth")
    box = lambda c, h, r: grow(lambda p: np.linalg.norm(np.maximum(np.abs(p - c) - h, 0), axis=-1), r)  # noqa: E731
    parts = [
        place(mesh("Cushion", box((-0.09, 0, 0.462), (0.195, 0.175, 0.010), 0.026), (-0.33, -0.22, 0.41), (0.15, 0.22, 0.51), 0.006, pad)),
        place(mesh("Back", box((-0.318, 0, 0.71), (0.002, 0.180, 0.165), 0.013), (-0.36, -0.22, 0.50), (-0.28, 0.22, 0.91), 0.005, pad)),
    ]
    for side in (-1, 1):
        y, lean = side * 0.212, side * 0.018
        for name, across, radius, thick, material in (("Tyre", 0.292, 0.288, 0.0125, black), ("Rim", 0.292, 0.268, 0.008, steel), ("Hand rim", 0.319, 0.252, 0.0065, steel)):
            ring = kit.stage.torus((-0.20, side * across, 0.30), radius, thick, sides=96, name=name)
            ring.rotation_euler.x = math.pi / 2 + lean
            kit.material.assign(ring, material)
            parts.append(ring)
        parts.append(rod("Hub", (-0.20, side * 0.262, 0.30), (-0.20, side * 0.315, 0.30), 0.024, steel))
        for k in range(20):
            turn, skew = math.tau * k / 20, 0.42 if k % 2 else -0.42
            hub = (-0.20 + 0.022 * math.cos(turn + skew), side * (0.275 + 0.03 * (k % 2)), 0.30 + 0.022 * math.sin(turn + skew))
            parts.append(rod("Spoke", hub, (-0.20 + 0.265 * math.cos(turn), side * 0.292, 0.30 + 0.265 * math.sin(turn)), 0.0011, steel, 6))
        bends = [(-0.33, y, 0.42), (0.17, y, 0.44), (0.27, side * 0.205, 0.40), (0.36, side * 0.185, 0.115)]
        parts += [rod("Tube", a, b, 0.0115, tube) for a, b in zip(bends, bends[1:])]
        parts += [rod("Tube", (-0.325, y, 0.29), (-0.325, y, 0.915), 0.0115, tube), rod("Handle", (-0.325, y, 0.912), (-0.42, y, 0.915), 0.015, black), rod("Tube", (-0.33, y, 0.30), (0.17, y, 0.30), 0.0115, tube), rod("Tube", (0.17, y, 0.445), (0.17, y, 0.17), 0.0115, tube)]
        for x, z in ((0.17, 0.44), (0.27, 0.40), (-0.325, 0.42)):
            knee = kit.stage.sphere((x, side * (0.212 if x < 0.2 else 0.205), z), 0.0115, 3, "Bend")
            kit.material.assign(knee, tube)
            parts.append(knee)
        for shift in (-0.019, 0.019):  # fork of the small wheel
            parts.append(rod("Fork", (0.17, y + shift, 0.175), (0.145, y + shift, 0.065), 0.006, tube, 10))
        parts.append(rod("Fork", (0.17, y - 0.022, 0.175), (0.17, y + 0.022, 0.175), 0.009, tube, 12))
        small = kit.stage.cylinder((0.145, y, 0.065), 0.064, 0.026, bevel=0.008, sides=48, name="Small wheel")
        cap = kit.stage.cylinder((0.145, y, 0.065), 0.030, 0.030, bevel=0.003, sides=32, name="Small hub")
        for obj, material in ((small, black), (cap, steel)):
            obj.rotation_euler.x = math.pi / 2
            kit.material.assign(obj, material)
            parts.append(obj)
        parts.append(place(mesh("Side guard", box((-0.19, side * 0.232, 0.535), (0.125, 0.0, 0.055), 0.006), (-0.34, side * 0.232 - 0.015, 0.46), (-0.04, side * 0.232 + 0.015, 0.61), 0.004, tube)))
    foot = kit.stage.box((0.445, 0, 0.088), (0.155, 0.34, 0.012), 0.005, "Foot plate")
    kit.material.assign(foot, tube)
    return [*parts, foot]
