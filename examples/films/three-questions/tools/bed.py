"""The sound: one quiet chord per question, and one soft piano note when an answer appears. It follows film.toml, so run it after tools/write.py.

    python tools/bed.py        (writes audio/bed.ogg)
"""

import json
import sys
from pathlib import Path

import numpy as np
import soundfile
import tomllib

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT.parents[2] / "src"), str(ROOT / "shots")]
import layout  # noqa: E402

from hf_scene.audio import check, dsp, instruments  # noqa: E402
from hf_scene.audio.master import master  # noqa: E402

film = tomllib.loads((ROOT / "film.toml").read_text())
street = json.loads((ROOT / "assets/data/street.json").read_text())
masks = json.loads((ROOT / "assets/data/masks.out.json").read_text())
begin, now = {}, 0.0
for shot in film["shot"]:
    begin[shot["id"]] = now
    now += shot["duration"]
begin["end"], total = now, now
rng = np.random.default_rng(4)
size = dsp.n_samples(total)
bed, notes = np.zeros((size + 10 * dsp.SR, 2)), np.zeros((size + 10 * dsp.SR, 2))

# from which shot, the chord (midi), how loud
CHORDS = [("room", (38, 50, 57, 64, 66), 0.8), ("plan-open", (43, 50, 59, 62, 66), 0.8), ("home", (45, 52, 57, 62, 64), 0.8), ("street", (35, 50, 54, 62, 64), 0.8), ("five", (43, 50, 54, 59, 66), 0.7),
          ("street-new", (45, 52, 57, 61, 64), 0.8), ("sun", (38, 50, 57, 64, 66), 0.85), ("shade-planted", (43, 50, 59, 62, 66), 0.85), ("shade-old", (45, 52, 57, 62, 64), 0.9), ("check", (35, 50, 54, 61, 66), 0.75), ("name", (38, 50, 57, 62, 66), 0.9), ("end", (), 0)]  # fmt: skip
for (start, chord, loud), (end, _, _) in zip(CHORDS, CHORDS[1:]):
    seconds = begin[end] - begin[start] + 0.6
    for k, note in enumerate(chord):
        dsp.add_at(bed, dsp.lowpass(instruments.warm(note, seconds, loud * (0.5 if k else 0.7), rng), 1500), dsp.n_samples(max(0, begin[start] - 0.3)))


def play(shot, after, pitches, loud=0.5):
    for k, pitch in enumerate(pitches):
        dsp.add_at(notes, instruments.piano(pitch, 3.0, loud, rng), dsp.n_samples(begin[shot] + after + 0.09 * k))


stop = layout.moment(layout.brake_here(street))
play("plan-today", 0.4, (57,))
play("plan-swap", 0.4, (59,))
play("plan-open", 0.4, (62, 69))
play("mirror-today", 0.4, (57,))
play("mirror-open", 0.0, (62, 69))
for version, pitch in (("both", 66), ("built", 69), ("ten", 71)):
    play("five", layout.moment(layout.first_seen(masks, version)), (pitch,), 0.42)
play("five", stop + 0.4, (50, 57), 0.5)
for name, pitch in (("shade-today", 57), ("shade-planted", 59), ("shade-grown", 64), ("shade-old", 69)):
    play(name, 0.0, (pitch,), 0.48)
play("check", 3.9, (62, 69), 0.5)
play("name", 0.3, (62, 66, 74), 0.45)

mixed = 0.5 * bed + 0.8 * notes
mixed = mixed + 0.45 * dsp.reverb(mixed, 3.2, damping=3200)[: len(mixed)]
mixed = dsp.highpass(mixed, 45)[:size]
t = np.arange(size) / dsp.SR
mixed *= (np.clip(t / 1.5, 0, 1) * np.clip((total - t) / 2.0, 0, 1))[:, None]
mixed = master(mixed, target_lufs=-23.0, ceiling_db=-3.0)
with soundfile.SoundFile(ROOT / "audio/bed.ogg", "w", dsp.SR, 2, format="OGG", subtype="VORBIS", compression_level=0.6) as file:
    for start in range(0, len(mixed), dsp.SR):  # in one piece, libsndfile fails on long sounds
        file.write(mixed[start : start + dsp.SR])
print(f"{len(mixed) / dsp.SR:.3f} s of {total:.3f}", {k: v if not isinstance(v, float) else round(v, 1) for k, v in check(mixed).items()})
