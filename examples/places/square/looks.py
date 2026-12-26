"""How the square looks: stone, leaves, trees. Drawn, not measured."""

import math

import bpy
import numpy as np

from hf_scene import kit


def mesh(name, points, faces, material):
    data = bpy.data.meshes.new(name)
    data.from_pydata(np.asarray(points).tolist(), [], np.asarray(faces).tolist())
    data.materials.append(material)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def turned(name, profile, x, y, material, sides=48):
    """A shape turned on a lathe: (radius, height) from bottom to top."""
    turns = [math.tau * side / sides for side in range(sides)]
    points = [(x + radius * math.cos(turn), y + radius * math.sin(turn), z) for radius, z in profile for turn in turns]
    faces = [(i * sides + s, i * sides + (s + 1) % sides, (i + 1) * sides + (s + 1) % sides, (i + 1) * sides + s) for i in range(len(profile) - 1) for s in range(sides)]
    return mesh(name, points, faces, material)


def unroll(walls, base):
    """The windows need metres along each wall and up from the street."""
    data = walls.data
    layer = data.uv_layers.new(name="UV").data
    for face in data.polygons:
        if abs(face.normal.z) > 0.5:
            continue
        start = data.vertices[face.vertices[0]].co
        for corner in face.loop_indices:
            point = data.vertices[data.loops[corner].vertex_index].co
            layer[corner].uv = (math.dist(point[:2], start[:2]), point.z - base)


def facade():
    """Stone with windows of about 1 x 2 m, one every 2.6 m, on each floor of 3.2 m."""
    material = kit.material.plastic("#D9CDB8", roughness=0.8, name="Facade")
    nodes, links = material.node_tree.nodes, material.node_tree.links
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(nodes.new("ShaderNodeUVMap").outputs[0], split.inputs[0])

    def math_node(kind, *values):
        node = nodes.new("ShaderNodeMath")
        node.operation = kind
        for socket, value in zip(node.inputs, values):
            if isinstance(value, (int, float)):
                socket.default_value = value
            else:
                links.new(value, socket)
        return node.outputs[0]

    def within(along, size, low, high):
        return math_node("COMPARE", math_node("FRACT", math_node("DIVIDE", along, size)), (low + high) / 2, (high - low) / 2)

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value, mix.inputs[7].default_value = (*kit.rgb("#D9CDB8"), 1), (*kit.rgb("#59636B"), 1)
    links.new(math_node("MULTIPLY", within(split.outputs[0], 2.6, 0.32, 0.72), within(split.outputs[1], 3.2, 0.22, 0.84)), mix.inputs[0])
    links.new(mix.outputs[2], nodes["Principled BSDF"].inputs["Base Color"])
    return material


def slabs():
    """Grey paving in rows along the square, 90 x 45 cm."""
    material = kit.material.plastic("#B5AFA5", roughness=0.85, name="Slabs")
    nodes, links = material.node_tree.nodes, material.node_tree.links
    where, turn, brick = (nodes.new(f"ShaderNode{kind}") for kind in ("TexCoord", "Mapping", "TexBrick"))
    turn.inputs["Rotation"].default_value[2] = math.atan2(0.685, 0.729)
    links.new(where.outputs["Object"], turn.inputs[0])
    links.new(turn.outputs[0], brick.inputs["Vector"])
    for name, value in {"Color1": "#BDB7AC", "Color2": "#A39E95", "Mortar": "#8B867D"}.items():
        brick.inputs[name].default_value = (*kit.rgb(value), 1)
    for name, value in {"Scale": 1.0, "Mortar Size": 0.006, "Brick Width": 0.9, "Row Height": 0.45, "Bias": -0.2}.items():
        brick.inputs[name].default_value = value
    links.new(brick.outputs["Color"], nodes["Principled BSDF"].inputs["Base Color"])
    return material


def leaves(color, name):
    """Light goes through a leaf a little: 35%."""
    material = kit.material.plastic(color, name=name)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    mix, front, back = (nodes.new(f"ShaderNode{kind}") for kind in ("MixShader", "BsdfDiffuse", "BsdfTranslucent"))
    front.inputs[0].default_value = back.inputs[0].default_value = (*kit.rgb(color), 1)
    mix.inputs[0].default_value = 0.35
    links.new(front.outputs[0], mix.inputs[1])
    links.new(back.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], next(node for node in nodes if node.type == "OUTPUT_MATERIAL").inputs["Surface"])
    return material


def crown(name, material, seed, density=1.0):
    """A crown of radius 1, nearly: leaves in thirty lumps. With a density of 1, about 12% of the light goes through its middle."""
    rng, count = np.random.default_rng(seed), int(20000 * density)

    def ways(number):
        way = rng.normal(size=(number, 3))
        return way / np.linalg.norm(way, axis=1)[:, None]

    lumps = ways(30) * rng.uniform(0.05, 1, (30, 1)) ** (1 / 3) * 0.7
    way = ways(count)
    middle = lumps[rng.integers(0, 30, count)] + way * rng.uniform(0.1, 1, (count, 1)) ** (1 / 3) * 0.36
    a = ways(count)
    b = np.cross(a, rng.normal(size=(count, 3)))
    b /= np.linalg.norm(b, axis=1)[:, None]
    size = 0.0139 * rng.uniform(0.7, 1.3, (count, 1))
    corners = np.stack([middle + (s * a + t * b) * size for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))], 1).reshape(-1, 3)
    data = bpy.data.meshes.new(name)
    data.from_pydata(corners.tolist(), [], np.arange(count * 4).reshape(-1, 4).tolist())
    data.materials.append(material)
    return data


def tree(name, x, y, height, width, leaves, rng):
    """`leaves`: one of the crowns, stretched to the height and the width of this tree."""
    bottom = min(3.0, height * 0.42)
    if "size" not in leaves:  # its lowest point, its highest, and its mean width seen from 18 sides
        points = np.empty(3 * len(leaves.vertices), np.float32)
        leaves.vertices.foreach_get("co", points)
        x_y, z = points.reshape(-1, 3)[:, :2], points[2::3]
        turns = np.radians(np.arange(0, 180, 10))
        leaves["size"] = [float(z.min()), float(z.max()), float(np.ptp(x_y @ np.stack([np.cos(turns), np.sin(turns)]), axis=0).mean())]
    low, high, across = leaves["size"]
    wide, tall = width / across, (height - bottom) / (high - low)
    obj = bpy.data.objects.new(name, leaves)
    obj.scale, obj.rotation_euler.z = (wide, wide, tall), rng.uniform(0, math.tau)
    obj.location = (x, y, bottom - low * tall)
    bpy.context.scene.collection.objects.link(obj)
    trunk = bpy.data.meshes.get("Trunk") or _trunk()
    stem = bpy.data.objects.new(f"{name} trunk", trunk)
    stem.scale, stem.location = (0.018 * height, 0.018 * height, (height + bottom) / 2), (x, y, 0)
    bpy.context.scene.collection.objects.link(stem)
    return obj


def _trunk(sides=10):
    ring = [(math.cos(math.tau * i / sides), math.sin(math.tau * i / sides)) for i in range(sides)]
    data = bpy.data.meshes.new("Trunk")
    data.from_pydata([(x, y, 0) for x, y in ring] + [(x / 2, y / 2, 1) for x, y in ring], [], [(i, (i + 1) % sides, sides + (i + 1) % sides, sides + i) for i in range(sides)])
    data.materials.append(kit.material.plastic("#6E6353", roughness=0.9, name="Bark"))
    data.shade_smooth()
    return data
