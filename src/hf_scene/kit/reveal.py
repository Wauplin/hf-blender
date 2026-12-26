"""Build-up animations for one object or many.

    reveal.grow(stones, start=101, length=18, stagger=0.8, order="center")
    reveal.assemble(letters, start=101, spread=3)
    reveal.dissolve(vase, start=160, length=40, edge="#FFB454")

`stagger` is the delay in frames from one object to the next. `order`: "given", "center", "left", "bottom", "random".
"""

import math
import random

import bpy
from mathutils import Vector

EASES = {
    "linear": lambda x: x,
    "smooth": lambda x: x * x * (3 - 2 * x),
    "out": lambda x: 1 - (1 - x) ** 4,
    "back": lambda x: 1 + 2.4 * (x - 1) ** 3 + 1.4 * (x - 1) ** 2,
}


def grow(objects, start, length=20, stagger=1.0, order="given", ease="back", seed=0):
    """From nothing to their size. Returns the frame at which the last one is done."""
    for obj, first in _schedule(objects, start, stagger, order, seed):
        size = obj.scale.copy()
        _bake(obj, "scale", first, length, lambda x, s=size: [max(c * x, 1e-4) for c in s], ease)
    return _last(objects, start, length, stagger)


def assemble(objects, start, length=32, stagger=1.0, spread=4.0, spin=180.0, order="random", ease="out", seed=0):
    """Pieces fly in from around and lock into place."""
    rng = random.Random(seed)
    for obj, first in _schedule(objects, start, stagger, order, seed):
        obj.rotation_mode = "XYZ"
        place, turn, size = obj.location.copy(), Vector(obj.rotation_euler), obj.scale.copy()
        away = (
            Vector((rng.gauss(0, 1), rng.gauss(0, 1), abs(rng.gauss(0, 1)))).normalized() * spread * rng.uniform(0.6, 1)
        )
        tilt = Vector([math.radians(rng.uniform(-spin, spin)) for _ in range(3)])
        _bake(obj, "location", first, length, lambda x, p=place, a=away: p + a * (1 - x), ease)
        _bake(obj, "rotation_euler", first, length, lambda x, t=turn, d=tilt: t + d * (1 - x), ease)
        _bake(obj, "scale", first, length, lambda x, s=size: [max(c * min(x * 1.6, 1), 1e-4) for c in s], ease)
    return _last(objects, start, length, stagger)


def drop(objects, start, length=26, stagger=1.0, height=3.0, order="random", seed=0):
    """They fall into place and settle with one small bounce."""

    def fall(x):
        if x < 0.62:
            return 1 - (x / 0.62) ** 2
        y = (x - 0.62) / 0.38
        return 0.07 * 4 * y * (1 - y)

    for obj, first in _schedule(objects, start, stagger, order, seed):
        place, size = obj.location.copy(), obj.scale.copy()
        _bake(obj, "location", first, length, lambda x, p=place: p + Vector((0, 0, height * fall(x))), "linear")
        _bake(obj, "scale", first, 5, lambda x, s=size: [max(c * x, 1e-4) for c in s], "smooth")
    return _last(objects, start, length, stagger)


def draw(curve, start, length=40, ease="smooth"):
    """Draws a curve object (with a bevel) from one end to the other."""
    _bake(curve.data, "bevel_factor_end", start, length, lambda x: [x], ease, single=True)
    return start + length


def dissolve(objects, start, length=40, appear=True, scale=3.0, edge="#FFB454", glow=12.0):
    """A ragged, glowing front eats (or builds, with `appear`) the objects. Changes a copy of their materials."""
    done = {}
    for obj in _listed(objects):
        for slot in obj.material_slots:
            source = slot.material
            if source.name not in done:
                done[source.name] = _dissolving(source, start, length, appear, scale, edge, glow)
            slot.link = "OBJECT"
            slot.material = done[source.name]
    return start + length


