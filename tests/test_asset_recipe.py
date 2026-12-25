"""The parts of recipes/assets that need no GPU and no model: the mesh put on its feet, its textures, its GLB, what the user is told."""

import ast
import io
import json
import struct
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")
pytest.importorskip("scipy")
Image = pytest.importorskip("PIL.Image")

RECIPES = Path(__file__).parents[1] / "src" / "hf_blender" / "recipes"
MODULES = ("recipe", "shape", "picture", "engine", "weights", "warm_up", "glb", "bake", "preview", "host")


@pytest.fixture(scope="module")
def assets():
    """The modules of the recipe. They have plain names (`recipe`, `weights`), so they are taken away afterwards."""
    paths = [str(RECIPES / "assets"), str(RECIPES / "shared")]
    before = {name: sys.modules.pop(name, None) for name in MODULES}
    sys.path[:0] = paths
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TQDM_DISABLE", "1")  # engine.py sets these: put back at the end
        patch.setenv("HF_XET_HIGH_PERFORMANCE", "1")
        patch.setenv("HF_HUB_DISABLE_PROGRESS_BARS", "1")
        patch.delenv("SPACES_ZERO_GPU", raising=False)
        import recipe

        yield recipe
    for path in paths:
        sys.path.remove(path)
    for name in MODULES:
        sys.modules.pop(name, None)
        if before[name]:
            sys.modules[name] = before[name]


def box(size, cells=8, middle=(0.0, 0.0, 0.0)):
    """A closed box, each side cut in `cells` x `cells` squares: points, faces."""
    line = np.linspace(-0.5, 0.5, cells + 1)
    u, v = (a.ravel() for a in np.meshgrid(line, line, indexing="ij"))
    row = np.arange(cells)[:, None] * (cells + 1) + np.arange(cells)
    a, b, c, d = (row.ravel() + step for step in (0, 1, cells + 1, cells + 2))
    square = np.concatenate([np.stack([a, c, b], 1), np.stack([b, c, d], 1)])
    points, faces = [], []
    for axis in range(3):
        for side in (-0.5, 0.5):
            face = np.empty((len(u), 3))
            face[:, axis], face[:, (axis + 1) % 3], face[:, (axis + 2) % 3] = side, u, v
            faces.append((square if side > 0 else square[:, ::-1]) + sum(map(len, points)))
            points.append(face)
    return (np.concatenate(points) * size + middle).astype(np.float32), np.concatenate(faces)


def light_of(recipe, points, faces):
    uv = (points[:, :2] - points[:, :2].min(0)) / np.ptp(points[:, :2], 0)
    light = {"points": points, "faces": faces, "uv": uv.astype(np.float32)}
    light["normals"] = recipe.bake.normals_of(points, faces)
    light["tangents"] = recipe.bake.tangents_of(points, faces, light["uv"], light["normals"])
    return light


# ---- pose


@pytest.mark.parametrize("seen_from, turned", [(20, 25), (35, 0), (0, -30)])
def test_a_box_seen_from_above_stands_and_follows_the_axes(assets, seen_from, turned):
    points, faces = box((1.0, 0.5, 0.6))
    camera = assets.glb.around_x(seen_from) @ assets.glb.around_y(turned)
    light = light_of(assets, (points @ camera.T).astype(np.float32), faces)
    pose = assets.put_down(light, True)
    assert pose["tilt"] == pytest.approx(-seen_from, abs=1) and pose["turned"]
    low, high = light["points"].min(0), light["points"].max(0)
    assert np.allclose(high - low, (1.0, 0.5, 0.6), atol=0.03)
    assert abs(low[1]) < 1e-5 and np.allclose((low + high)[[0, 2]], 0, atol=1e-5)
    assert np.allclose(np.linalg.norm(light["normals"], axis=1), 1, atol=1e-3)


def test_turn_no_leaves_the_object_as_the_photo_shows_it(assets):
    points, faces = box((1.0, 0.5, 0.6))
    light = light_of(assets, (points @ assets.glb.around_y(25).T).astype(np.float32), faces)
    pose = assets.put_down(light, False)
    assert not pose["turned"] and abs(pose["walls"]) == pytest.approx(25, abs=1)
    assert np.ptp(light["points"], 0)[0] > 1.1


def test_only_walls_that_agree_make_a_boxy_object(assets):
    angle = np.linspace(0, 2 * np.pi, 65)[:-1]
    ring = np.stack([np.sin(angle), np.zeros(64), np.cos(angle)], 1)
    points = np.concatenate([ring, ring + [0, 1, 0]])
    a, b = np.arange(64), np.roll(np.arange(64), -1)
    faces = np.concatenate([np.stack([a, b, a + 64], 1), np.stack([b, b + 64, a + 64], 1)])
    assert assets.glb.boxy(points, faces)[1] < 0.05
    assert assets.glb.boxy(*box((1, 1, 1)))[1] > 0.99


