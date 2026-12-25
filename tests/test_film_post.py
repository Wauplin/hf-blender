"""Compositing on small synthetic pictures. Skipped where numpy, OpenCV or Pillow are missing (they live in the job)."""

import dataclasses
import shutil
import struct
import subprocess
import zlib

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
pytest.importorskip("PIL")

from hf_blender.film import catalog, soundtrack, spec, timeline  # noqa: E402
from hf_blender.film.post import anchors, encode  # noqa: E402
from hf_blender.film.post.compose import Compositor, Folder  # noqa: E402
from hf_blender.film.post.finisher import Finisher  # noqa: E402
from hf_blender.film.post.grade import Grade  # noqa: E402
from hf_blender.film.post.text import STYLES  # noqa: E402
from hf_blender.film.post.transitions import TRANSITIONS, Context  # noqa: E402
from hf_blender.film.post.typeset import Face, wrap  # noqa: E402

A, B = np.full((90, 160, 3), 40, np.uint8), np.full((90, 160, 3), 200, np.uint8)


def test_moods_are_the_ones_of_the_audio_layer():
    pytest.importorskip("scipy")
    pytest.importorskip("soundfile")
    from hf_blender.audio import MOODS, SFX

    assert catalog.MOODS == {name: mood.bpm for name, mood in MOODS.items()}
    assert set(catalog.TRANSITION_SOUNDS.values()) <= set(catalog.SOUNDS) == set(SFX)
    assert set(catalog.TRANSITION_SOUNDS) <= set(catalog.TRANSITIONS)


def test_catalog_and_code_name_the_same_things():
    assert set(TRANSITIONS) == set(catalog.TRANSITIONS)
    assert set(STYLES) == set(catalog.TEXT_STYLES)


@pytest.mark.parametrize("name", TRANSITIONS)
def test_transitions_start_on_a_and_end_on_b(name):
    known = catalog.TRANSITIONS[name]
    context = Context(dict(known.options), {"color": (255, 255, 255)}, anchors=((0.5, 0.5, 0.2), (0.5, 0.5, 0.3)))
    before = TRANSITIONS[name](A.copy(), B.copy() if known.overlap else None, 0.0, context)
    after = TRANSITIONS[name](A.copy() if known.overlap or known.holds else None, B.copy(), 1.0, context)
    assert before.shape == after.shape == A.shape and before.dtype == np.uint8
    assert abs(before.astype(int) - A).max() <= 2 and abs(after.astype(int) - B).max() <= 2


@pytest.mark.parametrize("sizes", [(0.1, 0.3), (0.3, 0.1), (0.2, 0.2)])
def test_a_match_cut_never_shows_the_border_of_a_picture(sizes):
    ramp = np.repeat(np.linspace(0, 250, 160, dtype=np.uint8)[None, :, None], 90, 0).repeat(3, 2)
    points = ((0.4, 0.5, sizes[0]), (0.65, 0.45, sizes[1]))
    for p in np.linspace(0, 1, 21):
        row = TRANSITIONS["match"](ramp, ramp, float(p), Context({}, {}, anchors=points))[45, :, 0].astype(int)
        assert (np.diff(row) >= -1).all(), p  # a mirrored border would make the ramp go back down


def test_a_zoom_never_shows_a_mirrored_picture():
    """Pictures with a bright line along their left border. Its mirror image would make it twice as wide."""
    line = np.full((90, 160, 3), 40, np.uint8)
    line[:, :12] = 250
    for p in np.linspace(0.02, 0.6, 25):
        out = TRANSITIONS["zoom"](line, line if p >= 0.5 else None, float(p), Context({"strength": 1.0}, {}))
        assert (out[45, :, 0] > 100).sum() <= 13, p


@pytest.mark.parametrize("p", [0.03, 0.2, 0.5, 0.8, 0.97])
def test_a_clock_wipe_has_soft_edges_on_both_sides(p):
    options = {**catalog.TRANSITIONS["wipe"].options, "shape": "clock", "softness": 0.05}
    out = TRANSITIONS["wipe"](A, B, p, Context(options, {}))[:, :, 0].astype(int)
    top = out[10]  # crosses twelve o'clock, eight pixels of softness wide
    assert abs(np.diff(top)).max() < 45


