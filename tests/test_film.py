"""film.toml, the timeline and what gets rendered. No network, no Blender, no numpy."""

import json
import shutil
import textwrap
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from hf_blender import spec as render_spec
from hf_blender.film import catalog, formats, narrate, soundtrack, spec, timeline
from hf_blender.film.cli import _part_folder, still_frames
from hf_blender.film.shots import helpers, render_job, render_shots, still_job
from hf_blender.film.units import BeatGrid, Time
from hf_blender.spec import Settings, UserError

ROOT = Path(__file__).parent.parent
FILMS = [ROOT / "src/hf_blender/film/templates/totem", ROOT / "examples/transitions", ROOT / "examples/text-styles"]


@pytest.fixture
def film(tmp_path):
    """Writes a film folder and loads it. Shots named in the TOML get an empty script."""

    def make(toml: str, scripts: dict[str, str] | None = None, **overrides):
        (tmp_path / "shots").mkdir(exist_ok=True)
        for name, source in ({"a": "", "b": "", "c": ""} | (scripts or {})).items():
            (tmp_path / "shots" / f"{name}.py").write_text(source or "def build(ctx):\n    pass\n")
        (tmp_path / "film.toml").write_text(textwrap.dedent(toml))
        return spec.load(tmp_path, **overrides)

    return make


HEAD = '[film]\ntitle = "T"\nfps = 30\n'


def shot(name, duration, extra=""):
    value = f'"{duration}"' if isinstance(duration, str) else duration
    return f'[[shot]]\nid = "{name}"\nduration = {value}\n{extra}\n'


@pytest.mark.parametrize("folder", FILMS, ids=lambda p: p.name)
def test_shipped_films_are_valid(folder):
    film = spec.load(folder)
    assert timeline.build(film).length > 0
    assert render_shots(film)


def test_all_problems_are_reported_at_once_with_hints(film):
    with pytest.raises(spec.FilmError) as error:
        film(
            """
            [film]
            title = "T"
            qualty = "high"
            [[shot]]
            id = "a"
            duration = "long"
            transition = "crosfade"
            [[text]]
            style = "titel"
            text = "x"
            shot = "z"
            """
        )
    message = str(error.value)
    for part in ('did you mean "quality"', "cannot read the time 'long'", 'did you mean "crossfade"', 'did you mean "title"',
                 '"z" is unknown', '[[shot]] 1 "a"'):  # fmt: skip
        assert part in message


def test_missing_script_and_missing_tempo_are_explained(film):
    with pytest.raises(spec.FilmError, match="there is no shots/ghost.py"):
        film(HEAD + shot("ghost", 1))
    with pytest.raises(spec.FilmError, match="need a tempo"):
        film(HEAD + shot("a", "4b"))


def test_transitions_are_paid_with_handles_and_keep_the_length(film):
    line = timeline.build(film(HEAD + shot("a", 2, 'transition = "crossfade"') + shot("b", 2)))
    first, second = line.clips
    assert line.length == 120
    assert (first.head, first.tail, second.head, second.tail) == (0, 9, 9, 0)
    assert first.scene_frames == range(101, 170) and second.scene_frames == range(92, 161)
    cut = line.cuts[0]
    assert (cut.start, cut.end) == (51, 69)
    assert [i for i, _ in line.sources(51)] == [0, 1] and line.sources(50) == [(0, 151)]
    assert 0 < cut.progress(51) < cut.progress(68) < 1


def test_transition_without_overlap_needs_no_handles(film):
    line = timeline.build(film(HEAD + shot("a", 2, 'transition = "whip"') + shot("b", 2)))
    assert [clip.head + clip.tail for clip in line.clips] == [0, 0]
    assert line.sources(59) == [(0, 160)] and line.sources(60) == [(1, 101)]


def test_overlapping_transitions_are_refused(film):
    slow = 'transition = { type = "crossfade", duration = 2 }'
    with pytest.raises(spec.FilmError, match="too short"):
        timeline.build(film(HEAD + shot("a", 3, slow) + shot("b", 1, slow) + shot("c", 3)))