# ---- mesh


def test_stats_see_a_hole_and_two_pieces(assets):
    points, faces = box((1, 1, 1))
    assert assets.glb.stats(points, faces) == {"open_edges": 0, "pieces": 1}
    assert assets.glb.stats(points, faces[1:])["open_edges"] == 3
    more, others = box((0.2, 0.2, 0.2), middle=(2, 0, 0))
    both = np.concatenate([points, more]), np.concatenate([faces, others + len(points)])
    assert assets.glb.stats(*both)["pieces"] == 2


@pytest.mark.parametrize(
    "middle, cells, strays",
    [((0.5, -0.2, 0.5), 2, 1), ((0.5, 0.5, 0.5), 2, 0), ((0.5, 0.5, 0.5), 1, 1), ((0.5, 0.02, 0.5), 1, 0)],
    ids=["a slab below", "a bulb inside", "a crumb that floats", "a crumb that touches"],
)
def test_strays(assets, middle, cells, strays):
    """The main part is a floor and a wall in one piece: the box around it is mostly empty."""
    line = np.arange(101)
    u, v = (a.ravel() for a in np.meshgrid(line, line, indexing="ij"))
    row = (line[:-1, None] * 101 + line[:-1]).ravel()
    faces = np.concatenate([np.stack([row, row + 1, row + 101], 1), np.stack([row + 1, row + 102, row + 101], 1)])
    points = np.stack([v / 100, np.maximum(u - 50, 0) / 50, np.minimum(u, 50) / 50], 1).astype(np.float32)
    part, triangles = box((0.02, 0.02, 0.02), cells, middle)
    _, first, place = np.unique(np.round(part, 5), axis=0, return_index=True, return_inverse=True)
    part, triangles = part[first], place.ravel()[triangles]
    both = np.concatenate([points, part]), np.concatenate([faces, triangles + len(points)])
    kept, left, count = assets.shape.drop_strays(*map(torch.from_numpy, both))
    assert count == strays
    assert len(left) == len(faces) + (0 if strays else len(triangles))
    assert int(left.max()) == len(kept) - 1


# ---- textures


