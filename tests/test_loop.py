import math

import pytest

Image = pytest.importorskip("PIL.Image")
pytest.importorskip("numpy")

from hf_blender.remote.loop import seam, webp  # noqa: E402


@pytest.fixture
def spin(tmp_path):
    """Frames of a square that goes around; `turns` below 1 leaves a jump at the end."""

    def make(count: int, turns: float) -> list:
        paths = []
        for n in range(count):
            angle = math.tau * turns * n / count
            image = Image.new("RGB", (200, 200), "navy")
            x, y = round(85 + 60 * math.cos(angle)), round(85 + 60 * math.sin(angle))
            image.paste("orange", (x, y, x + 30, y + 30))
            paths.append(tmp_path / f"{turns}-{n:04d}.png")
            image.save(paths[-1])
        return paths

    return make


def test_a_loop_that_closes(spin):
    assert seam(spin(48, 1))["ok"]


def test_a_loop_that_jumps(spin):
    result = seam(spin(48, 0.8))
    assert not result["ok"] and result["ratio"] > 2


def test_the_first_frame_twice(spin):
    paths = spin(48, 1)
    assert not seam([*paths, paths[0]])["ok"]


def test_webp_keeps_the_rhythm_and_the_limit(spin, tmp_path):
    result = webp(spin(48, 1), tmp_path / "a.webp", fps=30)
    with Image.open(tmp_path / "a.webp") as image:
        assert image.n_frames == 24 and image.info["loop"] == 0
    assert result["fps"] == 15
    assert webp(spin(47, 1), tmp_path / "b.webp", fps=30)["fps"] == 30  # 47 is odd: dropping frames would limp
    assert webp(spin(48, 1), tmp_path / "c.webp", fps=30, limit=1)["width"] == 320
