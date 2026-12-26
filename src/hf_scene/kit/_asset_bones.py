"""Part of kit.asset: simple bones for a model that has none, and wheels that turn."""

import math

import bmesh
import bpy
import numpy as np

from ._asset_math import about, blur, inv, mul, smooth
from ._asset_model import points_of, read_joints, write
from ._asset_walk import glide


def rig(model, kind, bones=6, wheels=None):
    """Gives simple bones to a model, in place of those of its file, with weights that change so slowly that the skin cannot tear.

    "long"    a chain from head to tail: fish, snake, boat, caterpillar -> swim
    "up"      a chain from the floor to the top: plant, lamp, bottle, ghost -> sway, groove, look (its top is `head`)
    "wings"   a body and two bones per side: bird with spread wings, butterfly, manta -> flap
    "wheels"  the wheels of a car are cut out and turn: found at the four places where it touches the floor, or given as
              `wheels=[(x, y, z, radius), ...]` in metres, model facing -Y -> roll
    """
    if model.moved:
        raise ValueError(f"{model.name} moves already: call rig() right after load()")
    if model.rig:  # ours replaces the skeleton of the file
        bpy.context.view_layer.update()
        for obj in model.meshes:
            where = obj.matrix_world.copy()
            obj.parent = model.root
            obj.matrix_world = where
            obj.vertex_groups.clear()
            for modifier in [m for m in obj.modifiers if m.type == "ARMATURE"]:
                obj.modifiers.remove(modifier)
        bpy.data.objects.remove(model.rig)
        model.rig, model.clips = None, {}
    points = points_of(model.meshes)
    inverse = np.array(model.root.matrix_world.inverted())
    points = points @ inverse[:3, :3].T + inverse[:3, 3]
    lo, hi = points.min(0), points.max(0)
    middle = (lo + hi) / 2
    if kind in ("long", "up"):
        axis = 1 if kind == "long" else 2
        ends = np.linspace(lo[axis], hi[axis], bones + 1)
        places = [np.array([0.0, e, middle[2]]) if kind == "long" else np.array([middle[0], middle[1], e]) for e in ends]
        names = [*["hips"], *[f"spine_{i}" for i in range(1, bones - 1)], "head"] if kind == "up" else ["head", *[f"spine_{i}" for i in range(1, bones)]]
        x = (points[:, axis] - ends[0]) / (ends[1] - ends[0]) - 0.5
        a = np.clip(np.floor(x), 0, bones - 1).astype(int)
        b = np.minimum(a + 1, bones - 1)
        share = np.where(x < 0, 0, smooth(x - np.floor(x)))
        weights = np.zeros((len(points), bones))
        weights[np.arange(len(points)), a] += 1 - share
        weights[np.arange(len(points)), b] += share
        parents, places, model.kind = [i - 1 for i in range(bones)], places[:-1], kind
    elif kind == "wings":
        out = np.abs(points[:, 0] - middle[0])
        span = out.max()
        counts = np.array([np.ptp(points[(out > e) & (out < e + span / 12), 2]) if ((out > e) & (out < e + span / 12)).any() else 0 for e in np.linspace(0, span, 12, endpoint=False)])
        thin = np.nonzero(counts < 0.5 * counts.max())[0]
        inner = span * (thin[0] if len(thin) and thin[0] > 0 else 3) / 12
        outer = inner + 0.45 * (span - inner)
        soft = 0.35 * inner
        wing = smooth((out - inner + soft) / (2 * soft))
        tip = smooth((out - outer + soft) / (2 * soft))
        left = points[:, 0] > middle[0]
        weights = np.stack([1 - wing, (wing - tip * wing) * left, tip * wing * left, (wing - tip * wing) * ~left, tip * wing * ~left], 1)
        strip = points[(out > inner) & (out < outer)]
        y, z = (np.median(strip[:, 1]), np.median(strip[:, 2])) if len(strip) else middle[1:]
        names, parents = ["hips", "wing_L_1", "wing_L_2", "wing_R_1", "wing_R_2"], [-1, 0, 1, 0, 3]
        places = [middle, *[np.array([middle[0] + s * e, y, z]) for s in (1, -1) for e in (inner, outer)]]
    elif kind == "wheels":
        wheels = wheels or find_wheels(points)
        names, parents, places = ["hips"], [-1], [middle]
        weights = np.zeros((len(points), 1 + len(wheels)))
        for i, (x, y, z, radius, *wide) in enumerate(wheels):
            names.append(f"wheel_{i + 1}")
            parents.append(0)
            places.append(np.array([x, y, z]))
            half = 1.1 * wide[0] if wide else 0.42 * radius
            inside = (np.hypot(points[:, 1] - y, points[:, 2] - z) < radius * 0.97) & (np.abs(points[:, 0] - x) < half)
            weights[inside, i + 1] = 1
        weights[:, 0] = 1 - weights[:, 1:].max(1)
        weights = _cut(model, weights)
        model.wheels = [w[3] for w in wheels]
    else:
        raise ValueError(f"unknown skeleton {kind!r}: long, up, wings or wheels")
    _armature(model, names, parents, places, weights)
    if kind == "wheels":
        _fill_wheels(model, wheels)
    return model


