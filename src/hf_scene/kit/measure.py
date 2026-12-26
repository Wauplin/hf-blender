"""Measures of the finished scene: on the meshes that are rendered, modifiers included, never on the numbers of the script. Metres.

measure.box(bath)                                                 # (x from, x to, y from, y to, bottom, top)
measure.distance(basin, wall)                                     # the smallest gap between two things
measure.free_circle((0, 2.2, 0, 2.4), low=0.02, high=1.0)         # the largest circle free on a floor: .radius .x .y
measure.clearance((1.57, 1.57, 1.1, 2.4, 0.05, 0.7), "-x")        # how far a flat face moves before it touches something
measure.hit(eye, mirror_point)                                    # the first thing on a line: (object, distance)
measure.seen(child, (-15, 3.8, 1.2))                              # share of a thing that an eye sees, 0 to 1, by pixels
measure.seen_by_lines(child, (-15, 3.8, 1.2))                     # the same by straight lines from its surface: a counter-check
measure.shade(measure.points(square, 0.5), sun)                   # share of a ground in the shade

What `hide_render` hides is not there. All the rest is solid: glass, leaves (each leaf as it is drawn), curtains. Leave something out with `ignore=`.
"""

import math
from collections import namedtuple

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

SHAPES = ("MESH", "CURVE", "SURFACE", "META", "FONT")
WAYS = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}
SKIN = 1e-4  # a line starts that far from the surface that it leaves
FAR = 1e5

Circle = namedtuple("Circle", "radius x y")


def meshes(things):
    """The objects with a surface: a thing, those attached to it, or a list of them."""
    found, waiting = [], list(things) if isinstance(things, (list, tuple, set)) else [things]
    while waiting:
        thing = waiting.pop(0)
        if not isinstance(thing, bpy.types.Object):
            raise TypeError(f"give objects of the scene to measure, not {thing!r}")
        found += [thing] if thing.type in SHAPES and thing not in found else []
        waiting += thing.children
    if not found:
        raise ValueError(f"{things!r} has no surface to measure")
    return found


def box(things):
    """(x from, x to, y from, y to, bottom, top) of a thing, or of several together."""
    points = np.concatenate([_surface(thing)[0] for thing in meshes(things)])
    low, high = points.min(0), points.max(0)
    return tuple(float(side) for pair in zip(low, high) for side in pair)


def size(things):
    """(along x, along y, height)."""
    x1, x2, y1, y2, z1, z2 = box(things)
    return x2 - x1, y2 - y1, z2 - z1


def distance(one, other, step=0.02):
    """The smallest gap between two things, 0 when they touch or cross. Edges are followed every `step`."""
    (a, tree_a), (b, tree_b) = (_edges_and_tree(thing, step) for thing in (one, other))
    if tree_a.overlap(tree_b):
        return 0.0
    return min(min(tree.find_nearest(Vector(p))[3] for p in points) for points, tree in ((a, tree_b), (b, tree_a)))


# ---- in a plan


def free_circle(area, low=0.02, high=1.0, things=None, ignore=(), step=0.02):
    """The largest circle inside `area` (x from, x to, y from, y to) that nothing enters between the heights `low` and `high`.

    `things`: only these. Everything is seen from above: what hangs at 0.8 m over the floor counts as much as what stands on it."""
    x1, x2, y1, y2 = area[:4]
    points, faces = [], []
    for thing in _all_but(things, ignore):
        corners, triangles = _surface(thing)
        heights = corners[triangles][:, :, 2] if len(triangles) else np.zeros((0, 3))
        for triangle in corners[triangles[(heights.max(1) > low) & (heights.min(1) < high)]] if len(triangles) else ():
            cut = _between(triangle, low, high)
            if len(cut) > 2:
                faces.append(tuple(range(len(points), len(points) + len(cut))))
                points += [(x, y, 0.0) for x, y, _ in cut]
    tree = BVHTree.FromPolygons(points, faces) if faces else None

    def radius(x, y):
        inside = min(x - x1, x2 - x, y - y1, y2 - y)
        return min(inside, tree.find_nearest((x, y, 0))[3]) if tree and inside > 0 else inside

    best = max((radius(x, y), x, y) for x in np.arange(x1 + step / 2, x2, step) for y in np.arange(y1 + step / 2, y2, step))
    while step > 1e-4:  # closer and closer around the best place
        step /= 2
        _, x, y = best
        best = max(best, *((radius(x + i * step, y + j * step), x + i * step, y + j * step) for i in (-1, 0, 1) for j in (-1, 0, 1)))
    return Circle(*map(float, best))