def test_beats_do_not_drift(film):
    audio = "[audio]\nbpm = 128\n"
    line = timeline.build(film(HEAD + audio + "".join(shot(n, "7b") for n in "abc")))
    assert [clip.end for clip in line.clips] == [round(7 * k * 60 / 128 * 30) for k in (1, 2, 3)]


def test_whole_beats_land_on_a_beat():
    grid = BeatGrid((0.1, 0.6, 1.1, 1.6))
    assert grid.advance(0.0, 2) == pytest.approx(1.1)  # the first shot takes up the offset of the track
    assert grid.advance(1.1, 10) == pytest.approx(6.1)  # the tempo goes on after the list
    assert Time.parse("2.5s") == Time(2.5) and Time.parse("8b").unit == "b" and Time.parse("12f").unit == "f"


def test_formats_cut_only_when_no_pixel_is_invented():
    wide, tall, square = (formats.Format.make(n, 1080) for n in ("16:9", "9:16", "1:1"))
    assert formats.plan_sources([wide, tall, square], set()) == {"16:9": "16:9", "9:16": "9:16", "1:1": "16:9"}
    assert formats.plan_sources([wide, square], {"1:1"})["1:1"] == "1:1"
    big = formats.Format.make("16:9", 2160)
    assert tall.can_reuse(big)
    assert (tall.width, tall.height) == (1080, 1920)


def test_render_shots_send_only_what_a_script_uses(film):
    scripts = {"a": "import tools\n\ndef build(ctx):\n    ctx.palette\n", "tools": "SIZE = 1\n", "b": ""}
    loaded = film(HEAD + shot("a", 1) + shot("b", 1), scripts)
    first, second = render_shots(loaded)
    assert "palette" in first.params["film"] and "palette" not in second.params["film"]
    assert [p.name for p in helpers(loaded.root / "shots/a.py")] == ["tools.py"]
    assert "tools.py" in first.files()


def test_a_new_version_of_a_kit_module_renders_the_shots_that_use_it(film, tmp_path, monkeypatch):
    package = tmp_path / "package"
    shutil.copytree(render_spec.PACKAGE, package, ignore=shutil.ignore_patterns("__pycache__", "fonts", "templates"))
    monkeypatch.setattr(render_spec, "PACKAGE", package)
    loaded = film(HEAD + shot("a", 2))
    script = loaded.root / "shots" / "a.py"

    def key():
        [one] = render_shots(loaded)
        return one.key(one.settings)

    script.write_text("def build(ctx):\n    ctx.kit.light.studio()\n")
    before = key()
    with open(package / "kit" / "scatter.py", "a") as file:
        file.write("CHANGED = 1  # a module that this shot does not use\n")
    assert key() == before
    with open(package / "kit" / "light.py", "a") as file:
        file.write("# a comment\n")
    assert key() == before
    with open(package / "kit" / "light.py", "a") as file:
        file.write("CHANGED = 1\n")
    assert key() != before


def test_a_longer_transition_adds_frames_but_keeps_the_hash(film):
    keys, counts = set(), []
    for seconds in (0.4, 1.0):
        loaded = film(
            HEAD + shot("a", 2, f'transition = {{ type = "crossfade", duration = {seconds} }}') + shot("b", 2)
        )
        one = render_shots(loaded)[0]
        keys.add(one.key(one.settings))
        counts.append(len(one.only))
    assert len(keys) == 1 and counts == [66, 75]


def test_animatic_renders_one_frame_in_n(film):
    one = render_shots(film(HEAD + shot("a", 1)), step=6)[0]
    assert one.only == [101, 107, 113, 119, 125]


def test_blend_shots_are_shifted_to_their_own_frames(film, tmp_path):
    (tmp_path / "scene.blend").write_bytes(b"BLENDER")
    one = render_shots(film(HEAD + shot("a", 1, 'blend = "scene.blend"\nblend_start = 250\ncamera = "Cam"')))[0]
    assert one.only == list(range(250, 280)) and one.camera == "Cam" and one.context is None


def test_default_text_duration_stops_at_the_end_of_its_shot(film):
    text = '[[text]]\nstyle = "lower_third"\ntext = "N"\nshot = "a"\nat = 0.5\n'
    line = timeline.build(film(HEAD + shot("a", 2) + shot("b", 5) + text))
    assert (line.texts[0].start, line.texts[0].end) == (15, 60)


