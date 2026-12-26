"""Five streets, five drivers, one page. Each panel is a flat pane that hands every ray to the eye of its driver (Ray Portal), so all five are one picture,
taken at the same moment. The page is in pixels of a 1080p picture, 1 px = 1 cm.
"""

import math

import bpy
import layout
import street
from mathutils import Vector

from hf_scene import kit
from hf_scene.kit import easing

PAGE = Vector((0, -3000, 0))
LENS, ASIDE = 62, 11.0  # the same view for the five: lens in mm for a width of 36, degrees to the right


def spot(x, y, z=0.0):
    return PAGE + Vector((x / 100, -y / 100, z))


def build(ctx):
    street.read(ctx)
    masks = __import__("json").loads(ctx.asset("data/masks.out.json").read_text())
    look, plan = street.looks(), street.PLAN
    houses = street.scenery(look)
    ahead = Vector((math.cos(math.radians(ASIDE)), -math.sin(math.radians(ASIDE)), -0.012)).normalized()
    right = ahead.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(ahead)
    frames = list(range(ctx.start - 5, ctx.end + 6))
    far = [layout.distance((f - ctx.start) / ctx.fps, plan) for f in frames]
    page = kit.stage.floor("#000000", size=120, z=-0.02)
    page.location = PAGE + Vector((0, 0, -0.02))
    kit.material.assign(page, ink("Page", "#F6F4EF"))
    stop = layout.brake_here(plan)
    wide, high = layout.PANEL
    grown = Vector(spot(0, 0))
    for index, version in enumerate(layout.VERSIONS):
        offset = Vector((0, 400.0 * index, 0))
        handle, child, _ = street.make(version, look)
        handle.location = offset
        street.show(houses, offset)
        left, top = layout.corner(index)
        eye = offset + Vector((0, plan["eye"]["y"], plan["eye"]["height"]))
        pane = plane(f"View {version}", left, top, wide, high, 0.0, portal(version, eye, ahead, right, up, high / wide, frames, far))
        pane.visible_shadow = False

        seen = layout.first_seen(masks, version)
        rim = ink(f"Rim {version}", "#BDB8AE")
        plane(f"Edge {version}", left - 6, top - 6, wide + 12, high + 12, -0.01, rim)
        when = ctx.frame(layout.moment(max(seen, stop)))
        enough = seen >= stop
        after = kit.rgb("#1E8A5B" if enough else "#D2452B")
        color = rim.node_tree.nodes["Emission"].inputs["Color"]
        start = when if enough else when + 12
        easing.animate(color, "default_value", {start - 1: (*kit.rgb("#BDB8AE"), 1), start + 6: (*after, 1)})
        if enough:
            follow(ctx, version, street.child_place(version) + Vector((0, 0, 0.56)), eye - offset, ahead, right, up, left, top, start, frames, far)

    numbers(ctx, frames, far, stop)

    camera = bpy.data.objects.new("Page camera", bpy.data.cameras.new("Page camera"))
    camera.data.type, camera.data.clip_end = "ORTHO", 100
    ctx.scene.collection.objects.link(camera)
    ctx.scene.camera = camera
    left, top = layout.corner(0)
    near = spot(left + wide / 2, top + high / 2, 20)
    away = spot(layout.WIDE / 2, layout.HIGH / 2, 20)
    out, inn = ctx.frame(layout.OUT), ctx.frame(layout.IN)
    path, scale = [], []
    for f in frames:
        t = easing.ease("smoother", (f - out) / (inn - out))
        size = (wide - 6) * (layout.WIDE / (wide - 6)) ** t  # even to the eye: the size changes by the same factor in each moment
        share = (size - (wide - 6)) / (layout.WIDE - (wide - 6))
        path.append(tuple(near.lerp(away, share)))
        scale.append(size / 100)
    easing.bake(camera, "location", frames, path)
    easing.bake(camera.data, "ortho_scale", frames, scale)
    street.daylight(ctx.scene)
    ctx.scene.cycles.transparent_max_bounces = 32
    ctx.scene.render.use_motion_blur = False  # the eyes of the drivers are values of a material


def ink(name, color, strength=1.0):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    glow, end = tree.nodes.new("ShaderNodeEmission"), tree.nodes.new("ShaderNodeOutputMaterial")
    glow.inputs["Color"].default_value = (*kit.rgb(color), 1)
    glow.inputs["Strength"].default_value = strength
    tree.links.new(glow.outputs[0], end.inputs[0])
    return material