def clearance(face, way, ignore=(), step=0.02):
    """How far a flat face (x from, x to, y from, y to, bottom, top: one pair is the same number twice) can go before it meets
    something. `way`: "+x", "-x", "+y", "-y", "+z" or "-z"."""
    scene = _Lines(ignore)
    axis, towards = "xyz".index(way[1]), Vector(WAYS[way])
    pairs = [(face[2 * k], face[2 * k + 1]) for k in range(3)]
    if pairs[axis][0] != pairs[axis][1]:
        raise ValueError(f"clearance: the face {tuple(face)} is not flat along {way[1]}")
    lines = [[low] if k == axis else _spread(low, high, step) for k, (low, high) in enumerate(pairs)]
    far = FAR
    for x in lines[0]:
        for y in lines[1]:
            for z in lines[2]:
                hit = scene.first(Vector((x, y, z)) + SKIN * towards, towards, far)
                far = min(far, hit[1] + SKIN) if hit else far
    return math.inf if far == FAR else far


def hit(start, towards, ignore=()):
    """(object, distance) of the first thing on the line from a point towards another, and beyond it. None when nothing is there."""
    way = (Vector(towards) - Vector(start)).normalized()
    found = _Lines(ignore).first(Vector(start), way)
    return found and (bpy.data.objects[found[0]], found[1])


def points(outline, step=0.5, holes=(), z=0.0):
    """Points every `step` inside an outline of (x, y): a floor to give to `shade`. `holes`: outlines where there is none."""
    ring = np.array([p[:2] for p in outline], float)
    (x1, y1), (x2, y2) = ring.min(0), ring.max(0)
    x, y = (part.ravel() for part in np.meshgrid(np.arange(x1 + step / 2, x2, step), np.arange(y1 + step / 2, y2, step)))
    keep = _inside(x, y, ring)
    for hole in holes:
        keep &= ~_inside(x, y, np.array([p[:2] for p in hole], float))
    return np.stack([x[keep], y[keep], np.full(keep.sum(), z)], 1)


def shade(ground, sun, ignore=()):
    """Share of these points that the lamp `sun` does not reach, 0 to 1. Leaves let the light through where they leave holes, so a
    tree gives a half-shade when its leaves are drawn. 1 when the sun is below the horizon."""
    way = (sun.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
    if way.z <= 0:
        return 1.0
    ground = np.asarray(ground, float)
    scene = _Lines(ignore, _in_the_way(ground, way))
    return sum(scene.first(Vector(point) + SKIN * 10 * way, way) is not None for point in ground) / len(ground)


# ---- from an eye


def seen(things, eye, ignore=(), pixels=120):
    """Share of a thing that is seen: the pixels where it comes first, over those that it would fill alone. 0 to 1.

    `eye`: a point (x, y, z) turned towards the thing, or a camera as it stands now: what is outside of its picture is then not seen.
    `pixels`: across the longer side of the thing. More of them see thinner gaps, and take longer."""
    lines, parts = _Lines(ignore), meshes(things)
    names, tree, corners = {part.name for part in parts}, _tree(parts), np.concatenate([_surface(part)[0] for part in parts])
    place, frame, parallel = _eye(bpy.context.scene, eye, corners)
    there = np.array(place.inverted())
    local = corners @ there[:3, :3].T + there[:3, 3]
    if not parallel:
        local = local[local[:, 2] < -SKIN]
        local = local[:, :2] / -local[:, 2:]
    if not len(local):  # behind the camera
        return 0.0
    (x1, y1), (x2, y2) = local[:, :2].min(0), local[:, :2].max(0)
    step = max(x2 - x1, y2 - y1) / pixels
    turn, whole, visible = place.to_3x3(), 0, 0
    for x in np.arange(x1 + step / 2, x2, step):
        for y in np.arange(y1 + step / 2, y2, step):
            origin = place @ Vector((x, y, 0)) if parallel else place.translation
            way = (turn @ Vector((0, 0, -1) if parallel else (x, y, -1))).normalized()
            if tree.ray_cast(origin, way)[0] is None:
                continue
            whole += 1
            if frame and not (frame[0] <= x <= frame[1] and frame[2] <= y <= frame[3]):
                continue
            hit = lines.first(origin, way)
            visible += hit is not None and hit[0] in names
    return visible / whole if whole else 0.0


def seen_by_lines(things, eye, ignore=(), samples=3000):
    """The same share without a picture: straight lines to the eye from points of the surface, each counting for the area that it shows."""
    parts, eye = meshes(things), eye.matrix_world.translation if isinstance(eye, bpy.types.Object) else Vector(eye)
    tree, others = _tree(parts), _Lines([*(meshes(ignore) if ignore else ()), *parts])
    triangles = np.concatenate([corners[faces] for corners, faces in map(_surface, parts)])
    rng = np.random.default_rng(1)
    area = np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]), axis=1)
    chosen = triangles[rng.choice(len(triangles), samples, p=area / area.sum())]
    u, v = rng.random((2, samples, 1))
    u, v = np.where(u + v > 1, 1 - u, u), np.where(u + v > 1, 1 - v, v)
    where = chosen[:, 0] + u * (chosen[:, 1] - chosen[:, 0]) + v * (chosen[:, 2] - chosen[:, 0])
    normal = np.cross(chosen[:, 1] - chosen[:, 0], chosen[:, 2] - chosen[:, 0])
    whole = visible = 0.0
    for point, across in zip(where, normal):
        point = Vector(point)
        way = eye - point
        far = way.length
        way /= far
        shows = abs(Vector(across).normalized().dot(way)) / far**2
        if tree.ray_cast(point + SKIN * way, way, far)[0] is not None:  # its own back
            continue
        whole += shows
        visible += shows * (others.first(point + SKIN * way, way, far) is None)
    return visible / whole if whole else 0.0


