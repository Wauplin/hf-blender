"""Citrus, ice and salt. The relief of a slice is real geometry, read from assets/slice.png."""

import math

import bmesh
import bpy
import numpy as np
from can import FLAVOURS, fake_glass, see_through
from shapes import link, material, mesh_object, rgb


def _slice_image(ctx):
    image = bpy.data.images.load(str(ctx.asset("slice.png")), check_existing=True)
    image.colorspace_settings.name = "Non-Color"
    return image


def _heights(image):
    if "heights" not in _heights.__dict__:
        w, h = image.size
        pixels = np.empty(w * h * image.channels, np.float32)
        image.pixels.foreach_get(pixels)
        _heights.heights = pixels.reshape(h, w, image.channels)[:, :, 0]
    return _heights.heights


def pulp(ctx, flavour, glow=0.0):
    """Wet flesh: light enters, the sacs have darker borders, a thin film of juice shines on top."""
    *_, dark, light, peel = FLAVOURS[flavour]
    m = material(f"Pulp {flavour}", roughness=0.22, coat_weight=0.7, coat_roughness=0.06, ior=1.36)
    image = _slice_image(ctx)
    masks = m("ShaderNodeSeparateColor", {0: m("ShaderNodeTexImage", {}, image=image, interpolation="Cubic")}, out=None).outputs
    flesh = m.mix(m.ramp(masks[1], 0.30, 0.95), rgb(dark), rgb(light))
    skin = m.mix(m.ramp(masks[2], 0.6, 0.95), rgb("#FFF3D2"), rgb(peel))
    zone = m.ramp(masks[2], 0.05, 0.45)
    color = m.mix(zone, flesh, skin)
    m.put(m.sockets["base_color"], color)
    m.put(m.sockets["subsurface_weight"], 0.55)
    m.put(m.sockets["subsurface_radius"], (1.0, 0.55, 0.18))
    m.put(m.sockets["subsurface_scale"], 0.05)
    m.put(m.sockets["emission_color"], color)  # the light that would come through from behind
    m.put(m.sockets["emission_strength"], m.math("ADD", 0.05 + glow, m.math("MULTIPLY", zone, -0.04)))
    m.put(m.sockets["normal"], m("ShaderNodeBump", {"Height": masks[0], "Strength": 0.55, "Distance": 0.012}))
    return m.material


def peel(ctx, flavour):
    """Skin with pores."""
    color = FLAVOURS[flavour][6]
    m = material(f"Peel {flavour}", base_color=rgb(color), roughness=0.34, coat_weight=0.25, coat_roughness=0.2)
    m.put(m.sockets["subsurface_weight"], 0.25)
    m.put(m.sockets["subsurface_radius"], (1.0, 0.5, 0.15))
    m.put(m.sockets["subsurface_scale"], 0.03)
    where = m("ShaderNodeTexCoord", out="Object")
    pores = m("ShaderNodeTexVoronoi", {"Vector": where, "Scale": 46.0}, out="Distance")
    waves = m("ShaderNodeTexNoise", {"Vector": where, "Scale": 6.0, "Detail": 2.0})
    height = m.math("ADD", m.ramp(pores, 0.05, 0.45), m.math("MULTIPLY", waves, 1.6))
    m.put(m.sockets["normal"], m("ShaderNodeBump", {"Height": height, "Strength": 0.35, "Distance": 0.012}))
    return m.material


def _disc(image, radius, relief, rings=110, sides=300):
    """One displaced face: vertices (x, y, z) and UV."""
    heights = _heights(image)
    size = heights.shape[0]
    r = np.linspace(0.0, 0.975, rings)[:, None]
    a = np.linspace(0, 2 * math.pi, sides, endpoint=False)[None]
    x, y = r * np.cos(a), r * np.sin(a)
    i = np.clip(((y + 1) / 2 * size).astype(int), 0, size - 1)
    j = np.clip(((x + 1) / 2 * size).astype(int), 0, size - 1)
    z = (heights[i, j] - 0.42) * relief
    z = np.where(r > 0.93, 0.0, z)
    return np.stack([x * radius, y * radius, z], -1).reshape(-1, 3), np.stack([(x + 1) / 2, (y + 1) / 2], -1).reshape(-1, 2)


def _grid_faces(rings, sides, start=0, flip=False):
    i, j = np.meshgrid(np.arange(rings - 1), np.arange(sides), indexing="ij")
    a, b = (i * sides + j).ravel(), (i * sides + (j + 1) % sides).ravel()
    faces = np.stack([a, a + sides, b + sides, b], 1) + start
    return faces[:, ::-1] if flip else faces


