"""The record of a scene on its way home: the file, the words inside of the PNG, the table, the sheet with the versions side by side."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from hf_scene import made_of
from hf_scene.remote import sheet

Image = pytest.importorskip("PIL.Image")


def record(version="A bath", circle=1.11, reached=False, live=None, built=0.7012):
    hour = {"name": "local time", "unit": "", "value": "21 July 15:00", "live": {"1": "21 July 08:00", "2": "21 July 08:05"}}
    shade = {"name": "in the shade", "unit": "%", "value": 6.0, "live": live or {}}
    return {
        "question": "Can a wheelchair turn here?",
        "version": version,
        "note": "Invented.",
        "given": [
            {"name": "bath", "unit": "m", "given": 0.7, "built": built, "off": 0.0012, "tolerance": 0.01, "source": "plans.json"},
            {"name": "street", "unit": "m", "given": 12, "built": None, "off": None, "tolerance": 0.01, "source": "a map"},
        ],
        "assumed": [{"name": "eyes", "value": 1.15, "why": "usual", "unit": "m"}],
        "answers": [
            {"name": "free circle", "unit": "m", "value": circle, "at_least": 1.5, "at_most": None, "reached": reached, "check": 1.08, "tolerance": 0.05},
            *([hour, shade] if live else []),
        ],
    }


def shots(**params):
    return {name: {"source": "bathroom.py", "params": {"layout": value}} for name, value in params.items()}


def test_one_record_for_the_cameras_of_a_version():
    asked = {**shots(front="bath", above="bath", other="shower")}
    info = {"front": {"made_of": record()}, "above": {"made_of": record()}, "other": {"made_of": record("A shower", 1.68, True)}}
    images = [{"name": name, "file": f"{name}.png"} for name in asked]
    found = made_of.records(asked, info, images)
    assert [one["of"] for one in found] == [["front.png", "above.png"], ["other.png"]]
    assert found[0]["scene"] == "bathroom.py" and found[1]["params"] == {"layout": "shower"}
    assert made_of.records(asked, {"front": {}}) == []


def test_the_words_travel_inside_of_the_png(tmp_path):
    picture = tmp_path / "front.png"
    Image.new("RGB", (8, 8), "red").save(picture)
    made_of.deliver(tmp_path, made_of.records(shots(front="bath"), {"front": {"made_of": record()}}, [{"name": "front", "file": "front.png"}]))
    with Image.open(picture) as image:
        image.load()
        assert image.getpixel((0, 0)) == (255, 0, 0)
        assert json.loads(image.text["made-of"])[0]["given"][0]["built"] == 0.7012  # any reader sees it
    assert json.loads(made_of.text_of(picture.read_bytes()))[0]["version"] == "A bath"
    assert json.loads((tmp_path / "made-of.json").read_text())["records"][0]["of"] == ["front.png"]


def test_each_picture_of_a_folder_keeps_its_latest_record(tmp_path):
    file = tmp_path / "made-of.json"
    made_of.keep(file, [{"of": ["a.png", "b.png"], "version": 1}])
    made_of.keep(file, [{"of": ["b.png"], "version": 2}])
    assert [(one["of"], one["version"]) for one in json.loads(file.read_text())["records"]] == [(["a.png"], 1), (["b.png"], 2)]


def test_the_table_says_what_was_not_measured_and_what_is_not_reached():
    asked = shots(front="bath", other="shower")
    text = "\n".join(made_of.table(made_of.records(asked, {"front": {"made_of": record()}, "other": {"made_of": record("A shower", 1.68, True)}})))
    assert "A bath: free circle 1.11 m (wanted 1.50 m or more: NO; check: 1.08 m)" in text
    assert "A shower: free circle 1.68 m (wanted 1.50 m or more; check: 1.08 m)" in text
    assert "NOT MEASURED" in text and "0.70 m  0.701 m" in text and text.count("plans.json") == 1
    assert "assumed  eyes: 1.15 m (usual)" in text


def test_numbers_for_people():
    assert [made_of.said(*one) for one in ((1.5, "m"), (0.7012, "m"), (4.93, "%"), (62.4, "%"), (17.234, "m"), ([209.46, 58.88], "°"))] == [
        "1.50 m", "0.701 m", "4.9%", "62%", "17.23 m", "209.46 58.88 °"]  # fmt: skip


def test_an_answer_never_looks_like_the_limit_that_it_misses():
    one = {"unit": "m", "at_least": 1.5, "at_most": None}
    assert [made_of.shown({**one, "value": value}) for value in (1.1171, 1.4963, 1.692)] == ["1.12 m", "1.496 m", "1.69 m"]


def test_a_number_that_is_too_close_to_its_limit_is_not_a_yes():
    one = {"unit": "m", "value": 0.95, "at_least": 0.9, "at_most": None, "reached": True}
    assert made_of.verdict(one) == "yes" and made_of.wanted(one) == "wanted 0.90 m or more"  # as before
    doubt = {**one, "plus_minus": 0.2, "wanted": "assumed"}
    assert made_of.verdict(doubt) == "close" and made_of.wanted(doubt) == "wanted 0.90 m or more, assumed: close, ± 0.20 m"
    assert [made_of.verdict({**doubt, "value": value}) for value in (0.89, 0.9, 1.09, 1.1, 1.55)] == ["no", "close", "close", "yes", "yes"]
    assert [made_of.verdict({**doubt, "at_least": low, "at_most": 1.2}) for low in (None, 0.5)] == ["yes", "yes"]
    assert made_of.verdict({**doubt, "at_least": 0.5, "at_most": 1.0}) == "close"
    assert made_of.verdict({"unit": "m", "value": 1.0, "plus_minus": 0.2}) == ""  # nothing was wanted
    assert made_of.wanted({**doubt, "value": 0.8}) == "wanted 0.90 m or more, assumed"
    asked = record() | {"answers": [{**doubt, "name": "behind the door"}], "assumed": [{"name": "oven door", "value": 0.45, "why": "usual", "unit": "m", "plus_minus": 0.05}]}
    text = "\n".join(made_of.table([{"of": ["a.png"], "params": {}, **asked}]))
    assert "behind the door 0.95 m (wanted 0.90 m or more, assumed: close, ± 0.20 m)" in text
    assert "assumed  oven door: 0.45 ± 0.05 m (usual)" in text and "oven door 0.45 ± 0.05 m." in made_of.summary([asked])
    assert len({sheet.COLORS[word] for word in ("yes", "close", "no", "")}) == 4


def rows(folder: Path, names, size=(160, 120)):
    found = []
    for name in names:
        Image.new("RGB", size, "#4477aa").save(folder / f"{name}.jpg")
        found.append({"name": name, "source": "bathroom.py", "params": {"layout": name.split("-")[0]}, "preview": f"{name}.jpg"})
    return found


@pytest.mark.parametrize("versions, cameras", [(1, 2), (3, 1), (3, 3), (7, 1)])
def test_a_page_with_a_column_for_each_version(tmp_path, versions, cameras):
    names = [f"v{k}-{camera}" for camera in range(cameras) for k in range(versions)]
    records = {name: record(f"Version {name[:2]}") for name in names}
    assert sheet.of_pictures(rows(tmp_path, names), records, tmp_path, tmp_path / "contact.jpg")
    with Image.open(tmp_path / "contact.jpg") as page:
        assert page.width == sheet.WIDE and page.height > 300
        small = page.convert("RGB").resize((240, 240))
        blue = sum(1 for x in range(240) for y in range(240) if (p := small.getpixel((x, y)))[2] > 140 and p[0] < 100)
        assert blue > 5000


def test_no_page_without_a_record(tmp_path):
    assert not sheet.of_pictures(rows(tmp_path, ["a", "b"]), {}, tmp_path, tmp_path / "contact.jpg")


def test_a_film_with_the_versions_side_by_side(tmp_path, monkeypatch):
    (tmp_path / "frames").mkdir()
    for color in ("red", "green"):
        Image.new("RGB", (320, 180), color).save(tmp_path / f"{color}.png")
    lives = {"red": {"1": 6.0, "2": 60.0}, "green": {"1": 7.0, "2": 70.0}}
    made = []
    monkeypatch.setattr(sheet, "make_video", lambda frames, out, fps, audio, crf: made.extend(frames()) or {"fps": fps})
    context = SimpleNamespace(
        shots=["red", "green"],
        job={"shots": [{"name": name, "params": {"layout": name}} for name in lives]},
        info=lambda shot: {"fps": 24, "width": 320, "height": 180, "made_of": record(shot, live=lives[shot])},
        frame_numbers=lambda shot: [1, 2],
        frame=lambda shot, number: tmp_path / f"{shot}.png",
        frames_folder=tmp_path / "frames",
        run_folder=tmp_path,
        out=tmp_path,
        params={"step": 2},
    )
    assert sheet.film(context) == {"fps": 12}
    pages = [Image.open(path).convert("RGB") for path in made]
    assert [page.size for page in pages] == [sheet.FILM] * 2
    assert pages[0].getpixel((400, 400)) == (255, 0, 0) and pages[0].getpixel((1400, 400)) == (0, 128, 0)
    assert pages[0].tobytes() != pages[1].tobytes()  # the hour and the shade
