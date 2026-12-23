"""Procedural materials: no image, no UV map, they work on any mesh. Sizes are in scene units.

    cube.data.materials.append(material.wood("#8A5A34"))
    material.assign(cube, material.metal("gold", roughness=0.2))
"""

import bpy

METALS = {
    "gold": "#F5C46B", "silver": "#E9E7E2", "copper": "#E9A283", "steel": "#B9BCC0", "aluminium": "#DCDDDF",
    "brass": "#DDB765", "black": "#2B2C30",
}  # fmt: skip


def assign(objects, material):
    """Gives a material to an object or to several, in place of theirs."""
    for obj in objects if isinstance(objects, (list, tuple)) else [objects]:
        obj.data.materials.clear()
        obj.data.materials.append(material)
    return objects


def plastic(color="#E4572E", roughness=0.38, name="Plastic"):
    """Matte, with a hint of skin texture so that highlights do not look computed."""
    material, tree, shader = _new(name, color, roughness=roughness)
    _bump(tree, shader, _noise(tree, 180, 2), 0.02, 0.01)
    return material


def ceramic(color="#F2EDE4", roughness=0.25, name="Ceramic"):
    """Glazed clay: a rough body under a clear coat."""
    material, tree, shader = _new(name, color, roughness=0.6, coat_weight=1.0, coat_roughness=roughness * 0.4)
    _bump(tree, shader, _noise(tree, 2.5, 2), 0.06, 0.05)
    return material


def metal(kind="steel", roughness=0.25, brushed=0.0, name="Metal"):
    """`kind` is a name of METALS or a colour. `brushed` (0..1) stretches the highlights and adds fine lines."""
    material, tree, shader = _new(name, METALS.get(kind, kind), metallic=1.0, roughness=roughness)
    smudges = _noise(tree, 6, 4)
    _link_range(tree, smudges, shader.inputs["Roughness"], roughness * 0.8, min(roughness * 1.25, 1))
    if brushed:
        shader.inputs["Anisotropic"].default_value = 0.8 * brushed
        lines = _noise(tree, 40, 3, stretch=(1, 1, 60))
        _bump(tree, shader, lines, 0.12 * brushed, 0.01)
    return material


def glass(color="#FFFFFF", roughness=0.0, ior=1.47, name="Glass"):
    material, _, _ = _new(name, color, roughness=roughness, transmission_weight=1.0, ior=ior)
    return material


def wood(color="#9A6A42", scale=1.0, roughness=0.45, axis="X", name="Wood"):
    """Growth rings around an axis beside the object, long fibres along it. `axis` is the direction of the trunk."""
    material, tree, shader = _new(name, color, roughness=roughness)
    along = {"X": 0, "Y": 1, "Z": 2}[axis]
    stretch = lambda amount: tuple(amount if i == along else 1.0 for i in range(3))  # noqa: E731
    shifted = tree.nodes.new("ShaderNodeMapping")  # the heart of the trunk is outside of the piece
    shifted.inputs["Location"].default_value = tuple(0.0 if i == along else 0.9 + 0.4 * i for i in range(3))
    shifted.inputs["Scale"].default_value = stretch(0.15)
    tree.links.new(_coordinates(tree), shifted.inputs["Vector"])
    rings = tree.nodes.new("ShaderNodeTexWave")
    rings.wave_type, rings.rings_direction, rings.wave_profile = "RINGS", axis, "SIN"
    for socket, value in (("Scale", 1.3 * scale), ("Distortion", 3.5), ("Detail", 2.0), ("Detail Scale", 0.8)):
        rings.inputs[socket].default_value = value
    tree.links.new(shifted.outputs[0], rings.inputs["Vector"])
    fibre = _noise(tree, 22 * scale, 5, stretch=stretch(0.05))
    grain = _mix(tree, rings.outputs["Fac"], fibre, 0.5)
    stops = [(0.2, _shift(color, 0.5)), (0.5, color), (0.85, _shift(color, 1.2))]
    tree.links.new(_ramp(tree, grain, stops), shader.inputs["Base Color"])
    _link_range(tree, fibre, shader.inputs["Roughness"], roughness * 0.8, min(roughness * 1.4, 1))
    _bump(tree, shader, fibre, 0.12, 0.01)
    return material


def fabric(color="#3F6C6A", scale=1.0, name="Fabric"):
    """A woven cloth with the soft edge light of fibres."""
    material, tree, shader = _new(name, color, roughness=0.9, sheen_weight=0.6, sheen_roughness=0.4)
    weave = None
    for direction in ("X", "Y", "Z"):
        thread = tree.nodes.new("ShaderNodeTexWave")
        thread.bands_direction = direction
        thread.inputs["Scale"].default_value = 28 * scale
        thread.inputs["Distortion"].default_value = 0.6
        tree.links.new(_coordinates(tree), thread.inputs["Vector"])
        weave = thread.outputs["Fac"] if weave is None else _mix(tree, weave, thread.outputs["Fac"], 0.5)
    worn = _mix(tree, weave, _noise(tree, 5 * scale, 4), 0.35)
    tree.links.new(
        _ramp(tree, worn, [(0.25, _shift(color, 0.55)), (0.75, _shift(color, 1.2))]), shader.inputs["Base Color"]
    )
    _bump(tree, shader, weave, 0.35, 0.01)
    return material


