"""Backgrounds and simple solids.

stage.cyclorama("#EDE6DA")            # endless studio backdrop
stage.box((0, 0, 0.5), (1, 1, 1), bevel=0.05)
"""

import math

import bmesh
import bpy


def cyclorama(color="#EDE6DA", width=60.0, front=30.0, back=9.0, height=30.0, radius=6.0, roughness=0.9):
    """A floor which curves up into a wall behind the subject: no horizon line. The wall stands at y = `back`."""
    profile = [(-front, 0.0), (back - radius, 0.0)]
    steps = 24
    for i in range(1, steps + 1):
        angle = math.pi / 2 * i / steps
        profile.append((back - radius + radius * math.sin(angle), radius * (1 - math.cos(angle))))
    profile.append((back, height))
    vertices = [(x, y, z) for y, z in profile for x in (-width / 2, width / 2)]
    faces = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(profile) - 1)]
    obj = _object("Cyclorama", vertices, faces)
    obj.data.shade_smooth()
    _paint(obj, color, roughness)
    return obj


def floor(color="#EDE6DA", size=80.0, roughness=0.8, z=0.0):
    s = size / 2
    obj = _object("Floor", [(-s, -s, z), (s, -s, z), (s, s, z), (-s, s, z)], [(0, 1, 2, 3)])
    _paint(obj, color, roughness)
    return obj


def box(location=(0, 0, 0), size=(1, 1, 1), bevel=0.03, name="Box"):
    """Rounded edges catch the light: a perfect edge never looks real. For walls and mirrors: solid.box. This one stays smooth
    without a bevel, which bends what they reflect."""
    mesh = bmesh.new()
    bmesh.ops.create_cube(mesh, size=1.0)
    bmesh.ops.scale(mesh, vec=size, verts=mesh.verts)
    return _finish(mesh, name, location, bevel)


def cylinder(location=(0, 0, 0), radius=0.5, depth=1.0, bevel=0.03, sides=96, top=None, name="Cylinder"):
    """`top` is the radius of the upper end; 0 makes a cone."""
    mesh = bmesh.new()
    bmesh.ops.create_cone(
        mesh, cap_ends=True, segments=sides, radius1=radius, radius2=radius if top is None else top, depth=depth
    )
    return _finish(mesh, name, location, bevel)


def sphere(location=(0, 0, 0), radius=0.5, detail=6, name="Sphere"):
    mesh = bmesh.new()
    bmesh.ops.create_icosphere(mesh, subdivisions=detail, radius=radius)
    return _finish(mesh, name, location, 0)


def torus(location=(0, 0, 0), radius=0.6, thickness=0.18, sides=128, name="Torus"):
    ring = 48
    vertices, faces = [], []
    for i in range(sides):
        a = 2 * math.pi * i / sides
        for j in range(ring):
            b = 2 * math.pi * j / ring
            r = radius + thickness * math.cos(b)
            vertices.append((r * math.cos(a), r * math.sin(a), thickness * math.sin(b)))
            following = ((i + 1) % sides) * ring
            faces.append((i * ring + j, following + j, following + (j + 1) % ring, i * ring + (j + 1) % ring))
    obj = _object(name, vertices, faces)
    obj.location = location
    obj.data.shade_smooth()
    return obj


def _finish(mesh, name, location, bevel):
    data = bpy.data.meshes.new(name)
    mesh.to_mesh(data)
    mesh.free()
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    data.shade_smooth()
    if bevel:
        modifier = obj.modifiers.new("Bevel", "BEVEL")
        modifier.width, modifier.segments, modifier.limit_method = bevel, 4, "ANGLE"
        modifier.harden_normals = True
    return obj


def _object(name, vertices, faces):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _paint(obj, color, roughness):
    material = bpy.data.materials.new(obj.name)
    if material.node_tree is None:
        material.use_nodes = True
    shader = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    if isinstance(color, str):
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        color = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    shader.inputs["Base Color"].default_value = (*color[:3], 1)
    shader.inputs["Roughness"].default_value = roughness
    material.diffuse_color = (*color[:3], 1)
    obj.data.materials.append(material)
