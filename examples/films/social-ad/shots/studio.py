"""Light of the whole film. The softboxes are painted in the world, so EEVEE and Cycles reflect the same ones."""

import math

import bpy
from mathutils import Vector
from shapes import Nodes, rgb


def world(backdrop, glow=None, boxes=(), fill=0.34, tint=None, center=(0.5, 0.52), reach=0.75, horizon=0.45):
    """`backdrop` and `glow` are what the camera sees: a colour, lighter around `center`.

    `boxes` are the softboxes that light and reflections see: (azimuth, elevation, half width, half height, strength,
    colour), in degrees. Azimuth 0 is behind the camera, 90 on the right, 180 behind the subject.
    """
    scene = bpy.context.scene
    data = scene.world or bpy.data.worlds.new("World")
    scene.world = data
    if data.node_tree is None:
        data.use_nodes = True
    data.node_tree.nodes.clear()
    n = Nodes(data.node_tree)
    way = n("ShaderNodeTexCoord", out="Generated")
    height = n("ShaderNodeSeparateXYZ", {0: way}, out=2)
    room = rgb(tint) if tint else tuple(0.80 + 0.20 * c for c in rgb(backdrop))
    base = n.mix(n.ramp(height, -0.5, 0.9, smooth=True), tuple(c * fill * 0.45 for c in room), tuple(c * fill for c in room))
    if horizon:  # a band of backdrop colour at eye level, as in a real cove
        band = n.math("SUBTRACT", 1.0, n.ramp(n.math("ABSOLUTE", height), 0.02, 0.34, smooth=True))
        base = n.mix(n.math("MULTIPLY", band, horizon), base, tuple(0.55 * c for c in rgb(backdrop)))
    light = base
    for azimuth, elevation, wide, tall, strength, color in boxes:
        az, el = math.radians(azimuth), math.radians(elevation)
        forward = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
        right = Vector((math.cos(az), math.sin(az), 0))
        up = right.cross(forward) * -1
        depth = n("ShaderNodeVectorMath", {0: way, 1: forward}, out="Value", operation="DOT_PRODUCT")
        safe = n.math("MAXIMUM", depth, 0.001)
        mask = n.math("GREATER_THAN", depth, 0.02)
        for axis, half in ((right, wide), (up, tall)):
            along = n("ShaderNodeVectorMath", {0: way, 1: axis}, out="Value", operation="DOT_PRODUCT")
            ratio = n.math("ABSOLUTE", n.math("DIVIDE", along, safe))
            edge = math.tan(math.radians(half))
            mask = n.math("MULTIPLY", mask, n.ramp(ratio, edge * 1.06, edge * 0.80, smooth=True))
        lit = tuple(c * strength for c in rgb(color))
        light = n("ShaderNodeMix", out=None, data_type="RGBA", blend_type="ADD")
        n.put(light.inputs[0], mask)
        n.put(light.inputs[6], base)
        n.put(light.inputs[7], lit)
        base = light = light.outputs[2]
    window = n("ShaderNodeTexCoord", out="Window")
    split = n("ShaderNodeSeparateXYZ", {0: window}, out=None).outputs
    aspect = scene.render.resolution_x / scene.render.resolution_y
    dx = n.math("MULTIPLY", n.math("SUBTRACT", split[0], center[0]), min(aspect, 1.0) if aspect < 1 else 1.0)
    dy = n.math("DIVIDE", n.math("SUBTRACT", split[1], center[1]), 1.0 if aspect < 1 else aspect)
    away = n.math("SQRT", n.math("ADD", n.math("MULTIPLY", dx, dx), n.math("MULTIPLY", dy, dy)))
    seen = n.mix(n.ramp(away, 0.0, reach, smooth=True), rgb(glow or backdrop), rgb(backdrop))
    path = n("ShaderNodeLightPath", out=None).outputs  # what is seen through ice and drops is the backdrop too
    camera = path["Is Camera Ray"]
    if scene.render.engine == "CYCLES":  # EEVEE says yes to both for reflections too, and metals turn blue
        camera = n.math("MAXIMUM", camera, n.math("MULTIPLY", path["Is Transmission Ray"], 0.6))
    shade = n("ShaderNodeBackground", {"Color": n.mix(camera, light, seen), "Strength": 1.0})
    n.put(n("ShaderNodeOutputWorld", out=None).inputs[0], shade)
    data.cycles.sampling_method, data.cycles.sample_map_resolution = "MANUAL", 1024
    return data


# Two tall strips draw the edges of a cylinder, one large soft key gives it volume, a top light for lids and liquids.
PRODUCT = (
    (-60, 12, 11, 48, 4.6, "#FFFFFF"),
    (74, 8, 6, 52, 7.0, "#FFF7EC"),
    (0, 66, 44, 30, 1.7, "#FFFFFF"),
    (-150, 22, 14, 42, 4.2, "#FFFFFF"),
    (142, 20, 9, 42, 5.0, "#FFFFFF"),
)


def setup(ctx, backdrop, glow=None, boxes=PRODUCT, exposure=0.0, sun=None, power=1.0, fill=0.34, **options):
    """World, view transform and one hard light for crisp shadows. `power` scales all the light, not the backdrop."""
    boxes = [(*box[:4], box[4] * power, box[5]) for box in boxes]
    world(backdrop, glow, boxes, fill * power, **options)
    ctx.kit.render.color("Khronos PBR Neutral", "None", exposure)
    if ctx.engine == "eevee":
        eevee = ctx.scene.eevee
        eevee.ray_tracing_options.resolution_scale = "1"
        eevee.ray_tracing_options.trace_max_roughness = 0.35
        eevee.use_fast_gi = True
        eevee.shadow_step_count = 6
    if sun:
        ctx.kit.light.sun(*sun[:2], sun[2] * power, *sun[3:])


SKY = ("#16A6EE", "#6CD2FF")
SUN = (42, -52, 1.9, "#FFF1DC", 4)


def shaken(point, hits, size=0.05, fps=30):
    """A camera target that jolts at each (frame, strength) and calms down within a third of a second."""
    base = Vector(point)

    def target(frame):
        jolt = Vector((0, 0, 0))
        for at, strength in hits:
            t = (frame - at) / fps
            if 0 <= t < 0.6:
                fade = size * strength * math.exp(-t * 9)
                jolt += Vector((math.sin(t * 61) * 0.6, 0, math.cos(t * 47))) * fade
        return base + jolt

    return target
