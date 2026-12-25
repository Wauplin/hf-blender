"""What the CPU job makes of rendered pictures: files, warnings, the contact sheet."""

from types import SimpleNamespace

import pytest

np, image = pytest.importorskip("numpy"), pytest.importorskip("PIL.Image")

from hf_blender.remote import pictures  # noqa: E402


@pytest.fixture
def cut_out(tmp_path):
    """A red square with a long shadow, on an almost empty background."""

    def make(shadow_to: int = 70, depth: int = 8):
        cv2 = pytest.importorskip("cv2")
        most, kind = (255, np.uint8) if depth == 8 else (65535, np.uint16)
        pixels = np.zeros((90, 160, 4), kind)
        pixels[:, :, 3] = round(most * 0.02)  # what the samples leave
        pixels[60:66, 40 : 40 + shadow_to, 3] = most // 3
        pixels[30:60, 60:90] = (0, 0, most, most)
        path = tmp_path / f"{shadow_to}-{depth}.png"
        cv2.imwrite(str(path), pixels)
        return path

    return make


@pytest.mark.parametrize("depth", [8, 16])
def test_the_background_of_a_cut_out_is_empty(cut_out, tmp_path, depth):
    cv2 = pytest.importorskip("cv2")

    before = cv2.imread(str(cut_out(depth=depth)), cv2.IMREAD_UNCHANGED)
    after = cv2.imread(str(pictures.without_dust(cut_out(depth=depth), tmp_path / "clean.png")), cv2.IMREAD_UNCHANGED)
    assert after.dtype == before.dtype and (after[:, :, :3] == before[:, :, :3]).all()
    alpha = after[:, :, 3]
    assert alpha[0, 0] == 0 and alpha[40, 70] == np.iinfo(after.dtype).max
    assert 0.9 < alpha[63, 100] / before[63, 100, 3] <= 1  # the shadow hardly changed


def test_a_cut_out_that_is_not_one_is_told(cut_out, tmp_path):
    def said(path) -> list[str]:
        row = {"name": "a", "transparent": True, "format": "png", "preview": path.name, "cutout": {"mode": "shadow"}}
        return pictures.warnings_of(SimpleNamespace(out=tmp_path), row)

    clean = pictures.without_dust(cut_out(), tmp_path / "clean.png")
    assert said(clean) == []
    [cut] = said(pictures.without_dust(cut_out(shadow_to=120), tmp_path / "cut.png"))
    assert "cut by the right border" in cut and "--transparent clean" in cut
    image.new("RGBA", (160, 90), "red").save(tmp_path / "full.png")
    [full] = said(tmp_path / "full.png")
    assert "background is still there in the top left, top right, bottom left, bottom right" in full


def test_files(tmp_path):
    source, data = tmp_path / "m.png", np.arange(20 * 30 * 3, dtype=np.uint8).reshape(20, 30, 3)
    image.fromarray(data).save(source)
    for kind in ("png", "jpg", "webp"):
        target = tmp_path / f"out.{kind}"
        pictures.make_file(source, target, None, {"dpi": 300}, tmp_path)
        with image.open(target) as made:
            assert made.size == (30, 20) and made.mode == "RGB"
            assert kind == "webp" or round(made.info["dpi"][0]) == 300
            assert kind != "png" or (np.asarray(made) == data).all()
    twice = pictures.with_dpi(pictures.with_dpi(source.read_bytes(), 300), 72)
    assert twice.count(b"pHYs") == 1 and pictures.with_dpi(b"no png", 300) == b"no png"


def test_the_contact_sheet_has_a_row_for_each_variant(tmp_path):
    made = []
    for name, size in (("a-wide", (320, 180)), ("a-tall", (90, 160)), ("b-wide", (320, 180)), ("b-tall", (90, 160))):
        image.new("RGBA", size, (200, 30, 30, 0)).save(tmp_path / f"{name}.png")
        made.append((name, tmp_path / f"{name}.png"))
    pictures.contact_sheet(made, tmp_path / "sheet.jpg", 2)
    pictures.contact_sheet(made[:1], tmp_path / "one.jpg")
    with image.open(tmp_path / "sheet.jpg") as sheet, image.open(tmp_path / "one.jpg") as one:
        assert sheet.size == (320 + 90 + 3 * 16, 2 * (180 + 34) + 3 * 16)
        assert one.size == (320, 180) and min(one.getpixel((8, 8))) > 200  # a checkerboard, not red