def _armature(model, names, parents, places, weights):
    data = bpy.data.armatures.new(f"{model.name} bones")
    arm = bpy.data.objects.new(f"{model.name} rig", data)
    bpy.context.scene.collection.objects.link(arm)
    arm.parent = model.root
    bpy.context.view_layer.update()
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    made = []
    for name, parent, place in zip(names, parents, places):
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = place, place + np.array([0, 0, 0.1 * model.height])
        bone.parent = made[parent] if parent >= 0 else None
        made.append(bone)
    bpy.ops.object.mode_set(mode="OBJECT")
    first = 0
    for obj in model.meshes:
        part = np.round(weights[first : first + len(obj.data.vertices)] * 50).astype(int)
        first += len(obj.data.vertices)
        for j, name in enumerate(names):
            group = obj.vertex_groups.new(name=name)
            for level in np.unique(part[:, j]):
                if level:
                    group.add(np.nonzero(part[:, j] == level)[0].tolist(), level / 50, "REPLACE")
        modifier = obj.modifiers.new("Bones", "ARMATURE")
        modifier.object = arm
    model.rig = arm
    for bone in arm.pose.bones:
        bone.rotation_mode = "QUATERNION"
    read_joints(model)


def find_wheels(points):
    """Where the model touches the floor at four places: (x, y, z, radius) of each wheel. The radius is the one of the circle that
    follows the lower edge of the wheel."""
    lo, hi = points.min(0), points.max(0)
    high, middle, found = hi[2] - lo[2], (lo + hi) / 2, []
    low = points[points[:, 2] < lo[2] + 0.05 * high]
    for sx in (-1, 1):
        for sy in (-1, 1):
            foot = low[(np.sign(low[:, 0] - middle[0]) == sx) & (np.sign(low[:, 1] - middle[1]) == sy)]
            if len(foot) < 5:
                raise ValueError("no wheels found: give wheels=[(x, y, z, radius), ...]")
            x, wide = (foot[:, 0].min() + foot[:, 0].max()) / 2, np.ptp(foot[:, 0]) / 2
            y, floor = (foot[:, 1].min() + foot[:, 1].max()) / 2, foot[:, 2].min()
            slab = points[np.abs(points[:, 0] - x) < 1.1 * wide]
            best = None
            for radius in np.linspace(0.08, 0.45, 75) * high:
                bins = np.linspace(-0.85, 0.85, 14) * radius
                gap = []
                for a, b in zip(bins, bins[1:]):
                    column = slab[(slab[:, 1] - y >= a) & (slab[:, 1] - y < b), 2]
                    if len(column):
                        gap.append(abs(column.min() - floor - (radius - math.sqrt(radius**2 - ((a + b) / 2) ** 2))))
                cost = np.mean(gap) / radius if len(gap) > 6 else math.inf
                if best is None or cost < best[0]:
                    best = (cost, radius)
            found.append((float(x), float(y), float(floor + best[1]), float(best[1]), float(wide)))
            face = points[(points[:, 0] - x) * sx > 0.4 * wide]  # the outer side of the wheel, where the body rarely reaches
            face = face[(np.abs(face[:, 1] - y) < 0.4 * high) & (face[:, 2] < floor + 0.4 * high)]
            if len(face) > 10:
                found[-1] = (*found[-1][:3], min(found[-1][3], float(np.ptp(face[:, 1]) / 2)), float(wide))
    sizes = [float(np.mean([found[i][3], found[i + 2][3]])) for i in (0, 1)]  # one per axle: the rear wheels of a tractor are larger
    return [(x, y, lo[2] + sizes[i % 2], sizes[i % 2], wide) for i, (x, y, _, _, wide) in enumerate(found)]


