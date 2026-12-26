"""examples/places: the numbers under the pictures. From the data alone everywhere; from the finished scene inside of Blender
(`tests/in_blender.py`), where each scene also compares itself with its data and its counter-checks."""

import importlib.util
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PLACES = Path(__file__).resolve().parents[1] / "examples" / "places"


def module(folder, name):
    """A file of an example, with its neighbours at hand, as in a job."""
    for other in PLACES.glob("*/*.py"):
        sys.modules.pop(other.stem, None)
    sys.path.insert(0, str(PLACES / folder))
    try:
        spec = importlib.util.spec_from_file_location(name, PLACES / folder / f"{name}.py")
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        return loaded
    finally:
        sys.path.pop(0)


@pytest.mark.parametrize("layout, circle, beside, lowest", [("today", 1.08, 0.87, 1.45), ("swap", 1.31, 0.67, 1.45), ("open", 1.71, 1.57, 0.772)])
def test_bathroom_by_plane_geometry(layout, circle, beside, lowest):
    pytest.importorskip("numpy")
    check = module("bathroom", "check")
    plan = check.PLANS["layouts"][layout]
    assert check.free_circle(plan) == pytest.approx(circle, abs=0.01)
    assert check.beside_the_toilet(plan) == pytest.approx(beside)
    assert check.lowest_seen(plan) == pytest.approx(lowest, abs=0.001)


def answers(folder, frames, **params):
    """What a scene says of itself. kit.record raises when it is not what was given, or not what its check says."""
    bpy = pytest.importorskip("bpy")
    from hf_scene.kit import record

    bpy.ops.wm.read_factory_settings(use_empty=True)
    record.clear()
    scene = module(folder, folder)
    scene.build(SimpleNamespace(scene=bpy.context.scene, params=params, root=PLACES / folder, rng=random.Random(folder)))
    found = record.read(frames)
    print(folder, params, *(one["value"] for one in found["answers"]))
    assert all(one["off"] is not None for one in found["given"])
    return [one["value"] for one in found["answers"]]


@pytest.mark.parametrize("layout, circle, beside, lowest", [("today", 1.12, 0.87, 1.45), ("swap", 1.31, 0.67, 1.45), ("open", 1.69, 1.52, 0.77)])
def test_bathroom_in_the_scene(layout, circle, beside, lowest):
    assert answers("bathroom", [1], layout=layout) == pytest.approx([circle, beside, lowest], abs=0.01)


@pytest.mark.parametrize("height", [1.2, 3])
def test_yard_against_the_length_of_a_shadow(height):
    """At noon the wall, longer than the yard on both sides, shades a strip: its height over the tangent of the sun, towards the north."""
    import math

    found = answers("yard", [55], height=height)  # 12:30, the sun is nearly in the south
    from hf_scene.kit.sunlight import position

    azimuth, up = position(45.76, 4.84, "2026-03-21 12:30", "Europe/Paris")
    strip = height / math.tan(math.radians(up)) * math.cos(math.radians(azimuth - 180))
    bench = 100 * 2 * 0.5 / 48
    assert found[0] == pytest.approx(4)
    assert found[2] == pytest.approx(100 * strip / 6 + bench, abs=1.5)
