"""Shared tools of the worlds: meshes from numpy, noise, haze in the shaders, tubes, and lights that only the plane sees."""

import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

from hf_blender.kit.camera import _bake
from hf_blender.kit.material import _rgb as rgb


# --- meshes


def mesh(name, vertices, faces, material=None, smooth=True, uv=None, collection=None):
    """`faces` is an (n, k) array: all with the same number of corners. `uv` is one pair per vertex, or per corner."""
    vertices, faces = np.asarray(vertices, np.float32), np.asarray(faces, np.int32)
    data = bpy.data.meshes.new(name)
    data.vertices.add(len(vertices))
    data.vertices.foreach_set("co", vertices.ravel())
    corners = faces.shape[1]
    data.loops.add(faces.size)
    data.loops.foreach_set("vertex_index", faces.ravel())
    data.polygons.add(len(faces))
    data.polygons.foreach_set("loop_start", np.arange(0, faces.size, corners, dtype=np.int32))
    if uv is not None:
        uv = np.asarray(uv, np.float32)
        layer = data.uv_layers.new(name="UVMap")
        layer.uv.foreach_set("vector", (uv if len(uv) == faces.size else uv[faces.ravel()]).ravel())
    data.update(calc_edges=True)
    if smooth:
        data.shade_smooth()
    else:
        data.shade_flat()
    return link(name, data, material, collection)


def link(name, data, material=None, collection=None):
    obj = bpy.data.objects.new(name, data)
    (collection or bpy.context.scene.collection).objects.link(obj)
    if material:
        data.materials.append(material)
    return obj


def colors(obj, name, values):
    """A colour (n, 3) or a number (n,) per vertex, for the Attribute node."""
    values = np.asarray(values, np.float32)
    if values.ndim == 1:
        obj.data.attributes.new(name, "FLOAT", "POINT").data.foreach_set("value", values)
    else:
        full = np.concatenate([values, np.ones((len(values), 1), np.float32)], 1)
        obj.data.attributes.new(name, "FLOAT_COLOR", "POINT").data.foreach_set("color", full.ravel())


def grid_faces(rows, columns, wrap=False):
    """Quads of a (rows, columns) grid of vertices; `wrap` closes the columns into a tube."""
    i, j = np.meshgrid(np.arange(rows - 1), np.arange(columns if wrap else columns - 1), indexing="ij")
    k = (j + 1) % columns
    return np.stack([i * columns + j, i * columns + k, (i + 1) * columns + k, (i + 1) * columns + j], -1).reshape(-1, 4)


class Heap:
    """Collects many small meshes and makes one object of them."""

    def __init__(self):
        self.v, self.f, self.uv, self.n, self.tag = [], [], [], 0, []

    def add(self, v, f, uv=None, tag=0.0):
        v = np.asarray(v, float)
        self.v.append(v)
        self.f.append(np.asarray(f) + self.n)
        self.uv.append(np.zeros((np.asarray(f).size, 2)) if uv is None else np.asarray(uv))
        self.tag.append(np.full((len(v),) if np.ndim(tag) == 0 else (len(v), 3), tag, float))
        self.n += len(v)

    def box(self, matrix, size, tag=0.0):
        """`matrix` (4x4) places a box centred on the origin."""
        x, y, z = (s / 2 for s in size)
        v = np.array([(a, b, c) for a in (-x, x) for b in (-y, y) for c in (-z, z)])
        f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        self.add(v @ matrix[:3, :3].T + matrix[:3, 3], f, None, tag)

    def tube(self, points, radius, sides=8, tag=0.0, closed=False):
        """`radius` is a number or one per point."""
        points = np.asarray(points, float)
        count = len(points)
        tangent = np.roll(points, -1, 0) - np.roll(points, 1, 0) if closed else np.gradient(points, axis=0)
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True) + 1e-12
        normal = np.cross(tangent[0], (0.31, 0.17, 0.93))
        rings, angle = [], np.arange(sides) * 2 * math.pi / sides
        radius = np.broadcast_to(radius, count)
        for i in range(count):
            normal = normal - tangent[i] * (normal @ tangent[i])
            normal /= np.linalg.norm(normal) + 1e-12
            side = np.cross(tangent[i], normal)
            rings.append(points[i] + radius[i] * (np.cos(angle)[:, None] * normal + np.sin(angle)[:, None] * side))
        f = grid_faces(count, sides, True)
        if closed:
            j = np.arange(sides)
            last = (count - 1) * sides
            # the frame turns along a closed curve: join each ring corner to the nearest one of the first ring
            shift = int(np.argmin(np.linalg.norm(rings[0] - rings[-1][0], axis=1)))
            f = np.concatenate([f, np.stack([last + j, last + (j + 1) % sides, (j + 1 + shift) % sides, (j + shift) % sides], 1)])
        self.add(np.concatenate(rings), f, None, tag)

    def build(self, name, material=None, smooth=False, tag=None):
        if not self.v:
            return None
        obj = mesh(name, np.concatenate(self.v), np.concatenate(self.f), material, smooth, np.concatenate(self.uv))
        if tag:
            colors(obj, tag, np.concatenate(self.tag))
        return obj


