"""The songs recipe without a model: lengths, cuts, word times on made-up sounds."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")

RECIPE = Path(__file__).parents[1] / "src" / "hf_blender" / "recipes" / "songs"
MODULES = ("cut", "fit", "report", "timing")


def load(name: str):
    if name in ("cut", "report"):  # they need hf_blender.audio, which needs scipy
        pytest.importorskip("scipy")
    return __import__(name)


@pytest.fixture
def songs(monkeypatch):
    """The modules of the recipe, imported as a Job does: from its own folder."""
    monkeypatch.syspath_prepend(str(RECIPE))
    for name in MODULES:
        sys.modules.pop(name, None)
    yield load
    for name in MODULES:
        sys.modules.pop(name, None)


# fit.py --------------------------------------------------------------------

LYRICS = "[Verse 1]\nMon chat a deux tapis ?\nIl dort (il dort)\n\n[Chorus]\nLa lune est là !"


def test_the_command_line_can_import_fit():
    from hf_blender.recipes.songs import fit

    assert fit.suggest("") == fit.INSTRUMENTAL


def test_parse(songs):
    words, lines, sections = songs("fit").parse(LYRICS)
    assert [w["text"] for w in words][:5] == ["Mon", "chat", "a", "deux", "tapis\u00a0?"]
    assert [w["backing"] for w in words if w["line"] == 1] == [False, False, True, True]
    assert [line["text"] for line in lines] == ["Mon chat a deux tapis ?", "Il dort (il dort)", "La lune est là !"]
    assert sections == [{"name": "Verse 1", "lines": [0, 1]}, {"name": "Chorus", "lines": [2]}]


@pytest.mark.parametrize(
    "word, count",
    [
        ("home", 1),
        ("lune", 1),
        ("table", 2),
        ("water", 2),
        ("the", 1),
        ("Straße", 2),
        ("été", 2),
        ("さくら", 3),
        ("12", 4),
    ],
)
def test_syllables(songs, word, count):
    assert songs("fit").syllables(word) == count


def test_too_many_words_are_told_before_paying(songs):
    fit = songs("fit")
    long = "the river carries every letter home\n" * 25
    assert "whole lines will be missing" in fit.warning(long, "folk", 30)
    assert f"{fit.suggest(long, 'folk')} s would do" in fit.warning(long, "folk", 110)
    assert fit.warning(long, "folk", fit.suggest(long, "folk")) is None
    assert fit.suggest(long, "a rapper, boom bap") < fit.suggest(long, "folk")
    assert "two songs" in fit.warning(long * 3, "folk", 240)
    assert "without a voice" in fit.warning("hello my friend", "folk", 120)
    assert fit.warning("[Instrumental]", "folk", 120) is None


def test_the_warning_begins_where_the_study_saw_words_get_lost(songs):
    fit = songs("fit")
    line = "la la la la la la la la la la\n"  # 10 syllables
    assert fit.warning(line * 3, "folk", 20) is None and "24 s would do" in fit.warning(line * 3, "folk", 19)
    assert fit.warning(line * 5, "French rap", 20) is None and "24 s would do" in fit.warning(
        line * 5, "French rap", 19
    )


def test_section_names_that_the_singer_does_not_know(songs):
    plain = songs("fit").plain_tags
    assert plain("[Build]\nGo\n[drop 2]\nOh") == "[Pre-Chorus]\nGo\n[Chorus 2]\nOh"
    assert plain("[Refrain]\n[Couplet 1]\n[Pont]\n[Hook]\n[Build-up]") == (
        "[Chorus]\n[Verse 1]\n[Bridge]\n[Chorus]\n[Pre-Chorus]"
    )
    assert plain("[Verse 1]\nA drop, a [Bridge]\n[Dropout]") == "[Verse 1]\nA drop, a [Bridge]\n[Dropout]"


# cut.py --------------------------------------------------------------------

SR = 48000


def song(seconds: float, bpm=120.0, first=0.5):
    """A click on each beat (louder on the first of four) over a hum, then half a second of silence."""
    pytest.importorskip("scipy")
    from hf_blender.audio.beats import BeatGrid

    t = np.arange(int(seconds * SR)) / SR
    x = 0.05 * np.sin(2 * np.pi * 110 * t)
    grid = BeatGrid(bpm, seconds, first, info={"confidence": 5})
    grid.downbeats = list(range(0, len(grid.beats), 4))
    for number, beat in enumerate(grid.beats):
        at = int(beat * SR)
        x[at : at + 400] += (0.9 if number % 4 == 0 else 0.5) * np.hanning(400)[: len(x) - at]
    x[: int(0.1 * SR)] = 0
    return np.stack([x, x], 1), grid


def clicks(audio):
    """Seconds of the loud clicks."""
    loud = np.flatnonzero(audio[:, 0] > 0.7)
    return loud[np.r_[True, np.diff(loud) > 4000]] / SR


def test_bars_leave_where_nobody_sings(songs):
    cut = songs("cut")
    audio, grid = song(40)
    words = [(4.6, 5.0), (5.1, 8.0), (20.7, 21.4), (21.5, 26.0)]
    out, how, facts = cut.fit(audio, grid, words, 32.0)
    assert len(out) == 32 * SR and facts["ending"] == "real" and facts["joins"]
    moved = cut.move(grid, how)
    assert moved.offset == 0 and moved.downbeats[0] == 0  # the first downbeat is at 0
    assert all(min(abs(moved.time(b) - click) for b in moved.downbeats) < 0.01 for click in clicks(out))
    places = [(how.place(a), how.place(b)) for a, b in words]
    assert all(b2 - a2 == pytest.approx(b - a) for (a, b), (a2, b2) in zip(words, places))
    for (a, b), (a2, _) in zip(words, places):  # the very same samples
        mine, there = audio[round(a * SR) : round(b * SR)], out[round(a2 * SR) : round(a2 * SR) + round((b - a) * SR)]
        assert np.abs(mine - there).max() < 0.02


def test_a_word_is_never_cut_in_two(songs):
    cut = songs("cut")
    audio, grid = song(40)
    words = [(a, a + 0.9) for a in np.arange(1, 38, 1.0)]  # no place to take a bar from
    out, how, facts = cut.fit(audio, grid, words, 20.0)
    assert len(out) == 20 * SR and facts["ending"] == "faded" and not facts["joins"]
    whole = [w for w in words if None not in (how.place(w[0]), how.place(w[1]))]
    last = how.place(whole[-1][1])
    assert last <= 20 and np.abs(out[-100:]).max() < 1e-3
    crossing = [how.place(a) for a, b in words if how.place(a) is not None and how.place(b) is None]
    assert all(np.abs(out[round(a * SR) :]).max(initial=0) < 0.35 for a in crossing)


def test_a_voice_before_the_first_downbeat_stays(songs):
    cut = songs("cut")
    audio, grid = song(20, first=1.7)
    _, how, _ = cut.fit(audio, grid, [(0.4, 1.0), (2.0, 3.0)], 20)
    assert how.place(0.4) is not None
    moved = cut.move(grid, how)
    assert moved.time(moved.downbeats[0]) == pytest.approx(how.place(1.7), abs=1e-3)


def test_a_short_song_ends_in_silence(songs):
    cut = songs("cut")
    audio, grid = song(12)
    out, _, facts = cut.fit(audio, grid, [(1, 2)], 15.0)
    assert len(out) == 15 * SR and facts["quiet_end"] > 2.5 and facts["ending"] == "real"


# timing.py -----------------------------------------------------------------


def heard(sung: list[tuple[int, float, float]], words: list[list[int]], frames: int):
    """What `hear` would give for words that are sung (number, start, end): each letter has its share of the word."""
    logp, bounds, level = np.full((frames, 8), -9.0), np.full((2 * frames, 2), -7.0), np.full(2 * frames, -60.0)
    logp[:, 0] = -0.05
    pieces = np.full((frames // 4 + 1, len(words) + 2), -9.0)
    pieces[:, -1] = -0.05
    for number, start, end in sung:
        a, b = round(start * 50), round(end * 50)
        for i, frame in enumerate(np.linspace(a, b - 1, len(words[number])).round().astype(int)):
            logp[frame] = -9
            logp[frame, words[number][i]] = -0.05
        bounds[2 * a, 0] = bounds[2 * b, 1] = -0.1
        level[2 * a : 2 * b] = -3
        pieces[a // 4, [number, -1]] = -0.05, -9
    return {
        "letters": logp, "tokens": words, "pieces": pieces, "piece_tokens": [[i] for i in range(len(words))],
        "bounds": bounds, "level": level,
    }  # fmt: skip


def test_words_are_found_at_their_time(songs):
    timing = songs("timing")
    words, sung = [[1, 2, 3], [4, 4], [5, 1, 2], [3, 6]], [(0, 1.0, 1.4), (1, 1.4, 2.0), (2, 3.0, 3.5), (3, 3.6, 4.2)]
    found = timing.locate(heard(sung, words, 300), [0, 0, 1, 1])
    for (_, start, end), (a, b, sure) in zip(sung, found):
        assert a == pytest.approx(start, abs=0.04) and b == pytest.approx(end, abs=0.04) and sure > 0.9


def test_a_line_that_is_not_sung_is_left_out(songs):
    timing = songs("timing")
    words = [[1, 2, 3], [4, 5], [5, 1, 2, 6], [3, 6, 1, 4], [2, 6, 5]]
    found = timing.locate(heard([(0, 1.0, 1.4), (1, 1.5, 2.0), (4, 3.0, 3.6)], words, 300), [0, 0, 1, 1, 2])
    assert [time is not None for time in found] == [True, True, False, False, True]


# report.py -----------------------------------------------------------------


def test_captions_have_the_form_of_a_narration(songs):
    report = songs("report")
    times = [(i * 0.5 + 1, i * 0.5 + 1.4, 0.9) for i in range(5)] + [None] * 4 + [(9, 9.5, 0.9)] * 4
    timed = report.captions(LYRICS, times, 12.0, "a model")
    assert json.loads(json.dumps(timed)) == timed
    assert [w["text"] for w in timed["words"]][-1] == "là\u00a0!" and timed["lines"][1]["start"] is None
    assert [w["text"] for w in timed["missing"]] == ["Il", "dort", "(il", "dort)"]
    assert timed["words"][0]["sure"] == 0.9
    assert timed["sections"][0]["start"] == 1 and timed["groups"][0]["words"][0]["text"] == "Mon"


def test_the_take_that_sings_all_its_words_wins(songs):
    report = songs("report")
    good = {
        "words": 20, "sung": 1.0, "sure": 0.95, "clear": 1.0, "missing": [], "unsure": [], "bpm": 60.1, "asked_bpm": 120, "bpm_confidence": 3.0,
        "ending": "real", "quiet_end": 0.4, "quality": {"longest_silence_s": 0.5, "clipped_samples": 0},
    }  # fmt: skip
    score, warnings = report.judge(good)
    assert score > 0.9 and not warnings
    lost = report.judge(
        good | {"sung": 0.6, "missing": [{"text": "moon", "line": 0}] * 3 + [{"text": "star", "line": 2}]}
    )
    assert lost[0] < score and '4 of 20 words are not in the song: "moon moon moon", "star"' in lost[1][0]
    unsure = report.judge(good | {"sure": 0.7, "unsure": [{"text": "moon"}] * 6})
    assert unsure[0] < score and "6 words are not sure" in unsure[1][0]
    slow = report.judge(good | {"bpm": 100, "quiet_end": 5, "ending": "faded"})
    assert slow[0] < score and len(slow[1]) == 3


def test_a_take_is_good_enough_when_its_words_are_sure(songs):
    report = songs("report")
    take = {"words": 20, "sung": 1.0, "clear": 0.95, "score": 0.95}
    assert report.enough(take, "en") and report.enough({"words": 0}, "en")
    assert not report.enough(take | {"clear": 0.8}, "en") and not report.enough(take | {"score": 0.85}, "en")
    assert report.enough(take | {"clear": 0.0, "score": 0.7}, "ja")  # there the confidence says nothing


def test_the_tempo_at_half_or_double_is_the_same(songs):
    report = songs("report")
    assert report.tempo_error(60, 120) == report.tempo_error(240, 120) == 0 == report.tempo_error(97, 0)
    assert report.tempo_error(90, 120) == pytest.approx(0.25)


def test_sections_of_the_captions_are_put_on_beats(songs):
    report = songs("report")
    from hf_blender.audio.beats import BeatGrid

    timed = {
        "sections": [
            {"name": "Verse 1", "start": 1.1},
            {"name": "Lost", "start": None},
            {"name": "Chorus", "start": 4.4},
        ]
    }
    sections = report.sections_on(BeatGrid(120, 10.0, 0.0), timed)
    assert [s["name"] for s in sections] == ["verse 1", "chorus"]
    assert [(s["start"], s["end"]) for s in sections] == [(1.0, 4.5), (4.5, 10.0)]


# recipe.py -----------------------------------------------------------------


@pytest.fixture
def recipe(songs, monkeypatch):
    """The recipe with models that sing at once. Turbo sings half of the words."""
    pytest.importorskip("scipy")
    shared = RECIPE.parent / "shared"
    monkeypatch.syspath_prepend(str(shared))
    monkeypatch.delenv("SPACES_ZERO_GPU", raising=False)
    calls: list = []
    about = {"name": "a model", "id": "me/model", "revision": "1"}

    def sing(name, style, lyrics, length, seed, *_, **asked):
        calls.append((name, seed, lyrics))
        return name

    voice = SimpleNamespace(cpu=lambda: SimpleNamespace(numpy=lambda: "voice"))
    fake = {
        "singer": SimpleNamespace(
            SINGERS={"turbo": about, "sft": about}, pipes={"turbo": 1, "sft": 1}, sing=sing,
            model=lambda name: {"id": f"me/{name}", "revision": "1"}, gpu_seconds=lambda name, *_: {"turbo": 1, "sft": 12}[name],
        ),
        "separate": SimpleNamespace(MODEL={}, FILE="", voice=lambda song, rate: voice),
        "hear": SimpleNamespace(LETTERS={}, BOUNDS={}, hear=lambda *_: "heard"),
    }  # fmt: skip
    for name, module in fake.items():
        monkeypatch.setitem(sys.modules, name, module)
    sys.modules.pop("recipe", None)
    module = __import__("recipe")

    def examined(sung, work, settings):
        good = module.good(sung["singer"])
        facts = {
            "take": sung["number"],
            "singer": sung["singer"],
            "words": 4,
            "sung": good,
            "clear": good,
            "score": good,
        }
        return module.Examined(None, None, None, facts)

    module.good = lambda name: 0.5 if name == "turbo" else 1.0
    monkeypatch.setattr(module, "examined", examined)
    monkeypatch.setattr(module, "write", lambda take, name, folder: [folder / f"{name}.song.flac"])
    yield module, calls
    sys.modules.pop("recipe", None)
    sys.modules.pop("host", None)


def run(recipe, tmp_path, **given):
    from host import drain, settings_of

    settings = settings_of(recipe, {"takes": 2, **given})
    work = recipe.prepare({"style": "folk", "lyrics": "[Drop]\nOh my little boat"}, settings)
    result = drain(recipe.generate(work, settings), lambda *_: None)
    return recipe.finish(result, settings, tmp_path)


def test_the_second_singer_comes_when_words_are_missing(recipe, tmp_path):
    module, calls = recipe
    files, facts = run(module, tmp_path)
    assert [call[:2] for call in calls] == [("turbo", 0), ("turbo", 1), ("sft", 0), ("sft", 1)]
    assert calls[0][2].startswith("[Chorus]")
    assert [take["singer"] for take in facts["takes"]] == ["turbo", "turbo", "sft", "sft"]
    assert "take-4.song.flac" in files and facts["best"] == 3 and facts["enough"]


def test_the_second_singer_stays_away_when_the_first_is_good(recipe, tmp_path):
    module, calls = recipe
    module.good = lambda name: 1.0
    assert run(module, tmp_path)[1]["enough"] and {call[0] for call in calls} == {"turbo"}


def test_a_space_only_says_that_words_are_missing(recipe, tmp_path, monkeypatch):
    module, calls = recipe
    monkeypatch.setenv("SPACES_ZERO_GPU", "1")
    assert not run(module, tmp_path)[1]["enough"] and {call[0] for call in calls} == {"turbo"}
    settings = {"duration": 60, "takes": 2, "steps": 0}
    turbo, sft = (module.gpu_seconds(None, {**settings, "singer": name}) for name in ("auto", "sft"))
    assert sft > 2 * turbo
    assert run(module, tmp_path, singer="sft")[1]["enough"] and calls[-1][0] == "sft"