def test_neutral_grade_changes_nothing_and_exposure_keeps_black():
    picture = np.random.default_rng(0).integers(0, 255, (90, 160, 3), np.uint8)
    assert (Grade(dict(catalog.GRADE), 160, 90).apply(picture, 0) == picture).all()
    ramp = np.repeat(np.arange(0, 256, 2, np.uint8), 3).reshape(1, -1, 3)
    out = Grade({"exposure": 1.0}, ramp.shape[1], 1).apply(ramp, 0)[0, :, 1].astype(int)
    assert out[0] == 0 and (np.diff(out) >= 0).all() and out[64] > ramp[0, 64, 1]


def test_captions_break_at_phrases_and_leave_no_word_alone():
    from hf_blender.film.post.text import _group

    line = "Each frame lands in a bucket, and the bucket becomes a film. On Hugging Face Jobs."
    groups = _group([(word, i) for i, word in enumerate(line.split())], 5)
    assert [" ".join(w for w, _ in g) for g in groups] == [
        "Each frame lands", "in a bucket,", "and the bucket", "becomes a film.", "On Hugging Face Jobs.",
    ]  # fmt: skip


def test_a_sung_line_stays_whole():
    from hf_blender.film.post.text import _group

    assert _group([("I", 0), ("mend,", 1), ("wait", 2)], 0) == [[("I", 0.0), ("mend,", 1.0), ("wait", 2.0)]]


def test_the_plate_of_a_caption_fits_the_words_on_screen(small_film):
    from hf_blender.film.post.text import Caption

    words = [["Seven", 0.1], ["landed", 0.3], ["within", 0.5], ["eight", 0.7], ["percent.", 0.9], ["Yes.", 1.5]]
    film = spec.load(small_film[0])
    text = next(t for t in film.texts if t.style == "caption")
    text = dataclasses.replace(text, color="bg", plate=1.0, shade=0.0, options={**text.options, "words": words})
    fmt = film.formats[0]
    caption, widths = Caption(film, text, fmt, 3.0), []
    for t in (1.2, 2.0):
        picture = np.full((fmt.height, fmt.width, 3), 200, np.uint8)
        caption.draw(picture, t)
        widths.append(int((picture != 200).any(axis=(0, 2)).sum()))
    assert 0 < widths[1] < widths[0] * 0.6


def test_an_entry_of_a_caption_may_hold_several_words(small_film):
    from hf_blender.film.post.text import Caption

    film = spec.load(small_film[0])
    text = next(t for t in film.texts if t.style == "caption")
    text = dataclasses.replace(text, color="bg", options={**text.options, "words": [["def build(ctx):", 0.0], ["agent\u00a0—", 0.5]]})
    caption = Caption(film, text, film.formats[0], 2.0)
    for _, times, sprites in caption.groups:
        assert len(times) == len(sprites)
    for t in (0.2, 0.6, 1.5):
        caption.draw(np.full((film.formats[0].height, film.formats[0].width, 3), 200, np.uint8), t)


def test_wrapping_is_balanced():
    face = Face.named("Inter", 40)
    lines = wrap("Everything in this film finds its balance", face, face.width("Everything in this film finds"))
    widths = [face.width(" ".join(line)) for line in lines]
    assert len(lines) == 2 and min(widths) > 0.6 * max(widths)


def test_anchors_travel_in_the_png(tmp_path):
    points = {"ring": (0.25, 0.5, 0.1, True), "tip": (1.2, 0.1, 0.0, False)}
    cv2.imwrite(str(tmp_path / "a.png"), A)
    data = (tmp_path / "a.png").read_bytes()
    text = b"tEXt" + b"Note\0" + anchors.dumps(points).encode()
    chunk = struct.pack(">I", len(text) - 4) + text + struct.pack(">I", zlib.crc32(text))
    (tmp_path / "b.png").write_bytes(data[:33] + chunk + data[33:])  # after the header
    assert anchors.read(tmp_path / "b.png") == points
    assert anchors.read(tmp_path / "a.png") == {}


