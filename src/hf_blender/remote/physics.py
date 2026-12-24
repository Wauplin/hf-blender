"""Finds the physics of a scene that was never baked. Runs inside Blender.

A worker jumps to its frames, so it renders such physics at rest or wrong, without any error from Blender.
"""

import re
from pathlib import Path

import bpy

CLOTHS = {"CLOTH": "cloth", "SOFT_BODY": "soft body"}
LISTED = 3  # names of objects in one warning


def unbaked(scene) -> list[str]:
    """One warning per kind of physics."""
    found: dict[str, list[str]] = {}
    if name := rigid_bodies(scene):
        found["rigid bodies"] = [name]
    for thing in scene.objects:
        for modifier in thing.modifiers:
            if modifier.show_render and (kind := unbaked_kind(modifier, scene)):
                found.setdefault(kind, []).append(thing.name)
    return [f"{kind} without a bake: {listed(names)}" for kind, names in found.items()]


def listed(names: list[str]) -> str:
    more = f" and {len(names) - LISTED} more" if len(names) > LISTED else ""
    return ", ".join(names[:LISTED]) + more


def rigid_bodies(scene) -> str | None:
    """The name of a body that moves by itself."""
    world = scene.rigidbody_world
    if not world or not world.enabled or not world.collection or is_ready(world.point_cache, scene):
        return None
    bodies = [(thing.name, thing.rigid_body) for thing in world.collection.all_objects if thing.rigid_body]
    moving = [name for name, body in bodies if body.type == "ACTIVE" and body.enabled and not body.kinematic]
    return listed(moving) or None


def unbaked_kind(modifier, scene) -> str | None:
    kind = modifier.type
    if kind in CLOTHS:
        return None if is_ready(modifier.point_cache, scene) else CLOTHS[kind]
    if kind == "PARTICLE_SYSTEM":
        system = modifier.particle_system
        return "particles" if simulates(system) and not is_ready(system.point_cache, scene) else None
    if kind == "DYNAMIC_PAINT" and modifier.canvas_settings:
        surfaces = [surface for surface in modifier.canvas_settings.canvas_surfaces if surface.is_active]
        return None if all(is_ready(surface.point_cache, scene) for surface in surfaces) else "dynamic paint"
    if kind == "FLUID" and modifier.fluid_type == "DOMAIN":
        folder = Path(bpy.path.abspath(modifier.domain_settings.cache_directory))
        return None if any(path.is_file() for path in folder.glob("data/*")) else "fluid"
    if kind == "NODES" and has_simulation(modifier.node_group) and not bpy.data.filepath:
        return "simulation zone"  # in a .blend, Python cannot tell whether it was baked
    return None


def simulates(system) -> bool:
    """Static hair and particles without physics are the same on whatever frame Blender opens first."""
    if system.settings.type == "HAIR":
        return system.use_hair_dynamics
    return system.settings.physics_type not in ("NO", "KEYED")


def is_ready(cache, scene) -> bool:
    """Baked, or played from start to end by the script itself while the scene was built."""
    if cache.is_baked or cache.use_external:
        return True
    last = min(cache.frame_end, scene.frame_end)
    held = re.match(r"\d+", cache.info)  # "20 frames in memory (87 KiB)."
    return last <= cache.frame_start or bool(held) and int(held[0]) > last - cache.frame_start


def has_simulation(tree, seen: frozenset = frozenset()) -> bool:
    if not tree or tree in seen:
        return False
    return any(
        node.bl_idname == "GeometryNodeSimulationOutput"
        or has_simulation(getattr(node, "node_tree", None), seen | {tree})
        for node in tree.nodes
    )