# ---- inside


def _now():
    bpy.context.view_layer.update()
    return bpy.context.scene, bpy.context.evaluated_depsgraph_get()


def _names(things):
    return {part.name for part in meshes(things)} if things else set()


def _all_but(things, ignore):
    left_out = _names(ignore)
    chosen = meshes(things) if things else [thing for thing in bpy.context.scene.objects if thing.type in SHAPES]
    return [thing for thing in chosen if thing.name not in left_out and not thing.hide_render]


def _surface(thing):
    """(corners in the world, triangles) of what is rendered."""
    real = thing.evaluated_get(_now()[1])
    mesh = real.to_mesh()
    try:
        corners = np.empty(3 * len(mesh.vertices), "f")
        mesh.vertices.foreach_get("co", corners)
        mesh.calc_loop_triangles()
        faces = np.empty(3 * len(mesh.loop_triangles), "i")
        mesh.loop_triangles.foreach_get("vertices", faces)
    finally:
        real.to_mesh_clear()
    place = np.array(real.matrix_world)
    return corners.reshape(-1, 3) @ place[:3, :3].T + place[:3, 3], faces.reshape(-1, 3)


def _tree(parts):
    corners, faces, count = [], [], 0
    for points, triangles in map(_surface, parts):
        corners.append(points)
        faces.append(triangles + count)
        count += len(points)
    return BVHTree.FromPolygons(np.concatenate(corners).tolist(), np.concatenate(faces).tolist())


def _edges_and_tree(things, step):
    found = []
    for corners, triangles in map(_surface, meshes(things)):
        found.append(corners)
        for a, b in ((0, 1), (1, 2), (2, 0)):
            start, way = corners[triangles[:, a]], corners[triangles[:, b]] - corners[triangles[:, a]]
            for one, along in zip(start, way):
                found.append(one + np.linspace(0, 1, 2 + min(200, int(np.linalg.norm(along) / step)))[:, None] * along)
    return np.unique(np.concatenate(found).round(5), axis=0), _tree(meshes(things))


def _between(triangle, low, high):
    """The part of a triangle between two heights."""
    for height, side in ((low, 1), (high, -1)):
        kept = []
        for a, b in zip(triangle, [*triangle[1:], triangle[0]] if len(triangle) else ()):
            above, next_above = side * (a[2] - height), side * (b[2] - height)
            kept += [a] if above >= 0 else []
            if above * next_above < 0:
                kept.append(a + (b - a) * (above / (above - next_above)))
        triangle = kept
    return triangle


def _spread(low, high, step):
    """From one end to the other, a hair inside."""
    return np.linspace(low + 1e-3, high - 1e-3, max(2, math.ceil((high - low) / step) + 1)).tolist()


def _inside(x, y, ring):
    inside = np.zeros(len(x), bool)
    for (x1, y1), (x2, y2) in zip(ring, np.roll(ring, -1, 0)):
        if y1 != y2:
            inside ^= ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
    return inside


