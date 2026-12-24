"""Warnings about unbaked physics, in a real Blender (`pip install bpy`)."""

import pytest

bpy = pytest.importorskip("bpy")
from hf_blender.remote import physics  # noqa: E402


@pytest.fixture
def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_end = 20
    return scene


def cube(name: str):
    bpy.ops.mesh.primitive_cube_add()
    bpy.context.object.name = name
    return bpy.context.object


def bake():
    bpy.ops.ptcache.bake_all(bake=True)


def test_rigid_bodies(scene):
    cube("floor")
    bpy.ops.rigidbody.object_add(type="PASSIVE")
    assert physics.unbaked(scene) == []
    for name in "abcd":
        cube(name)
        bpy.ops.rigidbody.object_add()
    assert physics.unbaked(scene) == ["rigid bodies without a bake: a, b, c and 1 more"]
    bake()
    assert physics.unbaked(scene) == []


@pytest.mark.parametrize("modifier, name", [("CLOTH", "cloth"), ("SOFT_BODY", "soft body")])
def test_cloth(scene, modifier, name):
    cube("skirt").modifiers.new("m", modifier)
    assert physics.unbaked(scene) == [f"{name} without a bake: skirt"]
    bake()
    assert physics.unbaked(scene) == []


def test_physics_played_by_the_script_is_ready(scene):
    cube("skirt").modifiers.new("m", "CLOTH")
    for frame in range(1, 11):
        scene.frame_set(frame)
        bpy.context.evaluated_depsgraph_get()
    assert physics.unbaked(scene)
    scene.frame_end = 10
    assert physics.unbaked(scene) == []


def test_particles(scene):
    settings = [cube(name).modifiers.new("p", "PARTICLE_SYSTEM").particle_system.settings for name in "ab"]
    settings[0].type = "HAIR"  # does not move
    assert physics.unbaked(scene) == ["particles without a bake: b"]
    settings[1].physics_type = "NO"
    assert physics.unbaked(scene) == []


def test_fluid(scene, tmp_path):
    cube("flow").modifiers.new("f", "FLUID").fluid_type = "FLOW"
    domain = cube("tank").modifiers.new("f", "FLUID")
    domain.fluid_type = "DOMAIN"
    domain.domain_settings.cache_directory = str(tmp_path)
    assert physics.unbaked(scene) == ["fluid without a bake: tank"]
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "fluid_data_0001.vdb").write_bytes(b"x")
    assert physics.unbaked(scene) == []


def test_simulation_zone_inside_a_group(scene):
    inner, outer = (bpy.data.node_groups.new(name, "GeometryNodeTree") for name in ("inner", "outer"))
    outer.nodes.new("GeometryNodeGroup").node_tree = inner
    cube("plant").modifiers.new("n", "NODES").node_group = outer
    assert physics.unbaked(scene) == []
    zone = inner.nodes.new("GeometryNodeSimulationInput"), inner.nodes.new("GeometryNodeSimulationOutput")
    zone[0].pair_with_output(zone[1])
    assert physics.unbaked(scene) == ["simulation zone without a bake: plant"]