def plane(name, left, top, wide, high, z, material):
    data = bpy.data.meshes.new(name)
    w, h = wide / 200, high / 200
    data.from_pydata([(-w, -h, 0), (w, -h, 0), (w, h, 0), (-w, h, 0)], [], [(0, 1, 2, 3)])
    data.uv_layers.new(name="UV").data.foreach_set("uv", [-1, -1, 1, -1, 1, 1, -1, 1])
    data.materials.append(material)
    obj = bpy.data.objects.new(name, data)
    obj.location = spot(left + wide / 2, top + high / 2, z)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def portal(name, eye, ahead, right, up, ratio, frames, far):
    material = bpy.data.materials.new(f"Portal {name}")
    material.use_nodes = True
    tree = material.node_tree
    nodes, links = tree.nodes, tree.links
    nodes.clear()
    uv, split, end, door = (nodes.new(k) for k in ("ShaderNodeUVMap", "ShaderNodeSeparateXYZ", "ShaderNodeOutputMaterial", "ShaderNodeBsdfRayPortal"))
    links.new(uv.outputs[0], split.inputs[0])
    reach = 18 / LENS

    def times(vector, socket, factor):
        node = nodes.new("ShaderNodeVectorMath")
        node.operation, node.inputs[0].default_value = "SCALE", vector * factor
        links.new(socket, node.inputs["Scale"])
        return node.outputs[0]

    def plus(a, b):
        node = nodes.new("ShaderNodeVectorMath")
        links.new(a, node.inputs[0])
        if isinstance(b, Vector):
            node.inputs[1].default_value = b
        else:
            links.new(b, node.inputs[1])
        return node.outputs[0]

    way = plus(plus(times(right, split.outputs[0], reach), times(up, split.outputs[1], reach * ratio)), ahead)
    whole = nodes.new("ShaderNodeVectorMath")
    whole.operation = "NORMALIZE"
    links.new(way, whole.inputs[0])
    where = nodes.new("ShaderNodeCombineXYZ")
    where.inputs[1].default_value, where.inputs[2].default_value = eye.y, eye.z
    easing.bake(where.inputs[0], "default_value", frames, [eye.x - d for d in far])
    links.new(where.outputs[0], door.inputs["Position"])
    links.new(whole.outputs[0], door.inputs["Direction"])
    links.new(door.outputs[0], end.inputs[0])
    return material


def follow(ctx, name, child, eye, ahead, right, up, left, top, start, frames, far):
    """A thin ring around the child, from the moment when half of it is seen."""
    wide, high = layout.PANEL
    ring = kit.stage.torus((0, 0, 0), 0.26, 0.016, sides=96, name=f"Seen {name}")
    kit.material.assign(ring, ink(f"Ring {name}", "#1E8A5B"))
    ring.visible_shadow = False
    places, sizes = [], []
    for f, d in zip(frames, far):
        way = child - Vector((-d, eye.y, eye.z))
        depth = way.dot(ahead)
        u, v = way.dot(right) / depth * LENS / 18, way.dot(up) / depth * LENS / 18
        places.append(tuple(spot(left + wide / 2 * (1 + u), top + high / 2 - wide / 2 * v, 0.03)))
        size = max(0.85 / depth * LENS / 18 * wide / 2 / 100 / 0.26, 0.75)
        sizes.append((size * (1 + 1.6 * (1 - easing.ease("out_cubic", (f - start) / 12))),) * 2 + (1,))
    easing.bake(ring, "location", frames, places)
    easing.bake(ring, "scale", frames, sizes)
    ring.hide_render = True
    ring.keyframe_insert("hide_render", frame=start - 1)
    ring.hide_render = False
    ring.keyframe_insert("hide_render", frame=start)


def numbers(ctx, frames, far, stop):
    """The distance, in the empty place of the page, in whole metres."""
    left, top = layout.corner(5)
    font = bpy.data.fonts.load(str(ctx.font("display")))
    dark = ink("Digits", "#1D2329")
    shown = [f"{d:.0f} m" if d > stop + 0.02 else f"{stop:.0f} m" for d in far]
    for text in dict.fromkeys(shown):
        curve = bpy.data.curves.new(text, "FONT")
        curve.body, curve.font, curve.size, curve.align_y = text, font, 1.75, "TOP"
        curve.materials.append(dark)
        obj = bpy.data.objects.new(text, curve)
        obj.location = spot(left - 4, top + 2, 0.02)
        bpy.context.scene.collection.objects.link(obj)
        last = None
        for f, word in zip(frames, shown):
            hidden = word != text
            if hidden != last:
                obj.hide_render = hidden
                obj.keyframe_insert("hide_render", frame=f)
                last = hidden
