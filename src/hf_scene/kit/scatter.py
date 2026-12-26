"""Many copies of one thing. Copies share their mesh, so that thousands cost little memory.

    points = scatter.disc(200, radius=5, seed=3)
    stones = scatter.copies(stone, points, scale=(0.5, 1.2), turn=360, seed=3)
    scatter.instances(grass, scatter.disc(50_000, 20))      # one object, for huge numbers

Layouts return a list of points (x, y, z).
"""

import math
import random

import bpy
from mathutils import Vector


def grid(columns, rows, step=1.0, layers=1):
    """Centred on the origin."""
    return [
        ((i - (columns - 1) / 2) * step, (j - (rows - 1) / 2) * step, k * step)
        for k in range(layers)
        for j in range(rows)
        for i in range(columns)
    ]


def disc(count, radius=5.0, jitter=0.35, seed=0):
    """Even and organic: a sunflower spiral, slightly disturbed."""
    rng, golden = random.Random(seed), math.pi * (3 - math.sqrt(5))
    step = radius / math.sqrt(max(count, 1))
    points = []
    for i in range(count):
        r, a = radius * math.sqrt((i + 0.5) / count), i * golden
        points.append(
            (r * math.cos(a) + rng.gauss(0, jitter * step), r * math.sin(a) + rng.gauss(0, jitter * step), 0.0)
        )
    return points


def shell(count, radius=2.0, center=(0, 0, 0)):
    """Even points on a sphere."""
    golden, points = math.pi * (3 - math.sqrt(5)), []
    for i in range(count):
        z = 1 - 2 * (i + 0.5) / count
        r = math.sqrt(1 - z * z)
        points.append(
            tuple(c + radius * v for c, v in zip(center, (r * math.cos(i * golden), r * math.sin(i * golden), z)))
        )
    return points


def spaced(count, area=(10, 10), distance=1.0, seed=0, avoid=()):
    """Random, but never closer than `distance`. `avoid` holds (x, y, radius) circles kept empty. May return fewer."""
    rng, points = random.Random(seed), []
    for _ in range(count * 40):
        if len(points) == count:
            break
        x, y = rng.uniform(-area[0] / 2, area[0] / 2), rng.uniform(-area[1] / 2, area[1] / 2)
        free = all(math.hypot(x - px, y - py) >= distance for px, py, _ in points)
        if free and all(math.hypot(x - ax, y - ay) >= r for ax, ay, r in avoid):
            points.append((x, y, 0.0))
    return points


def copies(prototype, points, scale=(1.0, 1.0), turn=0.0, seed=0, hide_prototype=True):
    """One object per point, for hundreds of things that move on their own. `turn`: random rotation around Z, degrees."""
    rng, objects = random.Random(seed), []
    for i, point in enumerate(points):
        obj = prototype.copy()  # shares the mesh
        obj.name = f"{prototype.name} {i:04d}"
        obj.location = Vector(point)
        size = rng.uniform(*scale)
        obj.scale = [s * size for s in prototype.scale]
        obj.rotation_euler.z += math.radians(rng.uniform(-turn / 2, turn / 2))
        bpy.context.scene.collection.objects.link(obj)
        objects.append(obj)
    if hide_prototype:
        prototype.hide_render = prototype.hide_viewport = True
    return objects


def instances(prototype, points, scale=(1.0, 1.0), turn=360.0, seed=0):
    """One object that draws the prototype on each point with geometry nodes, for tens of thousands of copies."""
    mesh = bpy.data.meshes.new(f"{prototype.name} points")
    mesh.from_pydata([tuple(p) for p in points], [], [])
    obj = bpy.data.objects.new(f"{prototype.name} field", mesh)
    bpy.context.scene.collection.objects.link(obj)
    group = bpy.data.node_groups.new("Scatter", "GeometryNodeTree")
    group.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    group.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nodes, links = group.nodes, group.links
    start, end = nodes.new("NodeGroupInput"), nodes.new("NodeGroupOutput")
    info = nodes.new("GeometryNodeObjectInfo")
    info.inputs["Object"].default_value = prototype
    info.inputs["As Instance"].default_value = True
    put = nodes.new("GeometryNodeInstanceOnPoints")
    sizes, angles = nodes.new("FunctionNodeRandomValue"), nodes.new("FunctionNodeRandomValue")
    sizes.data_type, angles.data_type = "FLOAT", "FLOAT_VECTOR"
    _socket(sizes, "Min").default_value, _socket(sizes, "Max").default_value = scale
    half = math.radians(turn / 2)
    _socket(angles, "Min").default_value, _socket(angles, "Max").default_value = (0, 0, -half), (0, 0, half)
    for node, offset in ((sizes, 0), (angles, 1)):
        _socket(node, "Seed").default_value = seed * 2 + offset
    links.new(start.outputs[0], put.inputs["Points"])
    links.new(info.outputs["Geometry"], put.inputs["Instance"])
    links.new(next(s for s in sizes.outputs if s.enabled), put.inputs["Scale"])
    links.new(next(s for s in angles.outputs if s.enabled), put.inputs["Rotation"])
    links.new(put.outputs[0], end.inputs[0])
    obj.modifiers.new("Scatter", "NODES").node_group = group
    prototype.hide_render = prototype.hide_viewport = True
    return obj


def _socket(node, name):
    return next(s for s in node.inputs if s.name == name and s.enabled)
