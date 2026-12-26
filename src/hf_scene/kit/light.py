"""Light setups. Each returns its lights, so that you can move or dim them. Sizes are for a subject about 2 units tall.

light.studio(target=(0, 0, 1), scale=1.5)      # scale: your subject compared to 2 units
light.golden_hour()
"""

import math

import bpy
from mathutils import Vector


def area(name, location, target, power, size=2.0, size_y=None, color=(1, 1, 1), spread=180.0, scene=None):
    """A soft rectangular light aimed at a point. Power in watts."""
    data = bpy.data.lights.new(name, "AREA")
    data.energy, data.color = power, _rgb(color)
    data.shape, data.size, data.size_y = "RECTANGLE", size, size_y or size
    data.spread = math.radians(spread)
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    (scene or bpy.context.scene).collection.objects.link(obj)
    return obj


def studio(target=(0, 0, 1), scale=1.0, power=1.0, warmth=0.15, ambient=0.25):
    """Three points: a large soft key from the left, a weak fill, a crisp rim that lifts the subject off the back."""
    x, y, z = target
    warm, cool = (1, 1 - 0.25 * warmth, 1 - 0.6 * warmth), (1 - 0.5 * warmth, 1 - 0.2 * warmth, 1)
    watts = power * scale * scale
    background((0.8, 0.85, 1.0), ambient)
    return [
        area("Key", (x - 4 * scale, y - 4 * scale, z + 4 * scale), target, 650 * watts, 3 * scale, color=warm),
        area("Fill", (x + 5 * scale, y - 3.5 * scale, z + 1 * scale), target, 130 * watts, 4 * scale, color=cool),
        area("Rim", (x + 2.6 * scale, y + 4.5 * scale, z + 3.6 * scale), target, 520 * watts, 1.4 * scale, color=cool),
    ]


def softbox(target=(0, 0, 1), scale=1.0, power=1.0, strips=True):
    """One huge light overhead, plus two tall strips which draw clean lines on glossy things."""
    x, y, z = target
    background((1, 1, 1), 0.2)
    lights = [area("Top", (x, y - 0.8 * scale, z + 4.5 * scale), target, 700 * power * scale**2, 5 * scale)]
    if strips:
        for side in (-1, 1):
            place = (x + side * 4.2 * scale, y - 1.2 * scale, z + 0.6 * scale)
            lights.append(area(f"Strip {side}", place, target, 200 * power * scale**2, 0.7 * scale, 5 * scale))
    return lights


def sun(elevation=35.0, rotation=-40.0, strength=4.0, color=(1, 0.96, 0.9), softness=1.0):
    """Angles in degrees. Rotation 0 shines from the camera side (-Y), 90 from the right. Softness: the sun's diameter."""
    data = bpy.data.lights.new("Sun", "SUN")
    data.energy, data.color, data.angle = strength, _rgb(color), math.radians(softness)
    obj = bpy.data.objects.new("Sun", data)
    turn, up = math.radians(rotation), math.radians(elevation)
    source = Vector((math.sin(turn) * math.cos(up), -math.cos(turn) * math.cos(up), math.sin(up)))
    obj.rotation_euler = source.to_track_quat("Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(obj)
    return obj


def golden_hour(rotation=125.0, elevation=9.0, strength=1.0):
    """Low warm sun behind the subject, cool sky in the shadows."""
    gradient_sky(horizon="#FFC48A", zenith="#5B7FB5", strength=0.55 * strength, sharpness=0.45)
    return [sun(elevation, rotation, 6.5 * strength, (1.0, 0.62, 0.32), softness=1.5)]


def night_neon(left="#FF3D81", right="#28E0D2", target=(0, 0, 1), scale=1.0, power=1.0):
    """Two coloured tubes in the dark, and a small cold top light that keeps the shape readable."""
    x, y, z = target
    background("#0B0F22", 0.12)
    watts = power * scale * scale
    return [
        area(
            "Neon left",
            (x - 3.6 * scale, y - 0.6 * scale, z + 0.8 * scale),
            target,
            420 * watts,
            0.35 * scale,
            4 * scale,
            left,
        ),
        area(
            "Neon right",
            (x + 3.6 * scale, y + 0.4 * scale, z + 0.8 * scale),
            target,
            420 * watts,
            0.35 * scale,
            4 * scale,
            right,
        ),
        area("Moon", (x, y + 1.5 * scale, z + 5 * scale), target, 90 * watts, 2 * scale, color="#9DB4FF"),
    ]


def sky(elevation=25.0, rotation=40.0, strength=0.12, haze=1.0):
    """The physical sky of Blender with its sun. Lower the strength (or the exposure): it is as bright as the real one."""
    world, tree = _world()
    node = tree.nodes.new("ShaderNodeTexSky")
    node.sky_type = "MULTIPLE_SCATTERING"
    node.sun_elevation, node.sun_rotation = math.radians(elevation), math.radians(180 + rotation)
    node.aerosol_density = haze
    shade = tree.nodes.new("ShaderNodeBackground")
    shade.inputs["Strength"].default_value = strength
    tree.links.new(node.outputs["Color"], shade.inputs["Color"])
    tree.links.new(shade.outputs[0], tree.nodes["World Output"].inputs["Surface"])
    return world


def background(color=(0.05, 0.05, 0.06), strength=1.0):
    """The same light from everywhere."""
    world, tree = _world()
    node = tree.nodes.new("ShaderNodeBackground")
    node.inputs["Color"].default_value = (*_rgb(color), 1)
    node.inputs["Strength"].default_value = strength
    tree.links.new(node.outputs[0], tree.nodes["World Output"].inputs["Surface"])
    return world


def gradient_sky(horizon="#F6D9C2", zenith="#7FA3D1", strength=1.0, sharpness=0.6):
    """A clean two-colour sky, for stylised scenes. A higher sharpness lets the horizon colour rise higher."""
    world, tree = _world()
    nodes, links = tree.nodes, tree.links
    coordinates = nodes.new("ShaderNodeTexCoord")
    split = nodes.new("ShaderNodeSeparateXYZ")
    height = nodes.new("ShaderNodeMath")
    height.operation, height.use_clamp = "POWER", True
    height.inputs[1].default_value = sharpness
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].color = (*_rgb(horizon), 1)
    ramp.color_ramp.elements[1].color = (*_rgb(zenith), 1)
    shade = nodes.new("ShaderNodeBackground")
    shade.inputs["Strength"].default_value = strength
    clamp = nodes.new("ShaderNodeClamp")
    links.new(coordinates.outputs["Generated"], split.inputs[0])
    links.new(split.outputs["Z"], clamp.inputs["Value"])
    links.new(clamp.outputs[0], height.inputs[0])
    links.new(height.outputs[0], ramp.inputs[0])
    links.new(ramp.outputs[0], shade.inputs["Color"])
    links.new(shade.outputs[0], nodes["World Output"].inputs["Surface"])
    return world


def _world():
    """An empty world of the scene, with only its output node."""
    world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    world.node_tree.nodes.clear()
    output = world.node_tree.nodes.new("ShaderNodeOutputWorld")
    output.name = "World Output"
    return world, world.node_tree


def _rgb(color):
    """A "#RRGGBB" colour as seen on screen -> linear RGB."""
    if not isinstance(color, str):
        return tuple(color)[:3]
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