def test_words_leave_before_the_transition(film):
    text = '[[text]]\nstyle = "title"\ntext = "N"\nshot = "a"\n'
    line = timeline.build(film(HEAD + shot("a", 2, 'transition = "crossfade"') + shot("b", 2) + text))
    assert line.texts[0].end == line.cuts[0].start == 51


def test_portrait_values_apply_to_vertical_formats_only(film):
    head = HEAD + 'formats = ["16:9", "9:16"]\n'
    text = '[[text]]\nstyle = "title"\ntext = "N"\nposition = "left"\nportrait = { position = "top" }\n'
    texts = film(head + shot("a", 2) + text).texts
    assert [(t.only, t.position) for t in texts] == [(("16:9",), "left"), (("9:16",), "top")]


def test_catalog_is_consistent():
    for palette in catalog.PALETTES.values():
        assert set(palette) == set(catalog.PALETTE_ROLES)
    fonts = ROOT / "src/hf_blender/film/fonts"
    assert all((fonts / family["file"]).is_file() for family in catalog.FONTS.values())


def test_engine_reaches_the_renderer_and_the_default_keeps_old_hashes(film):
    toml = HEAD + shot("a", 1)
    assert "engine" not in render_shots(film(toml))[0].settings.explicit()
    assert render_shots(film(toml, engine="eevee"))[0].settings.engine == "eevee"
    with pytest.raises(spec.FilmError, match="eevee"):
        film(toml, engine="evee")


def test_crop_chooses_where_a_square_is_cut(film):
    toml = HEAD + 'formats = ["9:16", "16:9", "1:1"]\n'
    assert film(toml + shot("a", 1)).sources["1:1"] == "9:16"
    assert film(toml + 'crop = { "1:1" = "16:9" }\n' + shot("a", 1)).sources["1:1"] == "16:9"
    with pytest.raises(spec.FilmError, match="larger"):
        film(toml + 'crop = { "16:9" = "9:16" }\n' + shot("a", 1))


def test_still_renders_only_what_its_pictures_need(film):
    loaded = film(HEAD + shot("a", 1, 'transition = "crossfade"') + shot("b", 1))
    frames = still_frames(loaded, "0.1,b:0,b:0.5")
    assert frames == [3, 30, 45]
    job = still_job(loaded, "p", frames, None, {})
    assert {s.name: s.only for s in job.shots} == {"a": [104, 131], "b": [101, 116]}
    words = '[[text]]\nstyle = "title"\ntext = "x"\nshot = "b"\n'  # its automatic colour looks at three moments
    loaded_words = film(HEAD + shot("a", 1) + shot("b", 1) + words)
    assert still_job(loaded_words, "p", [45], None, {}).shots[0].only == [101, 116, 122, 130]
    loaded = film(HEAD + shot("a", 1, 'transition = "crossfade"') + shot("b", 1))
    full = {s.name: s.remote(s.settings)["key"] for s in render_shots(loaded)}
    assert all(s.remote(s.settings)["key"] == full[s.name] for s in job.shots)
    with pytest.raises(UserError, match="no shot"):
        still_frames(loaded, "z:1")


def test_leave_is_read_and_checked(film):
    words = '[[text]]\nstyle = "title"\ntext = "x"\n'
    assert film(HEAD + shot("a", 1) + words).texts[0].leave == 0.35
    assert film(HEAD + shot("a", 1) + words + "leave = 0\n").texts[0].leave == 0
    with pytest.raises(spec.FilmError, match="leave"):
        film(HEAD + shot("a", 1) + words + "leave = -1\n")


def music(path, seconds):
    path.parent.mkdir(exist_ok=True)
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", ""))
        file.writeframes(b"\0\0" * round(8000 * seconds))


