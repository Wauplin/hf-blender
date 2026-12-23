"""Objective checks of the soundtrack generator. Run: pytest tests/audio (needs numpy, scipy, soundfile)."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

from hf_blender.audio import (  # noqa: E402
    MOODS,
    SFX,
    BeatGrid,
    check,
    detect_beats,
    loudness,
    make_soundtrack,
    mix,
    suggest_bpm,
    true_peak_db,
)
from hf_blender.audio.compose import SCALES, resolve_sections  # noqa: E402
from hf_blender.audio.dsp import SR, saw, sine  # noqa: E402
from hf_blender.audio.fit import fit_to_duration  # noqa: E402
from hf_blender.audio.narrate import group_words, parse_line, to_srt  # noqa: E402

FILM = [
    {"name": "intro", "beats": 8},
    {"name": "build", "beats": 8},
    {"name": "climax", "beats": 16},
    {"name": "outro", "beats": 8},
]


@pytest.fixture(scope="module")
def tracks():
    return {mood: make_soundtrack(mood, duration=20, sections=FILM, seed=3) for mood in MOODS}


@pytest.mark.parametrize("mood", MOODS)
def test_master_is_clean(tracks, mood):
    track = tracks[mood]
    report = check(track.audio)
    assert len(track.audio) == 20 * SR
    assert abs(report["lufs"] + 14) < 0.3
    assert report["true_peak_db"] < -1
    assert report["clipped_samples"] == 0
    assert report["longest_silence_s"] < 0.6
    assert report["last_50ms_db"] < -45  # a real ending, not a cut


@pytest.mark.parametrize("mood", MOODS)
def test_notes_stay_in_key(tracks, mood):
    """Energy of the pitch classes of the scale, on the harmonic part of the spectrum (100 Hz to 1 kHz)."""
    track = tracks[mood]
    tonic = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"].index(track.grid.info["key"].split()[0])
    size = 16384
    mono = track.music.mean(axis=1)
    spectrum = sum(
        np.abs(np.fft.rfft(mono[i : i + size] * np.hanning(size))) ** 2 for i in range(0, len(mono) - size, size)
    )
    freqs = np.fft.rfftfreq(size, 1 / SR)
    use = (freqs > 130) & (freqs < 1000)
    classes = (np.round(12 * np.log2(freqs[use] / 440) + 69) - tonic) % 12
    inside = np.isin(classes, SCALES[MOODS[mood].scale])
    assert spectrum[use][inside].sum() / spectrum[use].sum() > 0.93


@pytest.mark.parametrize("mood", ["upbeat", "corporate", "lofi", "playful"])
def test_detected_beats_match_the_grid(tracks, mood):
    found, grid = detect_beats(tracks[mood].audio), tracks[mood].grid
    assert abs(found.bpm - grid.bpm) < 0.3
    assert abs((found.offset + grid.beat_s / 2) % grid.beat_s - grid.beat_s / 2) < 0.025


def test_same_seed_same_audio_other_seed_other_audio():
    a, b, c = (make_soundtrack("playful", duration=6, seed=s).audio for s in (1, 1, 2))
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_events_land_on_their_time():
    events = [{"type": kind, "t": 4.0} for kind in ("impact", "whoosh", "riser")]
    for event in events:
        sfx = np.abs(make_soundtrack("ambient", duration=8, events=[event], auto_sfx=False).sfx).max(axis=1)
        smooth = np.convolve(sfx, np.ones(480) / 480, "same")
        assert abs(smooth.argmax() / SR - 4.0) < 0.12, event


@pytest.mark.parametrize("kind", SFX)
def test_every_effect_renders(kind):
    audio, anchor = SFX[kind](np.random.default_rng(0))
    assert 0 <= anchor <= len(audio) and 0.9 < np.abs(audio).max() < 1.5


def test_sections_snap_and_report_the_error():
    grid = BeatGrid(120, 20)
    out = resolve_sections([{"name": "a", "seconds": 4.2}, {"name": "b", "seconds": 6}, {"name": "c"}], grid)
    assert [s["start"] for s in out] == [0, 4.0, 10.0]
    assert out[1]["snap_error_ms"] == -200
    assert out[-1]["end"] == 20


def test_unsnapped_short_and_odd_lengths():
    for duration in (3, 7.3, 13.37):
        track = make_soundtrack("corporate", bpm=97, duration=duration)
        assert len(track.audio) == round(duration * SR)
        assert track.grid.info["final_hit"] < duration


def test_errors_are_explicit():
    with pytest.raises(ValueError, match="unknown mood"):
        make_soundtrack("polka")
    with pytest.raises(ValueError, match="unknown effect"):
        make_soundtrack("ambient", duration=5, events=[{"type": "boom", "t": 1}])


def test_grid_round_trip(tmp_path, tracks):
    path = tmp_path / "beats.json"
    tracks["upbeat"].grid.save(path)
    assert json.loads(path.read_text())["bpm"] == 122
    assert BeatGrid.load(path) == tracks["upbeat"].grid


def test_suggest_bpm_prefers_tempos_on_the_cuts():
    best = suggest_bpm([2.0, 4.0, 7.0, 9.5], 100, 130, fps=30)[0]
    assert best["bpm"] == 120 and best["max_error_ms"] == 0


def test_fit_keeps_length_and_beats(tracks):
    source = make_soundtrack("upbeat", bpm=120, duration=40, seed=5).audio
    for duration in (25.0, 38.5, 61.0):
        out, grid = fit_to_duration(source, duration)
        assert len(out) == duration * SR
        assert abs(detect_beats(out).bpm - 120) < 0.1
        assert grid.info["joins"] or duration == 38.5


def test_loudness_reference():
    """BS.1770: a 997 Hz sine at -20 dBFS in both channels reads -20 LUFS."""
    tone = 0.1 * sine(997, 5 * SR)
    stereo = np.stack([tone, tone], axis=1)
    assert abs(loudness(stereo) + 20.0) < 0.1
    assert abs(true_peak_db(stereo) + 20.0) < 0.1


def test_mix_ducks_under_the_voice(tracks):
    music = tracks["ambient"].music
    voice = np.repeat((saw(180, 3 * SR) * 0.3)[:, None], 2, axis=1)
    out = mix(music, voice, voice_at=8)
    assert len(out) == len(music) and abs(loudness(out) + 14) < 0.5 and true_peak_db(out) < -1


def test_captions():
    words = [
        {"text": t, "start": i * 0.3, "end": i * 0.3 + 0.28, "line": 0}
        for i, t in enumerate("one two three four five. six".split())
    ]
    groups = group_words(words)
    assert [g["text"] for g in groups] == ["one two", "three four five.", "six"]
    assert "00:00:01,500 --> 00:00:01,780" in to_srt(groups)
    assert parse_line("4.5: Hello: you") == (4.5, "Hello: you")
    assert parse_line("Hello") == (None, "Hello")