def place(origin, x=None, y=None, z=None):
    """4x4 matrix from an origin and two or three axes."""
    m = np.eye(4)
    if x is not None and y is not None:
        z = np.cross(x, y)
    elif y is not None and z is not None:
        x = np.cross(y, z)
    elif x is not None and z is not None:
        y = np.cross(z, x)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, z, origin
    return m


# --- noise


def _hash(*cells):
    h = np.zeros(cells[0].shape, np.uint32) + np.uint32(2166136261)
    for c in cells:
        h = (h ^ c.astype(np.int64).astype(np.uint32)) * np.uint32(16777619)
        h ^= h >> np.uint32(13)
        h *= np.uint32(1274126177)
    return (h ^ (h >> np.uint32(16))).astype(np.float32) / 4294967296.0


def noise(*x, seed=0):
    """Value noise in 1 to 3 dimensions, 0..1, smooth."""
    x = [np.asarray(c, np.float32) for c in np.broadcast_arrays(*x)]
    cells = [np.floor(c) for c in x]
    parts = [c - f for c, f in zip(x, cells)]
    parts = [p * p * p * (p * (p * 6 - 15) + 10) for p in parts]
    total = 0.0
    for corner in range(2 ** len(x)):
        weight, at = 1.0, []
        for i, (c, p) in enumerate(zip(cells, parts)):
            bit = corner >> i & 1
            weight = weight * (p if bit else 1 - p)
            at.append(c + bit)
        total = total + weight * _hash(*at, np.full_like(cells[0], seed))
    return total


def fbm(*x, octaves=5, gain=0.5, seed=0, ridged=False):
    """Layers of noise, 0..1; `ridged` gives sharp crests."""
    total, size, amount = 0.0, 0.0, 1.0
    for i in range(octaves):
        n = noise(*(np.asarray(c) * 2.03**i + 17.3 * i for c in x), seed=seed + i)
        total = total + amount * ((1 - np.abs(2 * n - 1)) ** 2 if ridged else n)
        size += amount
        amount *= gain
    return total / size


def smoothstep(a, b, x):
    x = np.clip((np.asarray(x) - a) / (b - a), 0, 1)
    return x * x * (3 - 2 * x)


# --- along the flight


class Rail:
    """A curve in the ground plane that follows the flight: worlds are laid out in (distance along, distance beside)."""

    def __init__(self, points, step=1.0, before=60.0, after=200.0, soft=0.0, drift=0.0):
        """Resampled at equal steps, continued on both sides (`drift`: degrees per unit that the far end keeps turning)."""
        p = np.asarray(points, float)
        head = p[0] - (p[1] - p[0]) / np.linalg.norm(p[1] - p[0]) * np.arange(before, 0, -step)[:, None]
        last = p[-1] - p[-3]
        angle = math.atan2(last[1], last[0])
        tail, at = [], p[-1].copy()
        for _ in range(int(after / step)):
            angle += math.radians(drift) * step
            at = at + np.array([math.cos(angle), math.sin(angle), 0]) * step
            tail.append(at)
        p = np.concatenate([head, p, np.array(tail).reshape(-1, 3)])
        far = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1))])
        s = np.arange(0, far[-1], step)
        self.points = np.stack([np.interp(s, far, p[:, i]) for i in range(3)], 1)
        if soft:
            reach = int(soft * 3 / step)
            bell = np.exp(-0.5 * (np.arange(-reach, reach + 1) * step / soft) ** 2)
            bell /= bell.sum()
            for i in range(3):
                line = np.pad(self.points[:, i], reach, mode="reflect", reflect_type="odd")
                self.points[:, i] = np.convolve(line, bell, mode="valid")
        self.step = step
        t = np.gradient(self.points[:, :2], axis=0)
        t /= np.linalg.norm(t, axis=1, keepdims=True)
        self.along = np.concatenate([t, np.zeros((len(t), 1))], 1)
        self.right = np.stack([t[:, 1], -t[:, 0], np.zeros(len(t))], 1)
        self.s = s
        self.start = before  # where the shot starts

    def at(self, s):
        """(point, along, right) at one or many distances."""
        pick = lambda a: np.stack([np.interp(s, self.s, a[:, i]) for i in range(3)], -1)  # noqa: E731
        return pick(self.points), pick(self.along), pick(self.right)

    def nearest(self, x, y, coarse=4):
        """(distance along, signed distance to the right) of points, by blocks."""
        base = self.points[::coarse, :2]
        x, y = np.ravel(x), np.ravel(y)
        index = np.empty(len(x), np.int64)
        for i in range(0, len(x), 20000):
            d = (x[i : i + 20000, None] - base[:, 0]) ** 2 + (y[i : i + 20000, None] - base[:, 1]) ** 2
            index[i : i + 20000] = d.argmin(1)
        index = np.minimum(index * coarse, len(self.points) - 1)
        q = np.stack([x, y], 1) - self.points[index, :2]
        beside = (q * self.right[index, :2]).sum(1)
        ahead = (q * self.along[index, :2]).sum(1)
        return self.s[index] + ahead, beside


