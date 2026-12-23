"""Mesh and node helpers of this film."""

import math

import bpy
import numpy as np


def rgb(color):
    """"#RRGGBB" -> linear RGB."""
    if not isinstance(color, str):
        return tuple(color)[:3]
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)


def link(obj, parent=None):
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    return obj


def empty(name, parent=None):
    return link(bpy.data.objects.new(name, None), parent)


def mesh_object(name, vertices, faces, material=None, parent=None, smooth=True, uv=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata([tuple(map(float, v)) for v in vertices], [], [tuple(map(int, f)) for f in faces])
    if uv is not None:
        layer = data.uv_layers.new(name="UV")
        index = np.empty(len(data.loops), np.int32)
        data.loops.foreach_get("vertex_index", index)
        layer.data.foreach_set("uv", np.asarray(uv, np.float32)[index].ravel())
    if smooth:
        data.shade_smooth()
    if material:
        data.materials.append(material)
    data.update()
    return link(bpy.data.objects.new(name, data), parent)


def curve_through(points, steps=8):
    """Catmull-Rom through (r, z) points. A point given twice in a row makes a corner."""
    p = np.array([points[0], *points, points[-1]], float)
    out = []
    for i in range(1, len(p) - 2):
        a, b, c, d = p[i - 1], p[i], p[i + 1], p[i + 2]
        if np.allclose(b, c):
            continue
        for t in np.linspace(0, 1, steps, endpoint=False):
            out.append(
                0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3)
            )
    out.append(p[-1])
    out = np.array(out)
    out[:, 0] = np.maximum(out[:, 0], 0)
    return out


def lathe(name, profile, material=None, parent=None, sides=160, v_range=None):
    """Turns a profile of (r, z) around Z. UV: u goes once around with 0.5 at the front (-Y), v from v_range of z."""
    profile = np.asarray(profile, float)
    n, m = len(profile), sides + 1  # one more column, so that the texture has a seam
    angle = np.linspace(0, 2 * math.pi, m) + math.pi / 2  # starts at the back
    x = profile[:, :1] * np.cos(angle)[None]
    y = profile[:, :1] * np.sin(angle)[None]
    z = np.repeat(profile[:, 1:], m, 1)
    vertices = np.stack([x, y, z], -1).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(n - 1), np.arange(m - 1), indexing="ij")
    a = (i * m + j).ravel()
    faces = np.stack([a, a + 1, a + m + 1, a + m], 1)
    low, high = v_range or (profile[:, 1].min(), profile[:, 1].max())
    u = np.repeat(np.linspace(0, 1, m)[None], n, 0)
    v = (z - low) / (high - low)
    return mesh_object(name, vertices, faces, material, parent, uv=np.stack([u, v], -1).reshape(-1, 2))


class Nodes:
    """A short way to write shader and geometry node trees."""

    def __init__(self, tree):
        self.tree = tree

    def __call__(self, kind, inputs=None, out=0, **settings):
        node = self.tree.nodes.new(kind)
        for key, value in settings.items():
            setattr(node, key, value)
        for key, value in (inputs or {}).items():
            self.put(node.inputs[key], value)
        return node.outputs[out] if out is not None else node

    def put(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        elif isinstance(value, bpy.types.Node):
            self.tree.links.new(value.outputs[0], socket)
        elif isinstance(value, (tuple, list)) and socket.type == "RGBA" and len(value) == 3:
            socket.default_value = (*value, 1)
        else:
            socket.default_value = value

    def math(self, operation, a, b=0.0, c=0.0, clamp=False):
        return self("ShaderNodeMath", {0: a, 1: b, 2: c}, operation=operation, use_clamp=clamp)

    def ramp(self, value, low, high, to_low=0.0, to_high=1.0, smooth=False):
        return self(
            "ShaderNodeMapRange",
            {"Value": value, "From Min": low, "From Max": high, "To Min": to_low, "To Max": to_high},
            interpolation_type="SMOOTHSTEP" if smooth else "LINEAR",
        )

    def mix(self, factor, a, b):
        node = self("ShaderNodeMix", out=None, data_type="RGBA")
        for index, value in ((0, factor), (6, a), (7, b)):
            self.put(node.inputs[index], value)
        return node.outputs[2]


def material(name, **principled):
    """A Principled material and its Nodes. Keys are socket names in lower case: base_color, roughness, coat_weight..."""
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    mat.node_tree.nodes.clear()
    nodes = Nodes(mat.node_tree)
    shader = nodes("ShaderNodeBsdfPrincipled", out=None)
    output = nodes("ShaderNodeOutputMaterial", out=None)
    nodes.put(output.inputs[0], shader.outputs[0])
    names = {s.name.lower().replace(" ", "_"): s for s in shader.inputs}
    for key, value in principled.items():
        nodes.put(names[key], value)
    nodes.shader, nodes.sockets, nodes.output, nodes.material = shader, names, output, mat
    return nodes