def test_a_music_of_the_wrong_length_is_refused_until_the_film_says_what_to_do(film, tmp_path):
    music(tmp_path / "audio" / "m.wav", 2)

    def check(seconds, extra=""):
        made = film(HEAD + f'[audio]\nfile = "audio/m.wav"\n{extra}\n' + shot("a", seconds))
        return soundtrack.check(made, timeline.build(made))

    assert "2.00 s" in check(2.1)
    for seconds, problem in ((3, "the last 1.00 s would be silent"), (1, "stop in the middle")):
        with pytest.raises(spec.FilmError, match=problem):
            check(seconds)
        assert "whole bars" in check(seconds, 'fit = "bars"')
    assert "silence" in check(3, 'fit = "cut"') and "fade" in check(1, 'fit = "cut"')


AUDIO_SECONDS = {"solzu": 14, "flight": 40}  # other films may come and go


@pytest.mark.parametrize(
    "path",
    sorted(p for p in (ROOT / "examples/films").glob("*/audio/*.*") if p.stem in AUDIO_SECONDS),
    ids=lambda p: p.name,
)
def test_compressed_music_is_measured_without_any_tool(path, monkeypatch):
    if path.suffix in (".flac", ".ogg"):
        monkeypatch.setattr(soundtrack.subprocess, "run", None)
        assert soundtrack.seconds_of(path) == pytest.approx(AUDIO_SECONDS[path.stem], abs=0.01)


def test_sounds_follow_their_shot_and_change_no_frame(film, tmp_path):
    music(tmp_path / "audio" / "crack.wav", 0.5)
    shots = shot("a", "4b") + shot("b", 2)
    audio = "[audio]\nbpm = 120\n"
    before = [s.key(s.settings) for s in render_shots(film(HEAD + audio + shots))]
    sounds = (
        '[[sound]]\ntype = "impact"\nshot = "b"\nat = "1b"\ngain = -3\n[[sound]]\nfile = "audio/crack.wav"\nat = 0.2\n'
    )
    made = film(HEAD + audio + shots + sounds)
    built = timeline.build(made)
    assert [round(at, 3) for _, at in built.sounds] == [2.5, 0.2]
    assert soundtrack.built_in_events(built) == [{"type": "impact", "t": 2.5, "gain_db": -3.0}]
    assert [s.key(s.settings) for s in render_shots(made)] == before
    with pytest.raises(spec.FilmError, match="outside of the film"):
        timeline.build(film(HEAD + shots.replace('"4b"', "2") + '[[sound]]\ntype = "click"\nat = 9\n'))
    with pytest.raises(spec.FilmError, match='did you mean "whoosh"'):
        film(HEAD + shot("a", 1) + '[[sound]]\ntype = "woosh"\n')


def test_captions_of_a_song(film, tmp_path):
    words = [["Bring", 0.4, 0.7, 0], ["toys,", 0.8, 1.1, 0], ["old", 1.2, 1.4, 0], ["ones.", 1.5, 1.8, 0], ["Hey", 1.9, 2.6, 1]]
    song = {"voice": "sung", "words": [dict(zip(("text", "start", "end", "line"), w)) for w in words]}
    (tmp_path / "captions.json").write_text(json.dumps(song))
    head = HEAD + '[captions]\nfile = "captions.json"\n'
    first, second = film(head + shot("a", 3)).texts
    assert first.options["max_words"] == 0 and (first.color, first.plate) == (second.color, second.plate) == ("#FFFFFF", 0.85)
    assert first.at.value + first.duration.value <= second.at.value  # never two at once
    dark = '[palette]\nbase = "clay"\naccent = "#40210A"\n'  # brown words on a black box
    assert film(dark + head + shot("a", 3)).texts[0].options["highlight"] == "#FFD35A"
    chosen = head + 'color = "#101010"\nhighlight = "accent"\nmax_words = 3\n'
    assert film(dark + chosen + shot("a", 3)).texts[0].options == first.options | {"highlight": "accent", "max_words": 3}


def test_a_song_that_is_longer_says_what_the_last_shot_needs(film, tmp_path):
    with wave.open(str(tmp_path / "song.wav"), "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", ""))
        file.writeframes(bytes(2 * 8000 * 4))
    made = film(HEAD + '[audio]\nfile = "song.wav"\n' + shot("a", 2) + shot("b", 1.5))
    with pytest.raises(spec.FilmError, match='duration = 2.00 for the last shot, "b"'):
        soundtrack.check(made, timeline.build(made))