def _cut(model, weights):
    """Separates the faces at the edge of each wheel, so that nothing is pulled when it turns."""
    first, out = 0, []
    for obj in model.meshes:
        count = len(obj.data.vertices)
        owner = weights[first : first + count].argmax(1)
        first += count
        mesh = bmesh.new()
        mesh.from_mesh(obj.data)
        mesh.verts.ensure_lookup_table()
        mark = mesh.faces.layers.int.new("wheel")
        for face in mesh.faces:
            ids = [owner[v.index] for v in face.verts]
            face[mark] = int(ids[0]) if len(set(ids)) == 1 else 0
        edges = [e for e in mesh.edges if len({f[mark] for f in e.link_faces}) > 1]
        bmesh.ops.split_edges(mesh, edges=edges)
        table = np.zeros((len(mesh.verts), weights.shape[1]))
        for i, vertex in enumerate(mesh.verts):
            table[i, vertex.link_faces[0][mark] if vertex.link_faces else 0] = 1
        mesh.to_mesh(obj.data)
        mesh.free()
        out.append(table)
    return np.concatenate(out)


def _fill_wheels(model, wheels):
    """A dark drum in each wheel: the mesh of a generated car is one skin, and the cut leaves gaps that would show the sky."""
    material = bpy.data.materials.new(f"{model.name} drum")
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value, shader.inputs["Roughness"].default_value = (0.02, 0.02, 0.022, 1), 0.8
    for i, (x, y, z, radius, *wide) in enumerate(wheels):
        half, count = 0.4 * (wide[0] if wide else 0.4 * radius), 40
        x -= math.copysign(half, x)  # on the inner side: the hub outside may lie deep in the tyre
        ring = [(s * half, 0.95 * radius * math.cos(2 * math.pi * k / count), 0.95 * radius * math.sin(2 * math.pi * k / count)) for s in (-1, 1) for k in range(count)]
        mesh = bpy.data.meshes.new(f"{model.name} drum {i + 1}")
        sides = [(k, (k + 1) % count, count + (k + 1) % count, count + k) for k in range(count)]
        mesh.from_pydata([(x + a, y + b, z + c) for a, b, c in ring], [], [*sides, tuple(range(count))[::-1], tuple(range(count, 2 * count))])
        mesh.materials.append(material)
        drum = bpy.data.objects.new(mesh.name, mesh)
        bpy.context.scene.collection.objects.link(drum)
        drum.parent = model.root
        group = drum.vertex_groups.new(name=f"wheel_{i + 1}")
        group.add(list(range(len(ring))), 1.0, "REPLACE")
        drum.modifiers.new("Bones", "ARMATURE").object = model.rig
        model.meshes.append(drum)


def roll(model, path, first=None, last=None, ease="smooth", bounce=0.012):
    """Drives along a path: the wheels of rig(model, "wheels") turn by the distance, the body leans in the bends and shakes a little."""
    last = model.last if last is None else last
    glide(model, path, first, last, ease, lean=0.03)
    model.lean[:, 0] = 0
    moved = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(model.place, axis=0), axis=1))])
    speed = np.gradient(moved)
    shake = np.sin(moved / model.height * 9) + 0.6 * np.sin(moved / model.height * 23 + 1)
    shake = bounce * model.height * shake * np.clip(speed / max(speed.max(), 1e-9), 0, 1)
    if not model.names:  # a toy that slides
        model.place[:, 2] += np.abs(shake)
        write(model)
        return int(last)
    model.slide[:, 2] += shake
    model.turn[:, 0] = about((1, 0, 0), blur(np.gradient(speed), 3) / max(model.height, 1e-9) * 1.5)  # noses down when it brakes
    for j, name in enumerate(model.names):
        if name.startswith("wheel_"):
            angle = moved / model.wheels[int(name[6:]) - 1]
            model.turn[:, j] = mul(inv(model.turn[:, 0]), about((1, 0, 0), angle))
    write(model)
    return int(last)