# --- materials


def principled(name, color="#808080", **inputs):
    from hf_blender.kit.material import _new

    return _new(name, color, **inputs)


class Nodes:
    """Short names for building shader trees: n = Nodes(tree); n.math("ADD", a, 2)."""

    def __init__(self, tree):
        self.tree = tree

    def new(self, kind, **values):
        node = self.tree.nodes.new(kind)
        for key, value in values.items():
            setattr(node, key, value)
        return node

    def put(self, socket, value):
        if value is None:
            return
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        elif isinstance(value, str):
            socket.default_value = (*rgb(value), 1)
        elif hasattr(value, "__len__") and hasattr(socket.default_value, "__len__"):
            socket.default_value = (*value, 1) if len(socket.default_value) == 4 and len(value) == 3 else value
        else:
            socket.default_value = value

    def math(self, operation, a, b=None, c=None, clamp=False):
        node = self.new("ShaderNodeMath", operation=operation, use_clamp=clamp)
        for socket, value in zip(node.inputs, (a, b, c)):
            self.put(socket, value)
        return node.outputs[0]

    def vector(self, operation, a, b=None):
        node = self.new("ShaderNodeVectorMath", operation=operation)
        self.put(node.inputs[0], a)
        if operation == "SCALE":
            self.put(node.inputs["Scale"], b)
        else:
            self.put(node.inputs[1], b)
        return node.outputs["Value" if operation in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else "Vector"]

    def split(self, vector):
        node = self.new("ShaderNodeSeparateXYZ")
        self.put(node.inputs[0], vector)
        return node.outputs[0], node.outputs[1], node.outputs[2]

    def join(self, x=0.0, y=0.0, z=0.0):
        node = self.new("ShaderNodeCombineXYZ")
        for socket, value in zip(node.inputs, (x, y, z)):
            self.put(socket, value)
        return node.outputs[0]

    def noise(self, vector, scale=1.0, detail=3.0, distortion=0.0, w=None, rough=0.5):
        node = self.new("ShaderNodeTexNoise", noise_dimensions="4D" if w is not None else "3D")
        self.put(node.inputs["Vector"], vector)
        for key, value in (("Scale", scale), ("Detail", detail), ("Distortion", distortion), ("Roughness", rough)):
            node.inputs[key].default_value = value
        if w is not None:
            self.put(node.inputs["W"], w)
        return node.outputs[0]

    def ramp(self, value, stops, ease=False):
        node = self.new("ShaderNodeValToRGB")
        elements = node.color_ramp.elements
        node.color_ramp.interpolation = "EASE" if ease else "LINEAR"
        while len(elements) < len(stops):
            elements.new(0.5)
        for element, (position, color) in zip(elements, stops):
            element.position, element.color = position, (*rgb(color), 1)
        self.put(node.inputs[0], value)
        return node.outputs[0]

    def range(self, value, a, b, c=0.0, d=1.0, smooth=False):
        node = self.new("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP" if smooth else "LINEAR")
        for socket, v in zip(node.inputs, (value, a, b, c, d)):
            self.put(socket, v)
        return node.outputs[0]

    def mix(self, share, a, b, blend="MIX"):
        node = self.new("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self.put(node.inputs[0], share)
        self.put(node.inputs[6], a)
        self.put(node.inputs[7], b)
        return node.outputs[2]

    def bump(self, height, strength=0.3, distance=0.05, normal=None):
        node = self.new("ShaderNodeBump")
        node.inputs["Strength"].default_value, node.inputs["Distance"].default_value = strength, distance
        self.put(node.inputs["Height"], height)
        self.put(node.inputs["Normal"], normal)
        return node.outputs[0]

    def mix_shader(self, share, a, b):
        node = self.new("ShaderNodeMixShader")
        self.put(node.inputs[0], share)
        self.tree.links.new(a, node.inputs[1])
        self.tree.links.new(b, node.inputs[2])
        return node.outputs[0]

    def emission(self, color, strength=1.0):
        node = self.new("ShaderNodeEmission")
        self.put(node.inputs[0], color)
        self.put(node.inputs[1], strength)
        return node.outputs[0]

    def attribute(self, name):
        return self.new("ShaderNodeAttribute", attribute_name=name).outputs

    def coordinates(self, kind="Object"):
        return self.new("ShaderNodeTexCoord").outputs[kind]

    @property
    def position(self):
        return self.new("ShaderNodeNewGeometry").outputs["Position"]

    @property
    def seconds(self):
        """The scene time, as a driven value."""
        node = self.new("ShaderNodeValue")
        curve = node.outputs[0].driver_add("default_value")
        curve.driver.expression = f"frame/{bpy.context.scene.render.fps}"
        return node.outputs[0]


def bare(name):
    """A material with only its output: (material, Nodes, function that connects the final shader)."""
    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    return material, Nodes(tree), lambda socket: tree.links.new(socket, output.inputs["Surface"])


def glow(name, color, strength):
    material, n, out = bare(name)
    out(n.emission(color, strength))
    return material


def haze(color, density, start=4.0, most=1.0, sun=None, sun_color="#FFFFFF", low=None, high=None, skip=()):
    """Aerial perspective without a volume, hence without noise: far surfaces fade to the colour of the air.

    `sun` is the direction towards a light that warms the air around it. Between the heights `low` and `high` the haze thins
    out. Goes into every material of the scene, so call it last.
    """
    for material in bpy.data.materials:
        if material.name.split(".")[0] in skip or material.node_tree is None:
            continue
        tree = material.node_tree
        output = next((x for x in tree.nodes if x.type == "OUTPUT_MATERIAL"), None)
        if not output or not output.inputs["Surface"].links:
            continue
        n = Nodes(tree)
        surface = output.inputs["Surface"].links[0].from_socket
        distance = n.new("ShaderNodeCameraData").outputs["View Distance"]
        optical = n.math("MULTIPLY", n.math("MAXIMUM", n.math("SUBTRACT", distance, start), 0.0), -density)
        if low is not None:
            z = n.split(n.position)[2]
            optical = n.math("MULTIPLY", optical, n.range(z, low, high, 1.0, 0.12, True))
        share = n.math("MULTIPLY", n.math("SUBTRACT", 1.0, n.math("EXPONENT", optical)), most)
        rays = n.new("ShaderNodeLightPath").outputs
        seen = n.math("MAXIMUM", rays["Is Camera Ray"], n.math("MAXIMUM", rays["Is Glossy Ray"], rays["Is Transmission Ray"]))
        air = air_color(n, color, sun, sun_color)
        tree.links.new(n.mix_shader(n.math("MULTIPLY", share, seen), surface, n.emission(air, 1.0)), output.inputs["Surface"])


def air_color(n, color, sun, sun_color, direction=None):
    if sun is None:
        return color
    if direction is None:
        direction = n.vector("SCALE", n.new("ShaderNodeNewGeometry").outputs["Incoming"], -1.0)
    toward = n.math("MAXIMUM", n.vector("DOT_PRODUCT", direction, tuple(Vector(sun).normalized())), 0.0)
    return n.mix(n.math("POWER", toward, 5.0), color, sun_color)


def sky(build):
    """`build(nodes, direction)` returns (colour, strength) of the world."""
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    n = Nodes(tree)
    color, strength = build(n, n.new("ShaderNodeTexCoord").outputs["Generated"])
    shade, output = n.new("ShaderNodeBackground"), n.new("ShaderNodeOutputWorld")
    n.put(shade.inputs[0], color)
    n.put(shade.inputs[1], strength)
    tree.links.new(shade.outputs[0], output.inputs[0])
    return world


def bake(block, path, frames, values):
    _bake(block, path, list(frames), values)


def light(kind, name, location, power, color="#FFFFFF", target=None, size=1.0, spread=180, size_y=None, angle=1.0):
    data = bpy.data.lights.new(name, kind)
    data.energy, data.color = power, rgb(color)
    if kind == "AREA":
        data.shape, data.size, data.size_y, data.spread = "RECTANGLE", size, size_y or size, math.radians(spread)
    elif kind == "SUN":
        data.angle = math.radians(angle)
    elif kind == "POINT":
        data.shadow_soft_size = size
    elif kind == "SPOT":
        data.shadow_soft_size, data.spot_size, data.spot_blend = size, math.radians(angle), 0.6
    obj = link(name, data)
    obj.location = location
    if target is not None:
        obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    return obj


def matrix3(m):
    return Matrix([list(map(float, row)) for row in m])
