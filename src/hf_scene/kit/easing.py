"""Easing curves and keyframes that work with the layered actions of Blender 5.

easing.animate(cube, "location", {101: (0, 0, 0), 131: (0, 0, 2)}, ease="out_back")
easing.animate(material.node_tree.nodes["Emission"].inputs["Strength"], "default_value", {101: 0, 121: 8})
"""

import math

import bpy


def linear(x):
    return x


def smooth(x):
    return x * x * (3 - 2 * x)


def smoother(x):
    """No jump in speed nor in acceleration at both ends."""
    return x**3 * (x * (6 * x - 15) + 10)


def glide(x):
    """Almost constant speed, a little softer at both ends: for camera moves that run through a cut."""
    return 0.65 * x + 0.35 * smooth(x)


def in_cubic(x):
    return x**3


def out_cubic(x):
    return 1 - (1 - x) ** 3


def out_quint(x):
    return 1 - (1 - x) ** 5


def in_out_cubic(x):
    return 4 * x**3 if x < 0.5 else 1 - (2 - 2 * x) ** 3 / 2


def out_back(x):
    """Goes a little too far, then settles."""
    return 1 + 2.4 * (x - 1) ** 3 + 1.4 * (x - 1) ** 2


def out_elastic(x):
    if x in (0, 1):
        return x
    return 2 ** (-10 * x) * math.sin((x * 10 - 0.75) * 2 * math.pi / 3) + 1


def out_bounce(x):
    for limit, shift, base in (
        (1 / 2.75, 0, 0),
        (2 / 2.75, 1.5, 0.75),
        (2.5 / 2.75, 2.25, 0.9375),
        (2, 2.625, 0.984375),
    ):
        if x < limit:
            return 7.5625 * (x - shift / 2.75) ** 2 + base


EASES = {
    f.__name__: f
    for f in (
        linear, smooth, smoother, glide, in_cubic, out_cubic, out_quint, in_out_cubic, out_back, out_elastic, out_bounce
    )
}  # fmt: skip


def ease(name, x):
    """The curve `name` (or a function) at x, held at its ends outside of 0..1."""
    function = EASES[name] if isinstance(name, str) else name
    return function(min(max(x, 0.0), 1.0))


def animate(target, path, keys, ease="smooth"):
    """Animates a property through `{frame: value}`, each step with the easing `ease`. Replaces its earlier animation."""
    curve = EASES[ease] if isinstance(ease, str) else ease
    stops = sorted(keys.items())

    def value(frame):
        if frame <= stops[0][0]:
            return stops[0][1]
        for (a, va), (b, vb) in zip(stops, stops[1:]):
            if frame <= b:
                x = curve((frame - a) / (b - a))
                if hasattr(va, "__len__"):
                    return [p + (q - p) * x for p, q in zip(va, vb)]
                return va + (vb - va) * x
        return stops[-1][1]

    frames = sorted({f for (a, _), (b, _) in zip(stops, stops[1:]) for f in range(int(a), int(b) + 1)} | set(keys))
    bake(target, path, frames, [value(f) for f in frames])


def bake(target, path, frames, values):
    """Writes one key per frame, straight lines between them. `target` is a data-block or anything inside one."""
    fcurves = fcurves_of(target, path, len(values[0]) if hasattr(values[0], "__len__") else 0)
    for index, fcurve in enumerate(fcurves):
        points = fcurve.keyframe_points
        points.clear()
        points.add(len(frames))
        channel = values if len(fcurves) == 1 and not hasattr(values[0], "__len__") else [v[index] for v in values]
        points.foreach_set("co", [x for pair in zip(frames, channel) for x in pair])
        points.foreach_set("interpolation", [1] * len(frames))  # 1 is LINEAR
        fcurve.update()


def fcurves_of(target, path, size=0):
    """The F-curves of a property, created when needed. `size` is the number of channels, 0 for a single value."""
    block = target.id_data
    if target != block:
        path = target.path_from_id(path)
    animation = block.animation_data or block.animation_data_create()
    if not animation.action:
        animation.action = bpy.data.actions.new(f"{block.name} action")
    ensure = animation.action.fcurve_ensure_for_datablock  # makes the slot, layer and strip that Blender 5 wants
    return [ensure(block, path, index=i) for i in range(max(size, 1))]