class _Lines:
    """What straight lines meet in the scene as it is now: each thing in its box, then its triangles. Blender's own scene.ray_cast asks
    every object for every line, half a millisecond on a square with 1,500 of them."""

    trees = {}  # {the shape: its BVH}: 500 trees of a wood have 12 crowns, and most things stay the same from one frame to the next

    def __init__(self, ignore=(), wanted=None):
        """`wanted`: a test on the 8 corners of the box of a thing, to leave out what no line can meet."""
        left_out, now, self.things, boxes = _names(ignore), {}, [], []
        for one in _now()[1].object_instances:
            thing, name = one.object, (one.parent if one.is_instance else one.object).name
            if not one.show_self or thing.type not in SHAPES or thing.original.hide_render or name in left_out:
                continue
            place = one.matrix_world.copy()
            corners = np.array([place @ Vector(corner) for corner in thing.bound_box])
            if (wanted and not wanted(corners)) or abs(place.determinant()) < 1e-18:
                continue
            shape = thing.data.as_pointer()
            if shape not in now:
                now[shape] = self._shape(thing)
            if now[shape]:
                self.things.append((name, place, place.inverted(), now[shape]))
                boxes.append((corners.min(0) - SKIN, corners.max(0) + SKIN))
        self.low, self.high = (np.array([box[side] for box in boxes]).reshape(-1, 3) for side in (0, 1))

    def _shape(self, thing):
        mesh = thing.to_mesh()
        try:
            corners, sizes = np.empty(3 * len(mesh.vertices), "f"), np.empty(len(mesh.polygons), "i")
            mesh.vertices.foreach_get("co", corners)
            mesh.polygons.foreach_get("loop_total", sizes)
            if not len(sizes):
                return None
            known = hash((corners.tobytes(), sizes.tobytes()))
            if known not in self.trees:
                if len(self.trees) > 3000:
                    self.trees.clear()
                around = np.empty(len(mesh.loops), "i")
                mesh.loops.foreach_get("vertex_index", around)
                faces = [face.tolist() for face in np.split(around, np.cumsum(sizes)[:-1])]
                self.trees[known] = BVHTree.FromPolygons(corners.reshape(-1, 3).tolist(), faces)
            return self.trees[known]
        finally:
            thing.to_mesh_clear()

    def first(self, origin, way, far=FAR):
        """(name, distance) of the first thing on a line, None when there is none."""
        if not self.things:
            return None
        slow = np.array([part if abs(part) > 1e-12 else 1e-12 for part in way])
        one, other = (self.low - origin) / slow, (self.high - origin) / slow
        near, back = np.minimum(one, other).max(1), np.maximum(one, other).min(1)
        met = np.nonzero((near <= back) & (back >= 0) & (near <= far))[0]
        best = None
        for index in met[np.argsort(near[met])]:
            if best and near[index] > best[1]:
                break
            name, place, back_home, tree = self.things[index]
            where = tree.ray_cast(back_home @ origin, back_home.to_3x3() @ way)[0]
            if where is not None and (gone := (place @ where - origin).dot(way)) <= (best[1] if best else far):
                best = name, gone
        return best


def _in_the_way(ground, way):
    """A test: can what is in this box throw a shadow on the ground? Seen along the light."""
    turned = np.array(way.to_track_quat("Z", "Y").to_matrix())
    low, high = (ground @ turned).min(0) - SKIN, (ground @ turned).max(0) + SKIN

    def wanted(corners):
        box = corners @ turned
        return (box.max(0) >= low).all() and (box.min(0)[:2] <= high[:2]).all()

    return wanted


def _eye(scene, eye, corners):
    """(its place, its frame at a distance of 1, whether its lines are parallel)."""
    if not isinstance(eye, bpy.types.Object):
        eye = Vector(eye)
        middle = Vector((corners.min(0) + corners.max(0)) / 2)
        place = (middle - eye).to_track_quat("-Z", "Y").to_matrix().to_4x4()
        place.translation = eye
        return place, None, False
    if eye.type != "CAMERA":
        raise TypeError(f"{eye.name} is not a camera: give a camera, or a point (x, y, z)")
    if eye.data.type == "PANO":
        raise ValueError(f"{eye.name}: a panorama sees all around it, give the point where it stands")
    parallel = eye.data.type == "ORTHO"
    frame = np.array([corner if parallel else corner / -corner.z for corner in eye.data.view_frame(scene=scene)])
    (x1, y1), (x2, y2) = frame[:, :2].min(0), frame[:, :2].max(0)
    return eye.matrix_world.normalized(), (x1, x2, y1, y2), parallel