@pytest.fixture
def small_film(tmp_path):
    root = tmp_path / "film"
    (root / "shots").mkdir(parents=True)
    texts = "".join(
        f'[[text]]\nstyle = "{style}"\ntext = "Some words"\n' + ("point = [0.4, 0.5]\n" if style == "callout" else "")
        for style in STYLES
    )
    (root / "film.toml").write_text(
        '[film]\ntitle = "T"\nfps = 10\nresolution = "360p"\nformats = ["16:9", "1:1"]\n'
        '[[shot]]\nid = "a"\nduration = 1.5\ntransition = "crossfade"\n[[shot]]\nid = "b"\nduration = 1.5\n' + texts
    )
    for name in "ab":
        (root / "shots" / f"{name}.py").write_text("def build(ctx): pass\n")
    film = spec.load(root)
    for i, clip in enumerate(timeline.build(film).clips):
        folder = tmp_path / "frames" / clip.shot.id / "16x9"
        folder.mkdir(parents=True)
        for frame in clip.scene_frames:
            cv2.imwrite(str(folder / f"{frame:04d}.png"), np.full((360, 640, 3), 60 + 90 * i, np.uint8))
    return root, tmp_path / "frames"


def test_a_frame_does_not_depend_on_the_order_of_work(small_film):
    root, frames = small_film
    film = spec.load(root)
    one, two = (Compositor(film, film.formats[0], Folder(frames)) for _ in range(2))
    forward = [one.picture(n) for n in range(10, 16)]
    backward = [two.picture(n) for n in reversed(range(10, 16))][::-1]
    assert all((x == y).all() for x, y in zip(forward, backward))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_finisher_streams_and_delivers_every_format(small_film, tmp_path):
    root, frames = small_film
    late = frames / "b" / "16x9" / "0115.png"
    kept = late.read_bytes()
    late.unlink()
    finisher = Finisher(root, Folder(frames), tmp_path / "out", workers=2)
    assert finisher.poll() == 2 and finisher.missing() == [str(late)]  # the last chunk of both formats
    late.write_bytes(kept)
    assert finisher.poll() == 0
    report = finisher.close()
    assert report["frames"] == 30 and "film-1x1.mp4" in report["files"]
    assert all((tmp_path / "out" / name).stat().st_size for name in report["files"])
    video = cv2.VideoCapture(str(tmp_path / "out" / "film-1x1.mp4"))
    count = 0
    while video.read()[0]:
        count += 1
    assert count == 30 and int(video.get(cv2.CAP_PROP_FRAME_WIDTH)) == 360


def test_a_callout_keeps_its_side_when_its_point_crosses_the_middle(small_film):
    from hf_blender.film.post.text import Callout

    film = spec.load(small_film[0])
    text = next(t for t in film.texts if t.style == "callout")
    text = dataclasses.replace(text, color="ink", options={**text.options, "anchor": "p", "point": []})
    sides = set()
    for x in (0.4, 0.6):  # two processes which first see the point at different places
        overlay = Callout(film, text, film.formats[0], 3.0)
        overlay.draw(
            np.zeros((360, 640, 3), np.uint8), 1.0, lambda name, first=False, x=x: (0.4 if first else x, 0.5, 0, True)
        )
        sides.add(overlay.side)
    assert len(sides) == 1


def test_text_adapts_to_what_is_behind_it(small_film):
    from hf_blender.film.post import legibility
    from hf_blender.film.post.legibility import Background

    film = spec.load(small_film[0])
    text = {t.style: t for t in film.texts}

    def chosen(style, *backgrounds):
        return legibility.choose(film, text[style], lambda version: list(backgrounds))

    dark, light, mixed = Background(0, 0.02, 3), Background(0.8, 0.95, 3), Background(0.01, 0.9, 70)
    assert (chosen("title", dark).color, chosen("title", light).color) == ("ink", "bg")  # midnight: ink is light
    assert chosen("subtitle", dark).plate == 0 and chosen("subtitle", mixed).plate == legibility.PLATE
    assert chosen("title", mixed).plate == 0  # large words keep the halo alone


