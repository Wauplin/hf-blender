"""Paper, soft plastic and type: everything of the board is cut, folded or moulded with these."""

import math

import bpy
import numpy as np
from mathutils import Vector

NIGHT = ("#2B2A78", "#4B3FA0")


def rgb(color):
    if not isinstance(color, str):
        return tuple(color)[:3]
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)


def blend(a, b, x):
    return tuple(p + (q - p) * x for p, q in zip(rgb(a), rgb(b)))


def link(obj, parent=None):
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    return obj


def empty(name, location=(0, 0, 0), parent=None):
    obj = link(bpy.data.objects.new(name, None), parent)
    obj.location = location
    return obj


# --- materials: one for all the paper (its colour is painted on the mesh), one per plastic


def paper():
    """Fibres in the light, colour from the mesh."""
    mat = bpy.data.materials.get("Paper")
    if mat:
        return mat
    mat = bpy.data.materials.new("Paper")
    if mat.node_tree is None:
        mat.use_nodes = True
    tree = mat.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Roughness"].default_value = 0.88
    shader.inputs["Specular IOR Level"].default_value = 0.22
    paint = tree.nodes.new("ShaderNodeAttribute")
    paint.attribute_name = "Paint"
    where = tree.nodes.new("ShaderNodeTexCoord")
    fibre = tree.nodes.new("ShaderNodeTexNoise")
    fibre.inputs["Scale"].default_value, fibre.inputs["Detail"].default_value = 16, 4
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.10, 0.02
    tree.links.new(where.outputs["Object"], fibre.inputs["Vector"])
    tree.links.new(fibre.outputs[0], bump.inputs["Height"])
    tree.links.new(bump.outputs[0], shader.inputs["Normal"])
    tree.links.new(paint.outputs["Color"], shader.inputs["Base Color"])
    return mat


def plastic(color, roughness=0.42):
    name = f"Plastic {color} {roughness}"
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*rgb(color), 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Specular IOR Level"].default_value = 0.4
    return mat


# --- cut paper: flat outlines with a thickness, joined in one mesh


class Sheets:
    """Collects cut-outs (outline in X, Y; from z0 to z1; a colour) and makes one object of them."""

    def __init__(self):
        self.vertices, self.faces, self.colors = [], [], []

    def cut(self, outline, z0, z1, color, move=None):
        n, first = len(outline), len(self.vertices)
        for z in (z0, z1):
            self.vertices += [(x, y, z) for x, y in outline]
        faces = [tuple(first + n + i for i in range(n))]
        faces += [(first + i, first + (i + 1) % n, first + n + (i + 1) % n, first + n + i) for i in range(n)]
        if move:
            self.vertices[first:] = [move(v) for v in self.vertices[first:]]
        self.faces += faces
        self.colors += [rgb(color)] * len(faces)
        return self

    def mesh(self, name):
        data = bpy.data.meshes.new(name)
        data.from_pydata(self.vertices, [], self.faces)
        paint = data.color_attributes.new("Paint", "FLOAT_COLOR", "CORNER")
        corners = np.repeat(np.array(self.colors, np.float32), [len(f) for f in self.faces], axis=0)
        paint.data.foreach_set("color", np.c_[corners, np.ones(len(corners), np.float32)].ravel())
        data.materials.append(paper())
        data.update()
        return data

    def object(self, name, parent=None, location=(0, 0, 0)):
        obj = link(bpy.data.objects.new(name, self.mesh(name)), parent)
        obj.location = location
        return obj


def rounded(width, height, radius=0.08, x=0.0, y=0.0, steps=5):
    points = []
    for cx, cy, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(steps + 1):
            a = math.radians(start + 90 * i / steps)
            points.append((x + cx * (width / 2 - radius) + radius * math.cos(a), y + cy * (height / 2 - radius) + radius * math.sin(a)))
    return points


def disc(radius, x=0.0, y=0.0, sides=36):
    return [(x + radius * math.cos(2 * math.pi * i / sides), y + radius * math.sin(2 * math.pi * i / sides)) for i in range(sides)]


def waves(left, right, bottom, level, height, length, phase=0.0, steps=40):
    """A band whose upper edge is a row of waves."""
    top = []
    for i in range(steps + 1):
        x = right + (left - right) * i / steps
        top.append((x, level + height * (abs(math.sin(math.pi * x / length + phase)) * 1.4 - 0.7)))
    return [(left, bottom), (right, bottom), *top]


# --- moulded things


def box(kit, location, size, color, bevel=0.08, parent=None, roughness=0.42, name="Block"):
    obj = kit.stage.box(location, size, bevel, name)
    obj.data.materials.append(plastic(color, roughness))
    obj.parent = parent
    return obj


def round_block(kit, location, radius, depth, color, bevel=0.05, parent=None, top=None, name="Round"):
    obj = kit.stage.cylinder(location, radius, depth, bevel, 64, top, name)
    obj.data.materials.append(plastic(color))
    obj.parent = parent
    return obj


def words(body, size, font, color, location=(0, 0, 0), parent=None, align="CENTER", lying=True, depth=0.0, spacing=1.0):
    """Type: flat ink on a surface (depth 0) or cut out of plastic. `lying` faces up, otherwise towards the camera."""
    curve = bpy.data.curves.new(body[:20], "FONT")
    curve.body, curve.size, curve.align_x, curve.space_character = body, size, align, spacing
    curve.font = bpy.data.fonts.load(str(font), check_existing=True)
    curve.resolution_u = 6
    if depth:
        curve.extrude, curve.bevel_depth, curve.bevel_resolution = depth / 2, min(size * 0.018, 0.05), 2
    curve.materials.append(plastic(color, 0.7 if not depth else 0.4))
    obj = link(bpy.data.objects.new(f"Type {body[:20]}", curve), parent)
    obj.location = location
    if not lying:
        obj.rotation_euler = (math.pi / 2, 0, 0)
    return obj


def paper_boat(name, color, shade, parent=None):
    """The folded boat, about 2 units long, its keel at z = 0."""
    left, right, a, b = (-1.0, 0, 0.62), (1.0, 0, 0.62), (-0.52, 0, 0.0), (0.52, 0, 0.0)
    near, far, top = (0, -0.36, 0.46), (0, 0.36, 0.46), (0, 0, 1.12)
    sail_a, sail_b = (-0.50, 0, 0.30), (0.50, 0, 0.30)
    vertices = [left, right, a, b, near, far, top, sail_a, sail_b, (0, -0.07, 0.30), (0, 0.07, 0.30)]
    faces = [(0, 2, 4), (2, 3, 4), (3, 1, 4), (0, 5, 2), (2, 5, 3), (3, 5, 1), (7, 9, 6), (9, 8, 6), (7, 6, 10), (10, 6, 8)]
    tones = [0, 0.35, 0.1, 0.5, 0.6, 0.5, 0, 0.45, 0.3, 0.3]
    data = bpy.data.meshes.new(name)
    data.from_pydata([Vector(v) for v in vertices], [], faces)
    paint = data.color_attributes.new("Paint", "FLOAT_COLOR", "CORNER")
    paint.data.foreach_set("color", [c for tone in tones for _ in range(3) for c in (*blend(color, shade, tone), 1)])
    data.materials.append(paper())
    obj = link(bpy.data.objects.new(name, data), parent)
    thick = obj.modifiers.new("Sheet", "SOLIDIFY")
    thick.thickness, thick.offset = 0.03, 0
    return obj
