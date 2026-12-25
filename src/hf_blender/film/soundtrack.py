"""The sound of a film: is the music as long as the film, and what is mixed over it.

The first half runs on the laptop, with the standard library. `mix` runs in the finish step of a render.
"""

from __future__ import annotations

import json
import struct
import subprocess
import wave
from pathlib import Path

from . import catalog
from .spec import Film, FilmError
from .timeline import Timeline

TOLERANCE = 0.25  # seconds that nobody misses: the padding of an mp3, a last note that rings
MP3_KBPS = {  # by MPEG 1 or 2, then by the index in the header of a frame
    True: (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    False: (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
FADE_SECONDS = 1.5  # at the end of a music that is cut


def seconds_of(path: Path, in_job: bool = False) -> float | None:
    """Length of an audio file. None when only ffprobe could tell, which is used in jobs alone (`in_job`)."""
    data = path.read_bytes()
    try:
        if data[:4] == b"RIFF":
            with wave.open(str(path)) as file:
                return file.getnframes() / file.getframerate()
        if data[:4] == b"fLaC":
            bits = int.from_bytes(data[18:26], "big")  # 20 bits of rate, 3 of channels, 5 of depth, 36 of length
            if samples := bits & ((1 << 36) - 1):
                return samples / (bits >> 44)
        if data[:4] == b"OggS":
            [granule] = struct.unpack_from("<q", data, data.rindex(b"OggS") + 6)
            if (head := data.find(b"\x01vorbis", 0, 200)) >= 0:
                return granule / struct.unpack_from("<I", data, head + 12)[0]
            if (head := data.find(b"OpusHead", 0, 200)) >= 0:
                return (granule - struct.unpack_from("<H", data, head + 10)[0]) / 48000
        if path.suffix.lower() == ".mp3":
            return mp3_seconds(data)
    except (wave.Error, EOFError, struct.error, ZeroDivisionError):
        pass  # an unusual file: ffprobe knows better
    if not in_job:
        return None
    command = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)]
    try:
        answer = subprocess.run(command, capture_output=True, text=True, timeout=30)
        return float(json.loads(answer.stdout)["format"]["duration"])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None


def mp3_seconds(data: bytes) -> float | None:
    """The length of its frames, one after the other."""
    at, seconds = 0, 0.0
    if data[:3] == b"ID3":
        size = data[6:10]
        at = 10 + (size[0] << 21 | size[1] << 14 | size[2] << 7 | size[3])
    while at + 4 <= len(data) and data[at] == 0xFF and data[at + 1] & 0xE6 == 0xE2:  # layer III
        version, bits, rate = data[at + 1] >> 3 & 3, data[at + 2] >> 4, data[at + 2] >> 2 & 3
        if version == 1 or bits in (0, 15) or rate == 3:
            return None
        hertz = (44100, 48000, 32000)[rate] >> {3: 0, 2: 1, 0: 2}[version]
        samples = 1152 if version == 3 else 576
        at += samples // 8 * 1000 * MP3_KBPS[version == 3][bits - 1] // hertz + (data[at + 2] >> 1 & 1)
        seconds += samples / hertz
    return seconds or None


def check(film: Film, timeline: Timeline, in_job: bool = False) -> str:
    """One sentence about the music. Raises FilmError when it is not as long as the film and nobody said what to do."""
    if film.mood:
        return f"{film.mood}, composed for the film"
    if not film.audio:
        return "none" if not film.sounds else "none, only the sounds"
    length, wanted = seconds_of(film.root / film.audio, in_job), timeline.seconds
    if length is None:
        return f"{film.audio}, length unknown here: the job checks it when it starts"
    if abs(length - wanted) <= TOLERANCE:
        return f"{film.audio}, {length:.2f} s"
    how = {"bars": "whole bars are cut or repeated", "cut": "cut with a fade" if length > wanted else "then silence"}
    if film.audio_fit:
        return f"{film.audio}, {length:.2f} s for a film of {wanted:.2f} s: {how[film.audio_fit]}"
    late = f"the last {wanted - length:.2f} s would be silent" if length < wanted else "it would stop in the middle"
    last = timeline.clips[-1]
    ends = last.length / film.fps + length - wanted
    equal = f'Make them equal, with duration = {ends:.2f} for the last shot, "{last.shot.id}"' if ends > 0 else "Make them equal"
    raise FilmError(
        film.root / "film.toml",
        [f"[audio]: {film.audio} lasts {length:.2f} s and the film {wanted:.2f} s, so {late}. {equal}, or set "
         'fit = "bars" (cuts or repeats whole bars, keeps the ending) or fit = "cut" (fades out, or leaves silence)'],
    )  # fmt: skip


def transition_events(film: Film, timeline: Timeline) -> list[dict]:
    """A composed music puts a sound on the transitions."""
    sounds = catalog.TRANSITION_SOUNDS
    return [
        {"type": sounds[cut.transition.type], "t": cut.at / film.fps, "gain_db": -4}
        for cut in timeline.cuts
        if cut.transition.type in sounds
    ]


def built_in_events(timeline: Timeline) -> list[dict]:
    """The [[sound]] entries made by hf_blender.audio, as events of make_soundtrack."""
    return [
        {"type": sound.type, "t": at, "gain_db": sound.gain} | ({"seconds": sound.seconds} if sound.seconds else {})
        for sound, at in timeline.sounds
        if sound.type
    ]


def mix(film: Film, timeline: Timeline, out: Path) -> Path | None:
    """Writes the whole sound of the film: the music, composed or fitted, with the sounds over it. None: a silent film."""
    if not (film.mood or film.audio or film.sounds):
        return None
    if film.mood:
        _compose(film, timeline, out)
    files = [(sound, at) for sound, at in timeline.sounds if sound.file]
    if film.mood and not files:
        return out

    import numpy as np
    import soundfile as sf

    from ..audio.beats import NOTES, BeatGrid, detect_key
    from ..audio.dsp import SR, add_at, db, n_samples
    from ..audio.fit import fit_to_duration
    from ..audio.master import limit
    from ..audio.sfx import render_events

    size = n_samples(timeline.seconds)
    if film.mood:
        music, over, back = _read(out, out), np.zeros((size, 2)), 1.0
    else:
        music = _read(film.root / film.audio, out) if film.audio else np.zeros((size, 2))
        if abs(len(music) - size) > TOLERANCE * SR:
            if film.audio_fit == "bars":
                first = film.beats and [film.beats.seconds(beat) for beat in (0, 1)]  # the beats of the film stay true
                grid = BeatGrid(60 / (first[1] - first[0]), len(music) / SR, first[0]) if first else None
                bar = n_samples(4 * grid.beat_s) if grid else 0
                if grid and bar <= len(music) < min(4 * bar, size):  # too short for the search of a good place to join
                    music = np.tile(music[: len(music) // bar * bar], (-(-size // bar), 1))[:size]
                music, _ = fit_to_duration(music, timeline.seconds, grid, start_on_downbeat=grid is None)
            elif len(music) > size:
                fade = min(n_samples(FADE_SECONDS), size)
                music = music[:size].copy()
                music[-fade:] *= np.cos(np.linspace(0, np.pi / 2, fade))[:, None]
        events = built_in_events(timeline)
        tonic = NOTES.index(detect_key(music)["key"].split()[0]) if events and film.audio else 0
        over, back = render_events(events, size, tonic, film.seed)
    music = np.vstack([music[:size], np.zeros((max(size - len(music), 0), 2))])
    for sound, at in files:
        add_at(over, _read(film.root / sound.file, out)[: max(size - n_samples(at), 0)], n_samples(at), db(sound.gain))
    total = music * (back[:, None] if len(timeline.sounds) > len(files) else 1.0) + over
    if np.abs(total).max() > db(-1.3):
        total = limit(total)
    sf.write(out, total, SR, subtype="PCM_24")
    return out


def _read(path: Path, out: Path):
    """Stereo at 48 kHz, whatever ffmpeg can read."""
    import soundfile as sf

    converted = out.with_name(f"{out.stem}-input.wav")
    # `aformat` mixes 5.1 down, but leaves mono alone: ffmpeg would make it 3 dB quieter
    channels = ["-af", "aformat=channel_layouts=mono|stereo"]
    command = ["ffmpeg", "-y", "-v", "error", "-i", path, "-vn", *channels, "-ar", "48000", "-c:a", "pcm_f32le"]
    subprocess.run([*command, converted], check=True)
    samples, _ = sf.read(converted, always_2d=True)
    converted.unlink()
    return samples if samples.shape[1] == 2 else samples.repeat(2, axis=1)


def _compose(film: Film, timeline: Timeline, out: Path) -> None:
    """An original soundtrack of the length of the film: sections follow the shots, sounds land on the transitions."""
    from ..audio import make_soundtrack

    sections = None
    if any(shot.energy is not None for shot in film.shots):
        sections = [
            {"name": clip.shot.id, "start": clip.start / film.fps}
            | ({} if clip.shot.energy is None else {"energy": clip.shot.energy})
            for clip in timeline.clips
        ]
    events = transition_events(film, timeline) + built_in_events(timeline)
    make_soundtrack(film.mood, film.bpm, timeline.seconds, sections, events, film.seed, out=out)
