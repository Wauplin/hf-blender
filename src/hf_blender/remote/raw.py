"""Makes any scene cheap: the raw look of a draft, where only cameras, movements, objects, colours and text matter.

    from hf_blender.remote import raw
    report = raw.make_raw(scene)            # {"look", "engine", "samples", "notes"}; look: a key of LOOKS

Runs inside Blender, once, after the scene is built or opened. It changes the scene for good: never call it before a final.
Gone: fog and smoke, bounces, ray tracing, depth of field, motion blur, caustics, compositing, fine subdivision. Kept: cameras,
animation, colours, textures, emissive things, frame range, size, and the stamp note in which a film records its anchors.
A fill light replaces the bounces, so that a room stays readable. What cannot be simplified is skipped, never an error.

For blender_host.py:
- call it in `load`, after the last `apply_settings`, `check_scene` included, and before `select_device`. Afterwards the engine and
  the samples are those of the look: do not apply `engine`, `samples`, `noise_threshold` or `denoiser` again (size and fps are fine);
- the look `workbench` sets the engine BLENDER_WORKBENCH, which `ENGINES` and the test of `check_scene` do not know. It draws
  with the graphics device like EEVEE: `select_device` already treats every engine but Cycles that way. It has no samples: report
  `report["samples"]` instead of reading them from the scene, and do not probe it with fewer samples;
- on a CPU job, `select_device` needs `allow_cpu=True` for every look (Cycles, or EEVEE and Workbench on Mesa's llvmpipe);
- `report["look"]` and `report["engine"]` may differ from the look asked: a toon scene stays in EEVEE, whatever was asked;
- `report["notes"]` says in words what was hidden: worth showing, a film about smoke has a draft without its subject.
"""

import bpy
from mathutils import Vector

LOOKS = {
    "workbench": {"engine": "BLENDER_WORKBENCH", "samples": 8},  # no light at all: solid colours and outlines
    "eevee": {"engine": "BLENDER_EEVEE", "samples": 8, "shadows": True},
    "eevee-flat": {"engine": "BLENDER_EEVEE", "samples": 8, "shadows": False},
    "cycles": {"engine": "CYCLES", "samples": 4, "denoise": True},
    "cycles-fast": {"engine": "CYCLES", "samples": 2, "denoise": True},  # for CPU jobs, up to twice as fast there
    "cycles-noisy": {"engine": "CYCLES", "samples": 16, "denoise": False},
}
DEFAULT = "cycles"
FILL = 0.25  # light that reaches every surface, once exposed: a white wall in full shadow is a quarter of white
SUBDIVISIONS = 2
GLASS_ALPHA = 0.6  # glass becomes tinted and see-through in the engines that do not trace rays
GREY = (0.5, 0.5, 0.5)
GLASS_NODES = ("ShaderNodeBsdfGlass", "ShaderNodeBsdfRefraction")
COSTLY_INPUTS = ("Subsurface Weight", "Coat Weight", "Sheen Weight", "Thin Film Thickness")


def make_raw(scene, look: str | None = None, samples: int | None = None) -> dict:
    look = look or DEFAULT
    notes: list[str] = []
    if LOOKS[look]["engine"] == "CYCLES" and any(_only_eevee(m.node_tree) for m in bpy.data.materials):
        look, samples = "eevee", None
        notes.append("look eevee: a material uses Shader to RGB, which Cycles draws black")
    settings = LOOKS[look]
    engine, samples = settings["engine"], samples or settings["samples"]

    def attempt(step, *args):
        """A scene can hold anything: a part that resists stays as it is."""
        try:
            return step(*args)
        except Exception as error:
            notes.append(f"{step.__name__} skipped: {error}")

    attempt(_strip_render, scene)
    attempt(_simplify, scene)
    fogs = {m for m in bpy.data.materials if attempt(_strip_volume, m.node_tree)}
    for material in fogs:
        attempt(_see_through, material)
    if scene.world and attempt(_strip_volume, scene.world.node_tree) is not None:
        notes.append("fog of the world removed")
    glass = {m for m in bpy.data.materials if attempt(_is_glass, m)}
    hidden = [o.name for o in scene.objects if attempt(_hide_or_lighten, o, fogs, glass)]
    if hidden:
        notes.append(
            f"fog or smoke hidden: {', '.join(hidden[:5])}{f' and {len(hidden) - 5} more' if len(hidden) > 5 else ''}"
        )
    for material in bpy.data.materials:
        attempt(_cheap_material, material, engine, material in glass)

    scene.render.engine = engine
    if engine == "CYCLES":
        attempt(_cycles, scene, samples, settings["denoise"])
    elif engine == "BLENDER_EEVEE":
        attempt(_eevee, scene, samples, settings["shadows"])
    else:
        attempt(_workbench, scene, samples)
        for material in bpy.data.materials:
            if material not in fogs:
                attempt(_solid_colour, material)
    return {"look": look, "engine": engine, "samples": samples, "notes": notes}


