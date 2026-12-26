"""The place of the sun against published values. Pure maths: no Blender needed."""

import importlib.util
from pathlib import Path

import pytest

FILE = Path(__file__).parents[1] / "src" / "hf_scene" / "kit" / "sunlight.py"
spec = importlib.util.spec_from_file_location("sunlight_alone", FILE)  # the kit itself needs bpy
sunlight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sunlight)

# JPL Horizons (https://ssd.jpl.nasa.gov/horizons/), sun, observer table, quantity 4, airless, asked on 26 December 2026
HORIZONS = [
    (48.85, 2.35, "2026-07-21 13:00", 209.461749, 58.882067),
    (48.85, 2.35, "2026-12-21 11:00", 168.345435, 16.897739),
    (48.85, 2.35, "2026-03-20 07:30", 107.784554, 14.789147),
    (-0.18, -78.47, "2026-03-20 17:00", 87.667630, 84.681737),  # nearly overhead
    (-0.18, -78.47, "2026-06-21 21:00", 297.684857, 30.733254),
    (-33.87, 151.21, "2026-01-15 02:00", 4.653743, 77.237680),
    (-33.87, 151.21, "2026-06-21 05:30", 310.858977, 13.525065),
    (69.65, 18.96, "2026-06-21 23:00", 3.198345, 3.118025),  # the sun of midnight
    (69.65, 18.96, "2027-02-10 10:30", 173.098868, 5.847479),
]


@pytest.mark.parametrize("latitude, longitude, when, azimuth, height", HORIZONS)
def test_like_jpl_horizons(latitude, longitude, when, azimuth, height):
    found = sunlight.position(latitude, longitude, f"{when}+00:00")
    assert found[1] == pytest.approx(height, abs=0.01)
    # an azimuth counts less when the sun is high
    from math import cos, radians

    assert (found[0] - azimuth) * cos(radians(height)) == pytest.approx(0, abs=0.01)


def test_like_the_example_of_nrel():
    """Reda and Andreas, "Solar Position Algorithm for Solar Radiation Applications", NREL/TP-560-34302, table A5.1."""
    azimuth, height = sunlight.position(39.742476, -105.1786, "2003-10-17 12:30:30-07:00")
    assert azimuth == pytest.approx(194.34024, abs=0.01)
    assert height == pytest.approx(39.872046, abs=0.01)


def test_the_clock_of_the_place():
    summer = sunlight.position(48.85, 2.35, "2026-07-21 15:00", "Europe/Paris")
    assert summer == sunlight.position(48.85, 2.35, "2026-07-21 13:00+00:00")
    with pytest.raises(ValueError, match="on which clock"):
        sunlight.position(48.85, 2.35, "2026-07-21 15:00")
    with pytest.raises(ValueError, match="no time zone"):
        sunlight.position(48.85, 2.35, "2026-07-21 15:00", "Europe/Nowhere")