def slice_mesh(ctx, flavour, radius=0.36, thickness=0.075, half=False, name="Slice"):
    """A round slice (or half of a fruit with its dome), lying flat: the cut looks up."""
    image, sides, rings = _slice_image(ctx), 300, 110
    top, uv = _disc(image, radius, 0.045 * radius / 0.36)
    vertices, coords, faces = [top + (0, 0, thickness / 2)], [uv], [_grid_faces(rings, sides)]
    if half:
        a = np.linspace(0, 2 * math.pi, sides, endpoint=False)[None]
        t = np.linspace(0, 1, 60)[:, None] * math.pi / 2
        wide = np.where(t < 0.15, 0.975 + 0.025 * np.sin(t / 0.15 * math.pi / 2), np.cos((t - 0.15) / (math.pi / 2 - 0.15) * math.pi / 2))
        deep = thickness / 2 - 0.01 * np.minimum(t / 0.15, 1) - 0.93 * radius * np.sin(np.maximum(t - 0.15, 0) / (math.pi / 2 - 0.15) * math.pi / 2)
        rim = np.stack([radius * wide * np.cos(a), radius * wide * np.sin(a), deep + 0 * a], -1).reshape(-1, 3)
        count = 60
    else:
        bottom = top * (1, 1, -1) - (0, 0, thickness / 2)
        faces.append(_grid_faces(rings, sides, len(top), flip=True))
        vertices.append(bottom)
        coords.append(uv)
        a = np.linspace(0, 2 * math.pi, sides, endpoint=False)[None]
        t = np.linspace(math.pi / 2, -math.pi / 2, 13)[:, None]
        rim = np.stack([radius * (0.975 + 0.025 * np.cos(t)) * np.cos(a), radius * (0.975 + 0.025 * np.cos(t)) * np.sin(a),
                        thickness / 2 * np.sin(t) + 0 * a], -1).reshape(-1, 3)  # fmt: skip
        count = 13
    start = sum(map(len, vertices))
    faces.append(_grid_faces(count, sides, start))
    vertices.append(rim)
    coords.append(np.full((len(rim), 2), (0.5, 0.012), np.float32))
    obj = mesh_object(name, np.concatenate(vertices), np.concatenate(faces), pulp(ctx, flavour), uv=np.concatenate(coords))
    obj.data.materials.append(peel(ctx, flavour))
    index = np.zeros(len(obj.data.polygons), np.int32)
    index[-len(faces[-1]) :] = 1
    obj.data.polygons.foreach_set("material_index", index)
    return obj


def copy_of(obj, location=(0, 0, 0), rotation=(0, 0, 0), scale=1.0, parent=None):
    other = link(obj.copy(), parent)
    other.location, other.rotation_euler, other.scale = location, rotation, (scale, scale, scale)
    return other


def ice(ctx, size=0.3, seed=0, name="Ice"):
    """A cube that has started to melt: soft edges, wavy faces, a cloudy heart."""
    rng = np.random.default_rng(seed)
    mesh = bmesh.new()
    bmesh.ops.create_cube(mesh, size=1.0)
    bmesh.ops.bevel(mesh, geom=mesh.edges[:], offset=0.13, segments=6, profile=0.6, affect="EDGES")
    bmesh.ops.subdivide_edges(mesh, edges=[e for e in mesh.edges if e.calc_length() > 0.2], cuts=14, use_grid_fill=True)
    phase = rng.uniform(0, 6, (3, 3))
    for v in mesh.verts:
        p = np.array(v.co)
        wave = np.sin(p @ rng.permutation(np.eye(3)) * 5.0 + phase[0]) * 0.018 + np.sin(p[[1, 2, 0]] * 8 + phase[1]) * 0.010
        v.co = (p + wave) * size * (1.0, 0.94, 0.97)
    data = bpy.data.meshes.new(name)
    mesh.to_mesh(data)
    mesh.free()
    data.shade_smooth()
    obj = link(bpy.data.objects.new(name, data))
    found = bpy.data.materials.get("Ice")
    if not found:
        def bump(m):
            cracks = m("ShaderNodeTexNoise", {"Vector": m("ShaderNodeTexCoord", out="Object"), "Scale": 9.0, "Detail": 5.0})
            return m("ShaderNodeBump", {"Height": cracks, "Strength": 0.25, "Distance": 0.02})

        if ctx.engine == "cycles":
            m = material("Ice", base_color=(0.95, 0.985, 1.0), roughness=0.03, transmission_weight=1.0, ior=1.31)
            m.put(m.sockets["normal"], bump(m))
            see_through(m, 0.8)
            found = m.material
        else:
            found = fake_glass("Ice", 0.16, 0.5, (0.9, 0.96, 1.0), bump)
    data.materials.append(found)
    return obj


def leaf(size=0.4, bend=0.5, name="Leaf"):
    """A citrus leaf, folded along its midrib."""
    n, k = 40, 13
    vertices, faces = [], []
    for i in range(n):
        t = i / (n - 1)
        wide = 0.24 * math.sin(math.pi * t**0.8) ** 0.85 * (1 - 0.25 * t)
        for j in range(k):
            s = (j / (k - 1) - 0.5) * 2
            x, y = s * wide, t - 0.5
            z = 0.10 * abs(s) * wide * 4 - bend * (t - 0.3) ** 2 + 0.008 * math.sin(t * 40 + abs(s) * 5) * abs(s)
            vertices.append((x * size, y * size, z * size))
    for i in range(n - 1):
        faces += [(i * k + j, i * k + j + 1, (i + 1) * k + j + 1, (i + 1) * k + j) for j in range(k - 1)]
    m = bpy.data.materials.get("Leaf")
    if not m:
        nodes = material("Leaf", roughness=0.32, coat_weight=0.4, coat_roughness=0.15)
        where = nodes("ShaderNodeSeparateXYZ", {0: nodes("ShaderNodeTexCoord", out="Object")}, out=None).outputs
        rib = nodes.math("ABSOLUTE", where[0])
        veins = nodes("ShaderNodeTexWave", {"Vector": nodes("ShaderNodeCombineXYZ", {1: nodes.math("ADD", where[1], nodes.math("MULTIPLY", rib, -0.8))}), "Scale": 9.0},
                      bands_direction="Y")  # fmt: skip
        tone = nodes.mix(nodes.ramp(veins, 0.75, 1.0), rgb("#1F7A2E"), rgb("#57B34A"))
        nodes.put(nodes.sockets["base_color"], nodes.mix(nodes.ramp(rib, 0.004, 0.010), rgb("#9AD07A"), tone))
        nodes.put(nodes.sockets["subsurface_weight"], 0.3)
        nodes.put(nodes.sockets["subsurface_scale"], 0.03)
        m = nodes.material
    return mesh_object(name, vertices, faces, m)
