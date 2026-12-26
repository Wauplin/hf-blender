"""Plain things from a plan, in metres: a box by its sides, an outline between two heights. Sharp and flat, as a wall or a mirror is.

solid.box("Wall", (0, 2.2, 2.4, 2.5, 0, 2.5), paint)          # x from, x to, y from, y to, bottom, top
solid.slab("Pavement", [(0, 0), (8, 0), (8, 2), (0, 2)], -0.2, 0.14, concrete)

`stage.box` is for props: it keeps its corners smooth, so without a bevel a wall gets false gradients and a mirror bends.
"""

import math

import bpy
from mathutils import Vector
from mathutils.geometry import tessellate_polygon


def box(name, sides, material=None, bevel=0.0):
    """`sides`: (x from, x to, y from, y to, bottom, top). The sizes stay those of the plan, whatever the bevel."""
    x1, x2, y1, y2, z1, z2 = sides
    if not (x1 < x2 and y1 < y2 and z1 < z2):
        raise ValueError(f"{name}: the sides {tuple(sides)} are not (x from, x to, y from, y to, bottom, top)")
    return slab(name, [(x1, y1), (x2, y1), (x2, y2), (x1, y2)], z1, z2, material, bevel)


def slab(name, outline, bottom, top, material=None, bevel=0.0, holes=()):
    """An outline of (x, y) points between two heights, in any order of rotation. `holes`: outlines cut out of it."""
    rings = [_ring(points, turn) for points, turn in [(outline, 1), *((hole, -1) for hole in holes)]]
    flat = [Vector((x, y, 0)) for ring in rings for x, y in ring]
    count, faces = len(flat), []
    if len(rings) == 1:
        faces += [tuple(range(count))[::-1], tuple(range(count, 2 * count))]
    else:
        for a, b, c in tessellate_polygon([[Vector((x, y, 0)) for x, y in ring] for ring in rings]):
            up = (flat[b] - flat[a]).cross(flat[c] - flat[a]).z
            a, b, c = (a, b, c) if up > 0 else (a, c, b)
            faces += [(c, b, a), (count + a, count + b, count + c)]
    start = 0
    for ring in rings:
        for i in range(len(ring)):
            a, b = start + i, start + (i + 1) % len(ring)
            faces.append((a, b, count + b, count + a))
        start += len(ring)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(p.x, p.y, bottom) for p in flat] + [(p.x, p.y, top) for p in flat], [], faces)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if material:
        mesh.materials.append(material)
    if bevel:
        mesh.shade_smooth()
        soft = obj.modifiers.new("Bevel", "BEVEL")
        soft.width, soft.segments, soft.limit_method, soft.angle_limit = bevel, 4, "ANGLE", math.radians(25)
        soft.harden_normals = True
    return obj


def _ring(points, turn):
    """Without the point that closes it, and turning as asked: the sides then look outwards."""
    points = [(float(x), float(y)) for x, y, *_ in points]
    points = points[:-1] if points[0] == points[-1] else points
    area = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]))
    return points if area * turn > 0 else points[::-1]