def concrete(color="#A9A49B", scale=1.0, name="Concrete"):
    """Cloudy stains, fine sand and a few pores."""
    material, tree, shader = _new(name, color, roughness=0.85)
    clouds, sand = _noise(tree, 1.3 * scale, 6), _noise(tree, 45 * scale, 4)
    tone = _mix(tree, clouds, sand, 0.3)
    tree.links.new(
        _ramp(tree, tone, [(0.3, _shift(color, 0.68)), (0.7, _shift(color, 1.15))]), shader.inputs["Base Color"]
    )
    pores = tree.nodes.new("ShaderNodeTexVoronoi")
    pores.inputs["Scale"].default_value = 9 * scale
    tree.links.new(_coordinates(tree), pores.inputs["Vector"])
    holes = _ramp(tree, pores.outputs["Distance"], [(0.05, (0, 0, 0)), (0.12, (1, 1, 1))])
    _bump(tree, shader, _mix(tree, holes, sand, 0.4), 0.3, 0.02)
    return material


def paper(color="#F3EFE7", name="Paper"):
    """Fibrous and matte; light goes through a little."""
    material, tree, shader = _new(name, color, roughness=0.95, subsurface_weight=0.08, specular_ior_level=0.2)
    fibre = _noise(tree, 60, 6, stretch=(1, 0.5, 1))
    _bump(tree, shader, fibre, 0.12, 0.01)
    return material


def glow(color="#FFB454", strength=6.0, name="Glow"):
    """A light source. `strength` 1 shows the colour as it is, more spills light around."""
    material, tree, shader = _new(name, "#000000", roughness=1.0)
    shader.inputs["Emission Color"].default_value = (*_rgb(color), 1)
    shader.inputs["Emission Strength"].default_value = strength
    return material


def water(color="#2E6F7E", scale=1.0, waves=0.35, speed=1.0, name="Water"):
    """Clear water with ripples that move with the scene time. Put it on a surface, with something under it."""
    material, tree, shader = _new(name, color, roughness=0.02, transmission_weight=0.9, ior=1.333)
    fps = bpy.context.scene.render.fps
    heights = []
    for size, rate, detail in ((1.1, 0.35, 2), (4.0, 0.8, 3)):
        ripple = tree.nodes.new("ShaderNodeTexNoise")
        ripple.noise_dimensions = "4D"
        ripple.inputs["Scale"].default_value = size * scale
        ripple.inputs["Detail"].default_value = detail
        time = ripple.inputs["W"].driver_add("default_value").driver
        time.expression = f"frame*{rate * speed / fps:.6f}"
        tree.links.new(_coordinates(tree), ripple.inputs["Vector"])
        heights.append(ripple.outputs[0])
    _bump(tree, shader, _mix(tree, *heights, 0.35), waves, 0.3)
    return material


# --- node helpers -----------------------------------------------------------------------------------------------------


def _new(name, color, **inputs):
    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    shader = tree.nodes.new("ShaderNodeBsdfPrincipled")
    tree.links.new(shader.outputs[0], output.inputs["Surface"])
    shader.inputs["Base Color"].default_value = (*_rgb(color), 1)
    names = {socket.name.lower().replace(" ", "_"): socket for socket in shader.inputs}
    for key, value in inputs.items():
        names[key].default_value = value
    material.diffuse_color = (*_rgb(color), 1)  # what a Workbench animatic shows
    return material, tree, shader


def _coordinates(tree, stretch=None):
    """Object coordinates, so that textures stick to moving things and need no UV map."""
    source = tree.nodes.get("Coordinates") or tree.nodes.new("ShaderNodeTexCoord")
    source.name = "Coordinates"
    if not stretch:
        return source.outputs["Object"]
    mapping = tree.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = stretch
    tree.links.new(source.outputs["Object"], mapping.inputs["Vector"])
    return mapping.outputs[0]


def _noise(tree, scale, detail, stretch=None):
    node = tree.nodes.new("ShaderNodeTexNoise")
    node.inputs["Scale"].default_value = scale
    node.inputs["Detail"].default_value = detail
    tree.links.new(_coordinates(tree, stretch), node.inputs["Vector"])
    return node.outputs[0]


def _ramp(tree, value, stops):
    node = tree.nodes.new("ShaderNodeValToRGB")
    elements = node.color_ramp.elements
    while len(elements) < len(stops):
        elements.new(0.5)
    for element, (position, color) in zip(elements, stops):
        element.position, element.color = position, (*_rgb(color), 1)
    tree.links.new(value, node.inputs[0])
    return node.outputs[0]


def _mix(tree, a, b, share):
    node = tree.nodes.new("ShaderNodeMix")  # its first inputs are the float ones: Factor, A, B
    node.inputs[0].default_value = share
    tree.links.new(a, node.inputs[2])
    tree.links.new(b, node.inputs[3])
    return node.outputs[0]


def _link_range(tree, value, socket, low, high):
    node = tree.nodes.new("ShaderNodeMapRange")
    node.inputs["To Min"].default_value, node.inputs["To Max"].default_value = low, high
    tree.links.new(value, node.inputs["Value"])
    tree.links.new(node.outputs[0], socket)


def _bump(tree, shader, height, strength, distance):
    node = tree.nodes.new("ShaderNodeBump")
    node.inputs["Strength"].default_value = strength
    node.inputs["Distance"].default_value = distance
    tree.links.new(height, node.inputs["Height"])
    tree.links.new(node.outputs[0], shader.inputs["Normal"])


def _shift(color, factor):
    return tuple(min(c * factor, 1.0) for c in _rgb(color))


def _rgb(color):
    """A "#RRGGBB" colour as seen on screen -> linear RGB."""
    if not isinstance(color, str):
        return tuple(color)[:3]
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