# ---- what every look loses


def _set(owner, **values) -> None:
    """Sets the properties that this version of Blender has."""
    for name, value in values.items():
        try:
            setattr(owner, name, value)
        except (AttributeError, TypeError, ValueError):
            pass


def _strip_render(scene) -> None:
    _set(scene.render, use_motion_blur=False, use_compositing=False, use_freestyle=False, use_persistent_data=True)
    for camera in bpy.data.cameras:
        _set(camera.dof, use_dof=False)
    for layer in scene.view_layers:
        _set(layer, samples=0)  # it would win over the samples of the scene


def _simplify(scene) -> None:
    render = scene.render
    levels = min(render.simplify_subdivision_render, SUBDIVISIONS) if render.use_simplify else SUBDIVISIONS
    hairs = min(render.simplify_child_particles_render, 0.5) if render.use_simplify else 0.5
    _set(
        render,
        use_simplify=True,
        simplify_subdivision_render=levels,
        simplify_child_particles_render=hairs,
        simplify_volumes=0.0,
    )
    for item in bpy.data.objects:
        for modifier in item.modifiers:
            if modifier.type == "SUBSURF":
                _set(modifier, use_adaptive_subdivision=False)


def _outputs(tree) -> list:
    return [n for n in tree.nodes if n.type in ("OUTPUT_MATERIAL", "OUTPUT_WORLD")] if tree else []


def _strip_volume(tree) -> bool | None:
    """Unlinks the volume. True: nothing else was there, the thing was fog. None: there was no volume."""
    found = only = None
    for output in _outputs(tree):
        if output.inputs["Volume"].is_linked:
            found, only = True, not output.inputs["Surface"].is_linked
            for link in list(output.inputs["Volume"].links):
                tree.links.remove(link)
    return only if found else None


def _see_through(material) -> None:
    """Without a volume nor a surface, a material is black: make it invisible."""
    tree = material.node_tree
    clear = tree.nodes.new("ShaderNodeBsdfTransparent")
    for output in _outputs(tree):
        tree.links.new(clear.outputs[0], output.inputs["Surface"])
    _set(material, surface_render_method="BLENDED", diffuse_color=(0, 0, 0, 0))


def _materials(item) -> list:
    return [slot.material for slot in item.material_slots if slot.material]


def _hide_or_lighten(item, fogs: set, glass: set) -> bool:
    """Hides what is only fog. Glass stops casting a shadow: it would be black without caustics, and close the windows."""
    worn = _materials(item)
    if item.type == "VOLUME" or (worn and all(m in fogs for m in worn)):
        item.hide_render = True
        return True
    if worn and all(m in glass for m in worn):
        item.visible_shadow = False
    return False


# ---- materials


def _only_eevee(tree, depth: int = 0) -> bool:
    """Toon materials: a node of EEVEE that Cycles does not have, node groups included."""
    return any(
        node.bl_idname == "ShaderNodeShaderToRGB"
        or (node.type == "GROUP" and depth < 5 and _only_eevee(node.node_tree, depth + 1))
        for node in (tree.nodes if tree else ())
    )


def _is_glass(material) -> bool:
    for output in _outputs(material.node_tree):
        for shader in _shaders(output.inputs["Surface"]):
            if shader.bl_idname in GLASS_NODES or _value(shader, "Transmission Weight", 0) > 0.5:
                return True
    return False


def _shaders(socket, seen=None) -> list:
    """The shader nodes behind a socket, in this node tree."""
    seen = set() if seen is None else seen
    found = []
    for link in socket.links:
        node = link.from_node
        if node.name in seen:
            continue
        seen.add(node.name)
        behind = [i for i in node.inputs if i.type == "SHADER"]
        found += [s for i in behind for s in _shaders(i, seen)] if behind else [node]
    return found


def _value(node, name: str, default):
    """The value of an input that nothing drives."""
    socket = node.inputs.get(name)
    return default if socket is None or socket.is_linked else socket.default_value