def _dissolving(source, start, length, appear, scale, edge, glow):
    material = source.copy()
    tree = material.node_tree
    output = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
    surface = output.inputs["Surface"].links[0].from_socket
    new, link = tree.nodes.new, tree.links.new
    coordinates, noise = new("ShaderNodeTexCoord"), new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = scale, 5
    link(coordinates.outputs["Object"], noise.inputs["Vector"])
    spread = new("ShaderNodeMapRange")  # noise is mostly between 0.3 and 0.7
    spread.inputs["From Min"].default_value, spread.inputs["From Max"].default_value = 0.25, 0.75
    link(noise.outputs[0], spread.inputs["Value"])
    front = new("ShaderNodeValue")  # animated: what is under it is visible
    front.label = "Dissolve"
    gone, near = new("ShaderNodeMath"), new("ShaderNodeMath")
    gone.operation = near.operation = "GREATER_THAN"
    ahead = new("ShaderNodeMath")
    ahead.operation, ahead.inputs[1].default_value = "ADD", 0.045
    link(spread.outputs[0], ahead.inputs[0])
    link(spread.outputs[0], gone.inputs[0])
    link(front.outputs[0], gone.inputs[1])
    link(ahead.outputs[0], near.inputs[0])
    link(front.outputs[0], near.inputs[1])
    light, clear = new("ShaderNodeEmission"), new("ShaderNodeBsdfTransparent")
    light.inputs["Color"].default_value = (*_rgb(edge), 1)
    light.inputs["Strength"].default_value = glow
    rim, hole = new("ShaderNodeMixShader"), new("ShaderNodeMixShader")
    link(near.outputs[0], rim.inputs[0])
    link(surface, rim.inputs[1])
    link(light.outputs[0], rim.inputs[2])
    link(gone.outputs[0], hole.inputs[0])
    link(rim.outputs[0], hole.inputs[1])
    link(clear.outputs[0], hole.inputs[2])
    link(hole.outputs[0], output.inputs["Surface"])
    low, high = -0.05, 1.1
    a, b = (low, high) if appear else (high, low)
    path = front.outputs[0].path_from_id("default_value")
    _bake(tree, path, start, length, lambda x: [a + (b - a) * x], "smooth", single=True)
    return material


def _listed(objects):
    return list(objects) if isinstance(objects, (list, tuple)) else [objects]


def _schedule(objects, start, stagger, order, seed):
    """Pairs each object with its first frame."""
    objects = _listed(objects)
    center = sum((o.location for o in objects), Vector()) / len(objects)
    keys = {
        "given": lambda o: 0,
        "center": lambda o: (o.location - center).length,
        "left": lambda o: o.location.x,
        "bottom": lambda o: o.location.z,
    }
    if order == "random":
        random.Random(seed).shuffle(objects)
    else:
        objects.sort(key=keys[order])
    return [(obj, start + i * stagger) for i, obj in enumerate(objects)]


def _last(objects, start, length, stagger):
    return math.ceil(start + (len(_listed(objects)) - 1) * stagger + length)


def _bake(block, path, start, length, value, ease, single=False):
    """One linear key per frame of `value(eased progress)`, with the layered actions of Blender 5."""
    curve = EASES[ease] if isinstance(ease, str) else ease
    steps = max(int(math.ceil(length)), 1)
    frames = [start + length * i / steps for i in range(steps + 1)]
    values = [value(curve(i / steps)) for i in range(steps + 1)]
    animation = block.animation_data or block.animation_data_create()
    if not animation.action:
        animation.action = bpy.data.actions.new(f"{block.name} action")
    for index in range(len(values[0])):
        ensure = animation.action.fcurve_ensure_for_datablock
        fcurve = ensure(block, path) if single else ensure(block, path, index=index)
        fcurve.keyframe_points.clear()
        fcurve.keyframe_points.add(len(frames))
        fcurve.keyframe_points.foreach_set("co", [x for f, v in zip(frames, values) for x in (f, v[index])])
        fcurve.keyframe_points.foreach_set("interpolation", [1] * len(frames))  # LINEAR
        fcurve.update()


def _rgb(color):
    if not isinstance(color, str):
        return tuple(color)[:3]
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