def test_captions_come_from_the_narration(film, tmp_path):
    words = [["Hello", 0.4, 0.7, 0], ["there.", 0.8, 1.1, 0], ["Bye.", 1.5, 1.8, 1]]
    narration = {"words": [dict(zip(("text", "start", "end", "line"), w)) for w in words]}
    (tmp_path / "captions.json").write_text(json.dumps(narration))
    head = HEAD + '[captions]\nfile = "captions.json"\nsize = 50\n'
    texts = film(head + shot("a", 3)).texts
    assert [(t.style, t.text, t.at.value, t.size) for t in texts] == [
        ("caption", "Hello there.", 0.3, 50),
        ("caption", "Bye.", 1.4, 50),
    ]
    assert texts[0].options["words"] == [["Hello", 0.1], ["there.", 0.5]]
    for wrong, problem in (("sizes = 3", "sizes"), ('text = "x"', "comes from the narration")):
        with pytest.raises(spec.FilmError, match=problem):
            film(head + wrong + "\n" + shot("a", 3))


BEATS = "[audio]\nbpm = 60\n"


def test_a_shot_knows_its_place_only_when_it_asks(film):
    script = "def build(ctx):\n    ctx.film_beat(ctx.start)\n"
    toml = HEAD + BEATS + shot("a", 1.5) + shot("b", 2.0) + shot("c", 1.0)
    first, second, _ = render_shots(film(toml, {"b": script}))
    assert "film_start" not in first.params["film"] and second.params["film"]["film_start"] == 45
    assert second.params["film"]["film_beats"] == {"first": 1, "frames": [86, 116, 146, 176]}  # the cut is on beat 1.5
    moved = film(toml.replace("duration = 1.5", "duration = 1.0"), {"b": script})
    keys = [[s.key(s.settings) for s in render_shots(f)] for f in (film(toml, {"b": script}), moved)]
    assert keys[0][1] != keys[1][1] and keys[0][2] == keys[1][2]


def words(*said: tuple[str, float, float]) -> str:
    return json.dumps({"words": [{"text": t, "start": a, "end": b, "line": 0} for t, a, b in said]})


def test_the_words_of_a_shot(film, tmp_path):
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio" / "captions.json").write_text(
        words(("Then", 0.9, 1.1), ("the", 1.2, 1.3), ("light.", 1.4, 2.4))
    )
    scripts = {"b": "def build(ctx):\n    ctx.word('light')\n"}
    first, second = render_shots(film(HEAD + shot("a", 1.0) + shot("b", 2.0), scripts))
    assert "words" not in first.params["film"]
    assert second.params["film"]["words"] == [["the", 107, 110], ["light.", 113, 143]]


def test_a_part_of_the_film_has_the_frames_of_the_whole(film):
    toml = '[film]\ntitle = "T"\nfps = 10\nformats = ["16:9", "9:16"]\n'
    toml += shot("a", 2.0, 'transition = { type = "crossfade", duration = 0.4 }') + shot("b", 2.0) + shot("c", 1.0)
    loaded = film(toml)
    whole = {s.name: s for s in render_job(loaded, "p").shots}
    job = render_job(loaded, "p", only=["b"], formats=["9:16"])
    assert {s.name: (s.only[0], len(s.only)) for s in job.shots} == {"a-9x16": (121, 2), "b-9x16": (101, 20)}
    for part in job.shots:
        full = whole[part.name]
        assert part.key(part.settings) == full.key(full.settings) and set(part.only) <= set(full.only)
    assert (
        job.finish.params["shots"] == ["b"] and job.finish.cpu_seconds < render_job(loaded, "p").finish.cpu_seconds / 4
    )
    animatic = render_job(loaded, "p", step=5, only=["c"])
    assert [s.only for s in animatic.shots] == [[101, 106]] * 2
    line = timeline.build(loaded)
    assert timeline.parts(line, ["a", "b"]) == [range(40)] and timeline.parts(line, ["c", "a"]) == [
        range(20),
        range(40, 50),
    ]