def _cheap_material(material, engine: str, glass: bool) -> None:
    tree = material.node_tree
    for node in list(tree.nodes) if tree else ():
        for name in COSTLY_INPUTS:
            socket = node.inputs.get(name)
            if socket is not None:
                for link in list(socket.links):
                    tree.links.remove(link)
                socket.default_value = 0.0
    if not glass or engine == "CYCLES":
        return
    # Without rays, glass is a tinted, see-through surface: one shader in place of all of them.
    for output in _outputs(tree):
        colour = _mean([_shader_colour(shader, tree)[:3] for shader in _shaders(output.inputs["Surface"])])
        mix, clear, tint = (
            tree.nodes.new(f"ShaderNode{name}") for name in ("MixShader", "BsdfTransparent", "BsdfDiffuse")
        )
        mix.inputs[0].default_value = GLASS_ALPHA
        tint.inputs["Color"].default_value = (*colour, 1.0)
        tree.links.new(clear.outputs[0], mix.inputs[1])
        tree.links.new(tint.outputs[0], mix.inputs[2])
        tree.links.new(mix.outputs[0], output.inputs["Surface"])
    _set(material, surface_render_method="BLENDED", use_transparency_overlap=False)


# ---- the three engines


def _exposed(scene) -> float:
    """How much of the fill the scene needs, so that it looks the same whatever the exposure."""
    return FILL / 2**scene.view_settings.exposure


def _cycles(scene, samples: int, denoise: bool) -> None:
    cycles = scene.cycles
    _set(cycles, samples=samples, use_adaptive_sampling=False, time_limit=0.0, use_denoising=denoise)
    _set(cycles, denoiser="OPENIMAGEDENOISE", denoising_input_passes="RGB_ALBEDO_NORMAL")
    _set(cycles, denoising_prefilter="FAST", denoising_quality="FAST")
    # Mirrors and glass need a few bounces, or they are black. Diffuse light has none.
    _set(
        cycles,
        max_bounces=4,
        diffuse_bounces=0,
        glossy_bounces=1,
        transmission_bounces=4,
        volume_bounces=0,
        transparent_max_bounces=8,
    )
    _set(
        cycles,
        caustics_reflective=False,
        caustics_refractive=False,
        sample_clamp_direct=10.0,
        sample_clamp_indirect=3.0,
    )
    _set(cycles, use_guiding=False, use_animated_seed=False, texture_limit_render="2048")
    # Ambient light, darker in corners, in place of the bounces: one short ray.
    _set(cycles, use_fast_gi=True, fast_gi_method="ADD")
    if scene.world is None:
        scene.world = bpy.data.worlds.new("draft")
        _set(scene.world, color=(0, 0, 0))
    film = max(getattr(cycles, "film_exposure", 1.0), 1e-3)
    _set(scene.world.light_settings, ao_factor=_exposed(scene) / film, distance=_size(scene) / 20)


