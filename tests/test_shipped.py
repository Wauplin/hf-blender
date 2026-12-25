"""Scenes that name files of the Blender installation where they were saved."""

from pathlib import Path

import pytest

from hf_blender.remote.shipped import equivalent, in_datafiles

ESSENTIALS = "assets/nodes/geometry_nodes_essentials.blend"
INSTALLATIONS = [
    "/opt/blender/5.2/datafiles/",
    "//../../opt/blender/5.2/datafiles/",
    "//../../../usr/share/blender/5.1/datafiles/",
    "/snap/blender/6000/5.2/datafiles/",
    "/Applications/Blender.app/Contents/Resources/5.2/datafiles/",
    "C:\\Program Files\\Blender Foundation\\Blender 5.0\\5.0\\datafiles\\",
    "//..\\..\\Program Files\\Blender Foundation\\Blender 5.2\\5.2\\datafiles\\",
]


@pytest.mark.parametrize("installation", INSTALLATIONS)
def test_the_same_file_in_this_blender(installation, tmp_path):
    here = tmp_path / ESSENTIALS
    here.parent.mkdir(parents=True)
    here.touch()
    separator = "\\" if "\\" in installation else "/"
    assert equivalent(installation + ESSENTIALS.replace("/", separator), tmp_path) == here
    assert equivalent(f"{installation}assets{separator}geometry_nodes_essentials.blend", tmp_path) == here  # it moved
    assert equivalent(f"{installation}assets{separator}gone.blend", tmp_path) is None


def test_your_own_files_are_not_replaced(tmp_path):
    assert in_datafiles("//textures/wood.png") is None and in_datafiles("D:\\work\\lib.blend") is None
    assert equivalent("//textures/wood.png", tmp_path) is None


OTHERS = [place + ESSENTIALS for place in INSTALLATIONS[2:5]]
OTHERS += [(place + ESSENTIALS).replace("/", "\\") for place in INSTALLATIONS[5:6]]
OTHERS += ["/usr/share/blender/4.5/datafiles/assets/geometry_nodes/smooth_by_angle.blend"]


@pytest.mark.parametrize("path", OTHERS)
def test_a_scene_saved_elsewhere_opens(path, tmp_path):
    bpy = pytest.importorskip("bpy")
    from hf_blender.remote import blender_host, shipped

    bpy.ops.wm.read_factory_settings(use_empty=True)
    datafiles = Path(bpy.utils.system_resource("DATAFILES"))
    with bpy.data.libraries.load(str(datafiles / ESSENTIALS), link=True) as (_, wanted):
        wanted.node_groups = ["Smooth by Angle"]
    bpy.ops.mesh.primitive_cube_add()
    cube = bpy.context.object
    cube.modifiers.new("Smooth", "NODES").node_group = wanted.node_groups[0]
    world = bpy.data.images.load(str(datafiles / "studiolights" / "world" / "city.exr"))
    world.use_fake_user = True
    world.filepath = "C:\\Blender 5.1\\5.1\\datafiles\\studiolights\\world\\city.exr"
    wanted.node_groups[0].library.filepath = path
    scene = str(tmp_path / "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=scene)
    bpy.ops.wm.open_mainfile(filepath=scene)
    group = bpy.data.objects["Cube"].modifiers["Smooth"].node_group
    assert group.is_missing
    done = shipped.relink()
    group = bpy.data.objects["Cube"].modifiers["Smooth"].node_group
    assert not group.is_missing and len(group.nodes) > 5 and len(done) == 2
    assert blender_host.missing_files() == []


def test_shade_auto_smooth_is_not_a_missing_file(tmp_path):
    bpy = pytest.importorskip("bpy")
    from hf_blender.remote import blender_host, shipped

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.shade_auto_smooth()
    for library in bpy.data.libraries:
        library.filepath = "/usr/share/blender/5.2/datafiles/" + ESSENTIALS
    scene = str(tmp_path / "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=scene)
    bpy.ops.wm.open_mainfile(filepath=scene)
    shipped.relink()
    assert blender_host.missing_files() == []
    assert len(bpy.data.objects["Cube"].modifiers[0].node_group.nodes) > 5


def test_a_library_of_yours_that_is_missing_is_told(tmp_path):
    bpy = pytest.importorskip("bpy")
    from hf_blender.remote import blender_host, shipped

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "props.blend"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(tmp_path / "props.blend"), link=True) as (_, wanted):
        wanted.objects = ["Cube"]
    bpy.context.scene.collection.objects.link(wanted.objects[0])
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "scene.blend"))
    (tmp_path / "props.blend").unlink()
    bpy.ops.wm.open_mainfile(filepath=str(tmp_path / "scene.blend"))
    assert shipped.relink() == [] and blender_host.missing_files() == ["//props.blend"]


@pytest.mark.parametrize("place", ["//../opt/blender/5.2/datafiles/fonts/", "C:\\Blender 5.1\\5.1\\datafiles\\fonts\\"])
def test_a_text_keeps_the_font_of_blender(place, tmp_path):
    """It was drawn as empty boxes: the path of the font led into the installation of somebody else."""
    bpy = pytest.importorskip("bpy")
    from hf_blender.remote import blender_host, shipped

    bpy.ops.wm.read_factory_settings(use_empty=True)
    datafiles = Path(bpy.utils.system_resource("DATAFILES"))
    bpy.ops.object.text_add()
    text = bpy.context.object.data
    text.body = "Hello"
    text.font = bpy.data.fonts.load(str(datafiles / "fonts" / "Inter.woff2"))
    bpy.context.view_layer.update()
    width = bpy.context.object.dimensions.x
    text.font.filepath = place + "Inter.woff2"
    scene = str(tmp_path / "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=scene)
    bpy.ops.wm.open_mainfile(filepath=scene)
    assert shipped.relink() and blender_host.missing_files() == []
    text = bpy.data.objects["Text"]
    assert Path(text.data.font.filepath) == datafiles / "fonts" / "Inter.woff2"
    bpy.context.view_layer.update()
    assert text.dimensions.x == pytest.approx(width, rel=0.01)
    assert shipped.relink() == []


def test_a_font_of_yours_that_is_missing_is_told(tmp_path):
    bpy = pytest.importorskip("bpy")
    from hf_blender.remote import blender_host, shipped

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.object.text_add()
    datafiles = Path(bpy.utils.system_resource("DATAFILES"))
    font = bpy.data.fonts.load(str(datafiles / "fonts" / "Inter.woff2"))
    bpy.context.object.data.font = font
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "scene.blend"))
    font.filepath = "//mine.ttf"
    assert shipped.relink() == [] and blender_host.missing_files() == ["//mine.ttf"]