def test_highlights_fit_the_limit():
    assert encode.highlights([], 4.0) == [(0.0, 4.0)]
    ranges = encode.highlights([5, 10, 15], 20.0)
    assert len(ranges) == 4 and sum(b - a for a, b in ranges) == pytest.approx(6.0)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
@pytest.mark.parametrize("fit", ["bars", "cut"])
@pytest.mark.parametrize("length", [3, 20])
def test_sounds_are_mixed_over_a_music_fitted_to_the_film(small_film, tmp_path, fit, length):
    pytest.importorskip("scipy")
    sf = pytest.importorskip("soundfile")
    root, _ = small_film
    (root / "audio").mkdir()
    t = np.arange(int(length * 48000)) / 48000
    beats = np.sin(2 * np.pi * 220 * t) * np.exp(-(t % 0.5) * 12) * 0.2
    sf.write(root / "audio" / "m.wav", beats, 48000)
    sf.write(root / "audio" / "tick.wav", np.full(480, 0.5), 48000)
    text = (root / "film.toml").read_text().replace("duration = 1.5", "duration = 6")
    text += f'[audio]\nfile = "audio/m.wav"\nbpm = 120\nfit = "{fit}"\n'
    (root / "film.toml").write_text(text)
    film = spec.load(root)
    plain, _ = sf.read(soundtrack.mix(film, timeline.build(film), tmp_path / "plain.wav"))
    (root / "film.toml").write_text(
        text + '[[sound]]\ntype = "impact"\nat = 5\n[[sound]]\nfile = "audio/tick.wav"\nshot = "b"\nat = 1\n'
    )
    film = spec.load(root)
    mixed, _ = sf.read(soundtrack.mix(film, timeline.build(film), tmp_path / "mixed.wav"))
    assert plain.shape == mixed.shape == (12 * 48000, 2)
    change = np.abs(mixed - plain).max(axis=1)
    assert change[: int(4.98 * 48000)].max() < 0.01 < 0.1 < change[int(5 * 48000) : int(5.1 * 48000)].max()
    assert change[int(7 * 48000) + 100] == pytest.approx(0.5, abs=0.02)
    loud = np.abs(plain[int(8 * 48000) : int(8.4 * 48000)]).max()
    assert loud < 0.01 if (fit, length) == ("cut", 3) else loud > 0.1


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_a_part_of_the_film_is_finished_alone(small_film, tmp_path):
    pytest.importorskip("soundfile")
    root, frames = small_film
    shutil.rmtree(frames / "a" / "16x9")  # nobody needs it
    toml = root / "film.toml"
    text = toml.read_text().split("[[text]]")[0].replace('transition = "crossfade"\n', "")
    toml.write_text(text + '[[sound]]\ntype = "impact"\nat = 2.0\n')
    report = Finisher(root, Folder(frames), tmp_path / "out", workers=2, shots=["b"], formats=["1:1"]).close()
    probe = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "csv=p=0"]
    streams = subprocess.check_output([*probe, tmp_path / "out" / "film-1x1.mp4"], text=True).split()
    assert {line.split(",")[0]: round(float(line.split(",")[1]), 1) for line in streams} == {"video": 1.5, "audio": 1.5}
    assert report["frames"] == 15 and report["files"][0] == "film-1x1.mp4" and "film.mp4" not in report["files"]
    assert set(report["formats"]) == {"1:1"}


def test_a_wipe_opens_from_an_anchor(small_film):
    root, frames = small_film
    toml = root / "film.toml"
    wipe = 'transition = { type = "wipe", anchor = "ring", duration = 0.6 }'
    toml.write_text(toml.read_text().split("[[text]]")[0].replace('transition = "crossfade"', wipe))
    film = spec.load(root)
    compositor = Compositor(film, film.formats[0], Folder(frames))
    compositor.anchor = lambda index, name, frame: (0.8, 0.3, 0.0, True) if (index, name) == (1, "ring") else None
    picture = compositor.picture(timeline.build(film).cuts[0].at - 2)[:, :, 0].astype(int)
    changed = np.argwhere(picture > 100)
    y, x = changed.mean(axis=0)
    assert len(changed) and abs(x / 640 - 0.8) < 0.05 and abs(y / 360 - 0.3) < 0.08