def _size(scene) -> float:
    """A length on the scale of the scene: the median distance of its objects from the camera."""
    camera = scene.camera or next((o for o in scene.objects if o.type == "CAMERA"), None)
    centre = camera.matrix_world.translation if camera else Vector()
    far = sorted((o.matrix_world.translation - centre).length for o in scene.objects if o.type == "MESH")
    return max(far[len(far) // 2], 0.01) if far else 10.0


def _eevee(scene, samples: int, shadows: bool) -> None:
    _set(scene.eevee, taa_render_samples=samples, use_raytracing=False, use_fast_gi=False, use_shadows=shadows)
    _set(scene.eevee, shadow_ray_count=1, shadow_step_count=2, shadow_resolution_scale=0.5)
    _set(scene.eevee, use_volumetric_shadows=False, volumetric_samples=1, use_overscan=False)
    if scene.world:
        _dim_world(scene.world.node_tree, 1 / 2**scene.view_settings.exposure)
    # Suns without shadows nor highlights, from above, below and two sides: every surface gets some light, unevenly.
    for name, direction, share in (
        ("top", (0.3, 0.2, -1), 1.0),
        ("floor", (0, 0, 1), 0.4),
        ("left", (1, 0.5, 0), 0.6),
        ("right", (-1, -0.5, 0), 0.4),
    ):
        light = bpy.data.lights.new(f"draft fill {name}", "SUN")
        _set(
            light,
            energy=_exposed(scene) * share * 3.14159,
            use_shadow=False,
            specular_factor=0.0,
            transmission_factor=0.0,
            volume_factor=0.0,
        )
        sun = bpy.data.objects.new(light.name, light)
        sun.rotation_euler = Vector(direction).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(sun)


def _dim_world(tree, most: float) -> None:
    """The sky goes through walls in EEVEE: it keeps its look for the camera, and lights with a limited strength."""
    for node in [n for n in tree.nodes if n.type == "BACKGROUND"] if tree else ():
        strength = node.inputs["Strength"]
        if strength.is_linked or strength.default_value <= most:
            continue
        path, pick = tree.nodes.new("ShaderNodeLightPath"), tree.nodes.new("ShaderNodeMapRange")
        pick.inputs["To Min"].default_value, pick.inputs["To Max"].default_value = most, strength.default_value
        tree.links.new(path.outputs["Is Camera Ray"], pick.inputs["Value"])
        tree.links.new(pick.outputs["Result"], strength)


def _workbench(scene, samples: int) -> None:
    display, shading = scene.display, scene.display.shading
    _set(display, render_aa=str(samples) if str(samples) in ("5", "8", "11", "16", "32") else "FXAA")
    _set(shading, light="STUDIO", color_type="TEXTURE", show_shadows=False, show_cavity=True, cavity_type="WORLD")
    _set(
        shading,
        show_object_outline=True,
        show_xray=False,
        use_dof=False,
        show_specular_highlight=False,
        background_type="WORLD",
    )
    # The colours of the materials as they were typed, without a film curve made for real light.
    _set(scene.view_settings, view_transform="Standard", look="None", exposure=0.0, gamma=1.0)
    if scene.world:
        scene.world.color = _world_colour(scene.world)


def _world_colour(world) -> tuple:
    tree = world.node_tree
    for output in _outputs(tree):
        for shader in _shaders(output.inputs["Surface"]):
            if shader.type == "BACKGROUND":
                strength = _value(shader, "Strength", 1.0)
                sky = any(
                    link.from_node.type in ("TEX_SKY", "TEX_ENVIRONMENT") for link in shader.inputs["Color"].links
                )
                return (
                    (0.35, 0.5, 0.7)
                    if sky
                    else tuple(min(c * strength, 1.0) for c in _colour(shader.inputs["Color"], tree)[:3])
                )
    return tuple(world.color)


def _solid_colour(material) -> None:
    """Workbench ignores the nodes: it needs their colour, their picture and their transparency in the viewport settings."""
    for output in _outputs(material.node_tree):
        shaders = _shaders(output.inputs["Surface"])
        solid = [s for s in shaders if s.type != "BSDF_TRANSPARENT"]
        if not shaders:
            continue
        if not solid:
            material.diffuse_color = (0, 0, 0, 0)
            return
        colours = [_shader_colour(s, material.node_tree) for s in solid]
        if material.node_tree and _is_glass(material):
            best = (*_mean([c[:3] for c in colours]), GLASS_ALPHA)
        else:
            best = max(colours, key=lambda c: (c[4], sum(c[:3])))  # light first, then the brightest
        material.diffuse_color = best[:4]
        return


def _shader_colour(shader, tree) -> tuple:
    """(r, g, b, alpha, gives light)"""
    alpha = _value(shader, "Alpha", 1.0)
    if shader.type == "EMISSION" or (
        _value(shader, "Emission Strength", 0.0) > 0.5 and "Emission Color" in shader.inputs
    ):
        colour = _colour(shader.inputs["Color" if shader.type == "EMISSION" else "Emission Color"], tree)
        if max(colour) > 0.02:
            return *(min(c, 1.0) for c in colour), alpha, 1
    socket = next((shader.inputs[n] for n in ("Base Color", "Color") if n in shader.inputs), None)
    return *(_colour(socket, tree) if socket else GREY), alpha, 0


def _colour(socket, tree, depth: int = 0) -> tuple:
    """The typical colour that reaches a socket."""
    if not socket.is_linked:
        value = socket.default_value
        return tuple(value[:3]) if hasattr(value, "__len__") else (value,) * 3
    node = socket.links[0].from_node
    if node.type == "TEX_IMAGE":
        tree.nodes.active = node  # the picture that Workbench shows
        return GREY
    if node.type == "VALTORGB":
        return _mean([tuple(e.color[:3]) for e in node.color_ramp.elements])
    if node.type == "RGB":
        return tuple(node.outputs[0].default_value[:3])
    behind = [i for i in node.inputs if i.type == "RGBA" and i.enabled]
    if not behind or depth > 8:
        return GREY
    return _mean([_colour(i, tree, depth + 1) for i in behind])


def _mean(colours: list) -> tuple:
    return tuple(sum(channel) / len(colours) for channel in zip(*colours))