def test_covered_gives_each_pixel_its_place_in_the_triangle(assets):
    points = np.array([[0, 0], [8, 0], [0, 8], [8, 8]], np.float32)
    pixel, face, weights = assets.bake.covered(points, np.array([[0, 1, 2], [1, 3, 2]]), 8, 8)
    assert set(pixel) == set(range(64)) and np.allclose(weights.sum(1), 1)
    places = np.einsum("nk,nkc->nc", weights, points[np.array([[0, 1, 2], [1, 3, 2]])[face]])
    assert np.allclose(places, np.stack([pixel % 8 + 0.5, pixel // 8 + 0.5], 1), atol=1e-4)


def test_textures_take_the_colours_of_the_voxels(assets):
    """A flat square, red on its left and blue rough metal on its right. A bump-free normal map is (128, 128, 255)."""
    line = np.linspace(-0.5, 0.5, 9)
    x, y = (a.ravel() for a in np.meshgrid(line, line))
    row = (np.arange(8)[:, None] * 9 + np.arange(8)).ravel()
    faces = np.concatenate([np.stack([row, row + 1, row + 9], 1), np.stack([row + 1, row + 10, row + 9], 1)])
    points = np.stack([x, y, np.zeros(81)], 1).astype(np.float32)
    light = light_of(assets, points, faces)
    fine = {"points": points, "faces": faces, "normals": light["normals"]}
    cells = np.stack([a.ravel() for a in np.meshgrid(np.arange(32), np.arange(32), [16], indexing="ij")], 1)
    values = np.where(cells[:, :1] < 16, [[255, 0, 0, 0, 51]], [[0, 0, 255, 255, 204]]).astype(np.uint8)
    images = assets.bake.textures(light, fine, {"cells": cells.astype(np.int16), "values": values, "size": 32}, 64)
    assert images["colour"][32, 5].tolist() == [255, 0, 0] and images["colour"][32, 60].tolist() == [0, 0, 255]
    assert images["rough_metal"][32, 5].tolist() == [0, 51, 0] and images["rough_metal"][32, 60].tolist() == [
        0,
        204,
        255,
    ]
    assert np.abs(images["normal"][32, 32].astype(int) - (128, 128, 255)).max() <= 1


def test_spread_fills_the_empty_texels_with_the_nearest_colour(assets):
    image = assets.bake.spread(np.array([0, 15]), np.array([[10], [200]], np.uint8), 4)
    assert image[0, 1, 0] == 10 and image[3, 2, 0] == 200 and image.min() == 10


def test_normals_have_no_seam(assets):
    points, faces = box((1, 1, 1), 1)
    normals = assets.bake.normals_of(points, faces)
    for corner in np.unique(points, axis=0):
        same = normals[(points == corner).all(1)]
        assert len(same) == 3 and np.allclose(same, same[0]) and (same[0] * corner > 0).all()


# ---- colours


def test_dark_colours_are_made_brighter_and_others_are_left_alone(assets):
    colour = torch.full((1, 64, 128, 3), 0.1)
    colour[:, :, 64:] = 0.6
    photo = torch.full_like(colour, 0.3)
    photo[:, :, 64:] = 0.6
    usable = torch.ones(1, 64, 128, dtype=torch.bool)
    result = assets.picture.brighten(colour, photo, usable)
    assert 0.2 < float(result[0, 30, 10, 0]) < 0.3
    assert torch.allclose(result[:, :, 64:], colour[:, :, 64:], atol=0.01)
    assert assets.picture.brighten(colour, photo, usable & False) is colour


def test_lab_there_and_back(assets):
    colours = torch.rand(1000, 3, generator=torch.Generator().manual_seed(1))
    assert torch.allclose(assets.picture.from_lab(assets.picture.to_lab(colours)), colours, atol=2e-3)


def test_metal_is_a_yes_or_a_no(assets):
    metal, rough = torch.tensor([0.2, 0.9, 0.9]), torch.tensor([0.2, 0.2, 0.9])
    assert assets.shape.metal_or_not(metal, rough).tolist() == [0, 1, 0]


# ---- the file


def test_the_glb_says_what_the_kit_reads(assets):
    points, faces = box((1, 0.5, 0.6), 2)
    light = light_of(assets, points, faces)
    images = {name: np.full((8, 8, 3), 128, np.uint8) for name in ("colour", "rough_metal", "normal")}
    data = assets.glb.write(light, images, {"front": 0, "size": [1, 0.5, 0.6]})
    magic, version, length, text = struct.unpack("<4sIII", data[:16])
    assert (magic, version, length) == (b"glTF", 2, len(data)) and text % 4 == 0
    document, body = json.loads(data[20 : 20 + text]), data[28 + text :]
    assert document["nodes"][0]["extras"] == {"front": 0, "size": [1, 0.5, 0.6]}
    assert document["buffers"][0]["byteLength"] == len(body)
    position = document["accessors"][document["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    assert np.allclose(position["min"], (-0.5, -0.25, -0.3)) and position["count"] == len(points)
    for picture in document["images"]:
        view = document["bufferViews"][picture["bufferView"]]
        image = Image.open(io.BytesIO(body[view["byteOffset"] :][: view["byteLength"]]))
        assert (image.format, image.size) == ("JPEG", (8, 8))


def test_the_preview_shows_the_photo_and_five_views(assets):
    light = light_of(assets, *box((1, 0.5, 0.6), 4))
    images = {name: np.full((8, 8, 3), 128, np.uint8) for name in ("colour", "rough_metal", "normal")}
    sheet = assets.preview.sheet(light, images, Image.new("RGBA", (90, 60), (255, 0, 0, 255)), side=60)
    assert sheet.size == (180, 120)
    for middle in [(30, 30), (90, 30), (150, 30), (30, 90), (90, 90), (150, 90)]:
        assert sheet.getpixel(middle) != assets.preview.BACKGROUND


# ---- what is asked, what is said


def test_the_painter_comes_only_for_a_sentence(assets):
    weights, photo, sentence = assets.weights, {"image": "a.jpg"}, {"text": "a lamp"}
    assert weights.needed([photo]) == list(weights.SOURCES)
    assert weights.needed([sentence, photo])[: len(weights.FOR_SENTENCES)] == list(weights.FOR_SENTENCES)
    assert weights.needed([photo, sentence])[: len(weights.SOURCES)] == list(weights.SOURCES)
    assert len(weights.needed([photo, sentence])) == len(weights.SOURCES) + len(weights.FOR_SENTENCES)


def test_a_photo_or_a_sentence(assets, tmp_path):
    Image.new("RGB", (3000, 1500), "red").save(tmp_path / "a.jpg")
    assert assets.prepare({"image": tmp_path / "a.jpg", "text": None}, {})["photo"].size == (2048, 1024)
    assert assets.prepare({"image": None, "text": " a lamp "}, {}) == {"text": "a lamp"}
    (tmp_path / "b.jpg").write_text("no picture")
    for wrong in ({}, {"image": tmp_path / "a.jpg", "text": "a"}, {"text": "a" * 501}, {"image": tmp_path / "b.jpg"}):
        with pytest.raises(assets.Refused):
            assets.prepare(wrong, {})


def test_the_frame_that_cuts_the_object_is_seen(assets):
    mask = np.zeros((100, 100), bool)
    with pytest.raises(assets.Refused, match="No object"):
        assets.picture.place(mask)
    mask[20:80, 30:70] = True
    assert assets.picture.place(mask) == {"pixels": 60, "cut": 0.0}
    mask[20:, 30:70] = True
    assert assets.picture.place(mask)["cut"] > 0.2


FOUND = {"cut": 0.0, "pixels": 800, "lost": 0.0, "resolution": 1024}
POSE = {"base": 0.2, "tilt": -12.0}


@pytest.mark.parametrize(
    "found, pose, words",
    [
        ({"cut": 0.2}, {}, "frame of the photo cuts"),
        ({"pixels": 120}, {}, "120 pixels"),
        ({"lost": 0.08}, {}, "8% of the object"),
        ({"resolution": 768}, {}, "made at 768"),
        ({}, {"base": 0.001}, "no base"),
        ({}, {"tilt": -50.0}, "tilted by 50"),
    ],
)
def test_warnings(assets, found, pose, words):
    said = assets.warnings(FOUND | found, POSE | pose)
    assert len(said) == 1 and words in said[0]
    assert assets.warnings(FOUND, POSE) == []


def test_read_ahead_reads_every_file(assets, tmp_path, monkeypatch):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a").write_bytes(b"x" * 1000)
    (tmp_path / "models" / "b").write_bytes(b"")
    seen = []
    monkeypatch.setattr(assets.weights, "FOLDER", tmp_path)
    monkeypatch.setattr(assets.weights, "PART", 400)
    monkeypatch.setattr(assets.weights, "read", lambda path, at: seen.append((path.name, at)))
    assert assets.weights.read_ahead(["a", "b"]) < 5
    assert sorted(seen) == [("a", 0), ("a", 400), ("a", 800)]


@pytest.mark.parametrize("space", ["assets"])
def test_a_program_may_leave_inputs_out(space):
    """Gradio takes an argument for optional only when its default is None."""
    tree = ast.parse((RECIPES / space / "app.py").read_text())
    make = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "make")
    defaults = {arg.arg: value for arg, value in zip(reversed(make.args.args), reversed(make.args.defaults))}
    assert all(defaults[name].value is None for name in ("image", "text", "settings"))


def figure(low):
    """A standing figure whose hands are at this share of its height."""
    mask = np.zeros((100, 100), bool)
    mask[:, 42:58] = True
    mask[95:, 5:95] = True  # wide feet are not hands
    mask[int(low * 100) - 4 : int(low * 100) + 4, 10:90] = True
    return mask


@pytest.mark.parametrize(
    "sentence, asked",
    [
        ("a red tin toy robot, arms stretched out to the sides, legs apart", True),
        ("a doll in a T-pose", True),
        ("a knight, arms away from the body", True),
        ("a bear with outstretched arms", True),
        ("a chair with arms out of oak", False),
        ("a brass desk lamp with a jointed arm", False),
        ("a small dog lying down, ears out", False),
    ],
)
def test_arms_asked_out(assets, sentence, asked):
    assert bool(assets.picture.ARMS_OUT.search(sentence)) == asked


@pytest.mark.parametrize("lows, drawn, warned", [([0.3], 1, 0), ([0.65, 0.33], 2, 0), ([0.65, 0.6, 0.7], 3, 1)])
def test_arms_that_hang_down_are_drawn_again(assets, monkeypatch, lows, drawn, warned):
    said, left = [], iter(lows)
    monkeypatch.setattr(assets.picture, "draw", lambda sentence, seed: said.append((sentence, seed)))

    def cut_out(photo, alpha):
        low = next(left)
        return low, torch.from_numpy(figure(low))[None].float(), {"pixels": 900, "cut": 0}

    monkeypatch.setattr(assets.picture, "cut_out", cut_out)
    steps = assets.drawn("a wooden bear, arms out to the sides.", 7)
    while True:
        try:
            next(steps)
        except StopIteration as end:
            image, _, found = end.value
            break
    assert (len(said), found["drawn"], image) == (drawn, drawn, min(lows))
    assert len(set(said)) == drawn and all("a wooden bear, arms out to the sides. Its arms" in text for text, _ in said[1:])
    facts = {**found, "lost": 0, "resolution": assets.shape.RESOLUTION}
    assert len([w for w in assets.warnings(facts, {"base": 1, "tilt": 0}) if "arms hang down" in w]) == warned