def test_narration_lines_are_placed_on_shots(film, tmp_path):
    loaded = film(HEAD + '[narration]\nvoice = "am_michael"\n' + shot("a", 1.5) + shot("b", 2.0))
    line = timeline.build(loaded)
    (tmp_path / "audio").mkdir()
    text = tmp_path / "audio" / "narration.txt"
    text.write_text("# a comment\na:0.5: Hello: you.\n\nb:0.25: Then the light.\n3: Bye.\nNo time here.\n")
    assert narrate.placed_lines(loaded, line) == [
        "0.5: Hello: you.",
        "1.75: Then the light.",
        "3: Bye.",
        "No time here.",
    ]
    text.write_text("ghost:1: Boo.\n9: Late.\n")
    with pytest.raises(UserError) as error:
        narrate.placed_lines(loaded, line)
    assert "no shot 'ghost'" in str(error.value) and "after the end of the film" in str(error.value)
    spoken = [{"text": "Hello", "asked": 0.5, "start": 0.5, "end": 1.9}]
    spoken += [{"text": "Then", "asked": 1.75, "start": 1.9, "end": 3.6}]
    first, second = narrate.check(spoken, line)
    assert first["shot"] == "a" and "ends 0.40 s after its shot" in first["note"] and "0.15 s too long" in first["note"]
    assert second["shot"] == "b" and "cut by the end" in second["note"] and "moved by 0.15 s" in second["note"]


def test_a_film_may_name_its_narration_before_it_is_spoken(tmp_path):
    (tmp_path / "shots").mkdir()
    (tmp_path / "shots" / "a.py").write_text("def build(ctx): pass\n")
    toml = '[film]\ntitle = "x"\n[captions]\n[[shot]]\nid = "a"\nduration = 2\n[[sound]]\nfile = "audio/narration.flac"\nat = 0\n'
    (tmp_path / "film.toml").write_text(toml)
    with pytest.raises(spec.FilmError, match="film narrate` makes it"):
        spec.load(tmp_path)
    assert spec.load(tmp_path, narrating=True).title == "x"


def test_another_resolution_has_its_own_folder(film):
    folder = film(HEAD + shot("a", 1)).root

    def place(resolution, shots=None):
        args = SimpleNamespace(film=folder, resolution=resolution, shot=shots)
        return _part_folder(args, spec.load(folder, **({"resolution": resolution} if resolution else {})))

    assert place(None) == "" and place("1080p") == "" and place("720p") == "720p"
    assert place("4k", ["a"]) == "4k/a" and place(None, ["a"]) == "a"


def test_a_script_on_a_blend_starts_at_the_frame_of_the_blend(film, tmp_path):
    """An existing scene with one script per shot: the frames keep their numbers, both files are in the hash."""
    (tmp_path / "set.blend").write_bytes(b"BLENDER")
    extra = 'script = "shots/a.py"\nblend = "set.blend"\nblend_start = 250'
    source = "def build(ctx):\n    ctx.words\n    ctx.film_time\n"
    [one] = render_shots(film(HEAD + shot("a", 1, extra), {"a": source}))
    assert one.source.name == "a.py" and one.base.name == "set.blend" and one.only == list(range(250, 280))
    assert one.params["film"]["first"] == 250 and "runtime_blend" in one.context
    [alone] = render_shots(film(HEAD + shot("a", 1), {"a": source}))
    assert alone.base is None and "first" not in alone.params["film"] and alone.key(Settings()) != one.key(Settings())
    before = one.key(Settings())
    (tmp_path / "set.blend").write_bytes(b"BLENDER2")
    [changed] = render_shots(film(HEAD + shot("a", 1, extra), {"a": source}))
    assert changed.key(Settings()) != before


def test_a_draft_renders_the_film_with_a_raw_look(film):
    one = film(HEAD + shot("a", 1) + shot("b", 1), resolution="480p", outputs=["preview"])
    job = render_job(one, "p", 2, {"resolution": "480p"}, {"name": "eevee"}, kind="draft", publish="draft")
    assert {s.look["name"] for s in job.shots} == {"eevee"} and job.finish.params["step"] == 2
    assert "source/film.toml" in job.project_files and "source/shots/a.py" in job.project_files
