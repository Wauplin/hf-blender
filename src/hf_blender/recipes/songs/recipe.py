"""Lyrics and a style -> songs with their beats and the times of their words. See shared/host.py for what each function does.

`fit.py` lengths, `singer.py` the model, `separate.py` the voice alone, `hear.py` and `timing.py` the words, `cut.py` the exact length,
`report.py` what was measured.
"""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cut
import fit
import hear
import report
import separate
import singer
import timing
from host import Refused

LISTENERS = [separate.MODEL, hear.LETTERS, hear.BOUNDS]
CARD = {
    "name": singer.NAME,
    "makes": "lyrics and a style -> sung songs, 48 kHz stereo, with beats and word times",
    "models": [singer.MODEL, *LISTENERS],
    # name: (default, allowed values) or (default, lowest, highest)
    "settings": {
        # seconds of one song. 0: from the lyrics; the whole song when `audio` is given
        "duration": (0.0, 0, fit.LONGEST),
        "takes": (2, 1, 4),  # each with its own seed: seed, seed + 1...
        "seed": (0, 0, 2**31 - 8),
        "bpm": (0, 0, 300),  # 0: the model chooses
        "key": ("",),  # "C major". Empty: the model chooses
        "language": ("en",),  # of the lyrics
        "steps": (8, 4, 20),
    },
}
STYLE_LETTERS, LYRICS_LETTERS = 1000, 6000


def load() -> None:
    from huggingface_hub import snapshot_download

    def fetch(model):
        kept = ["*.json", "*.safetensors", "*.txt", "*.model", "*.py", "*.jinja", separate.FILE]
        return snapshot_download(model["id"], revision=model["revision"], allow_patterns=kept)

    with ThreadPoolExecutor(5) as pool:
        if not os.environ.get("SPACES_ZERO_GPU"):  # there, no GPU is present yet
            pool.submit(wake)
        folders = list(pool.map(fetch, CARD["models"]))
    singer.load(folders[0])
    separate.load(folders[1])
    hear.load(*folders[2:])


def wake() -> None:
    """The first matrix product, spectrum and convolution read gigabytes of CUDA libraries from the disk, 12 to 17 s: do it while the
    models are downloaded."""
    import torch

    x = torch.randn(1, 8, 8000, device="cuda")
    x @ x.transpose(1, 2)
    torch.fft.rfft(x)
    torch.nn.functional.conv1d(x, x[:, :, :7])


def prepare(inputs: dict, settings: dict) -> dict:
    style, lyrics = ((inputs.get(name) or "").strip() for name in ("style", "lyrics"))
    if len(style) > STYLE_LETTERS or len(lyrics) > LYRICS_LETTERS:
        raise Refused(f"Too long: at most {STYLE_LETTERS} letters of style and {LYRICS_LETTERS} of lyrics.")
    if settings["bpm"] and settings["bpm"] < 30:
        raise Refused("bpm: 30 to 300, or 0 to let the model choose.")
    if settings["key"] and not re.fullmatch(r"[A-G][#b♯♭]? (major|minor)", settings["key"]):
        raise Refused("key: such as 'C major' or 'F# minor'.")
    words = [word["text"] for word in fit.parse(lyrics)[0]]
    work = {"style": style, "lyrics": lyrics if words else "", "words": words, "song": None}
    if inputs.get("audio"):
        return {**work, "song": read(inputs["audio"]), "length": settings["duration"] or None, "ask": 0.0}
    if not style:
        raise Refused("Describe the style: genre, mood, instruments, voice.")
    length = settings["duration"] or fit.suggest(lyrics, style)
    if length < fit.SHORTEST:
        raise Refused(f"duration: {fit.SHORTEST} to {fit.LONGEST} seconds.")
    exact = settings["duration"] or not words  # else the song ends where it wants
    return {**work, "length": length if exact else None, "ask": length}


def read(path):
    """A song made elsewhere, at 48 kHz."""
    from hf_blender.audio.fit import read_audio

    try:
        song = read_audio(path).astype("float32")
    except Exception as error:
        raise Refused(f"This audio file cannot be read ({error}). Give a wav, flac, ogg or mp3.") from None
    if not 5 <= len(song) / 48000 <= 2 * fit.LONGEST:
        raise Refused(f"The song must last 5 to {2 * fit.LONGEST} seconds.")
    return song


def gpu_seconds(work, settings: dict) -> int:
    """Usual seconds on ZeroGPU, with 6 for the models to reach the GPU."""
    length = (work or {}).get("ask") or settings["duration"] or fit.LONGEST / 2
    listening = 0.04 if work is None or work["words"] else 0.0  # per second of song
    if work and work["song"] is not None:
        return round(6 + listening * len(work["song"]) / 48000)
    return round(6 + settings["takes"] * (singer.gpu_seconds(length, settings["steps"]) + listening * length))


def generate(work: dict, settings: dict):
    takes = 1 if work["song"] is not None else settings["takes"]
    songs, heard = [], []
    for take in range(takes):
        if work["song"] is not None:
            songs.append(work["song"])
            continue
        yield 0.05 + 0.5 * take / takes, f"singing take {take + 1} of {takes}"
        asked = {name: settings[name] for name in ("bpm", "key", "language", "steps")}
        songs.append(singer.sing(work["style"], work["lyrics"], work["ask"], settings["seed"] + take, **asked))
    for number, song in enumerate(songs if work["words"] else [], 1):
        yield 0.55 + 0.35 * (number - 1) / takes, f"taking the voice out of take {number}"
        voice = separate.voice(song, 48000).cpu().numpy()
        yield 0.6 + 0.35 * (number - 1) / takes, f"listening to the words of take {number}"
        heard.append(hear.hear(voice, work["words"], settings["language"]))
    return {**work, "songs": songs, "heard": heard or [None] * takes}


def finish(result: dict, settings: dict, folder: Path):
    if keep := os.environ.get("HF_BLENDER_KEEP_RAW"):  # for benchmarks: what the models gave, to work on offline
        save_raw(result, Path(keep) / folder.name)
    jobs = list(enumerate(zip(result["songs"], result["heard"]), 1))
    with ThreadPoolExecutor(4) as pool:
        done = list(pool.map(lambda job: finish_take(job[0], *job[1], result, settings, folder), jobs))
    files = {path.name: path for paths, _ in done for path in paths}
    takes = [facts for _, facts in done]
    best = max(takes, key=lambda take: take["score"])
    warning = fit.warning(result["lyrics"], result["style"], takes[0]["seconds"]) if result["song"] is None else None
    return files, {"takes": takes, "best": best["take"], "warnings": [warning] if warning else []}


def finish_take(number: int, song, heard, result: dict, settings: dict, folder: Path) -> tuple[list[Path], dict]:
    import soundfile

    from hf_blender.audio import check, master

    made, bpm, lines = result["song"] is None, settings["bpm"], [w["line"] for w in fit.parse(result["lyrics"])[0]]
    times = timing.locate(heard, lines) if heard else []
    audio, times, grid, facts = arrange(song, times, result, bpm)
    audio = master(audio) if made else audio
    timed = report.captions(result["lyrics"], times, len(audio) / 48000, singer.NAME if made else "")
    grid.sections = report.sections_on(grid, timed)
    grid.info.update(source=singer.NAME if made else "a file", asked_bpm=bpm or None)
    ends = ["song.flac", "beats.json"] + (["captions.json"] if heard else [])
    paths = [folder / f"take-{number}.{end}" for end in ends]
    soundfile.write(paths[0], audio, 48000, subtype="PCM_24")
    grid.save(paths[1])
    if heard:
        paths[2].write_text(json.dumps(timed, indent=1, ensure_ascii=False) + "\n")
    sure = [time[2] for time in times if time]
    take = {
        "take": number,
        "seed": settings["seed"] + number - 1 if made else None,
        "seconds": round(len(audio) / 48000, 4),
        "bpm": grid.bpm,
        "asked_bpm": bpm or None,
        "bpm_confidence": grid.info["confidence"],
        "words": len(times),
        "sung": round(len(sure) / len(times), 3) if times else None,
        "sure": round(sum(sure) / len(sure), 3) if sure else 0.0,
        "missing": timed["missing"],
        **facts,
        "quality": check(audio),
    }
    take["score"], take["warnings"] = report.judge(take)
    return paths, take


def arrange(song, times: list, result: dict, bpm: int):
    """The song at its length, with its words and its beats at their new places."""
    from hf_blender.audio import detect_beats
    from hf_blender.audio.fit import fit_to_duration

    # the model stays within 3 % of the tempo it is given. A wider search took 116 for 84 in a slow ballad
    grid = detect_beats(song, *((bpm * 0.94, bpm * 1.06) if bpm else (60, 180)))
    length = result["length"]
    if length is None and result["song"] is not None:
        return song, times, grid, {"joins": [], "ending": "real", "quiet_end": 0.0}
    if not any(times):  # nobody sings: bars may also be repeated
        audio, grid = fit_to_duration(song.astype("float64"), length or result["ask"], grid)
        return audio, times, grid, {"joins": grid.info["joins"], "ending": "real", "quiet_end": 0.0}
    audio, how, facts = cut.fit(song, grid, [time[:2] for time in times if time], length)
    moved = [time and (how.place(time[0]), how.place(time[1]), time[2]) for time in times]
    kept = [time if time and None not in time else None for time in moved]
    facts["words_cut"] = sum(bool(time) for time in times) - sum(bool(time) for time in kept)
    return audio, kept, cut.move(grid, how), facts


def save_raw(result: dict, folder: Path) -> None:
    import numpy as np
    import soundfile

    folder.mkdir(parents=True, exist_ok=True)
    for number, (song, heard) in enumerate(zip(result["songs"], result["heard"]), 1):
        soundfile.write(folder / f"raw-{number}.flac", np.clip(song, -1, 1), 48000, subtype="PCM_16")
        if heard:
            lists = {k: np.array(json.dumps(v)) for k, v in heard.items() if isinstance(v, list)}
            np.savez_compressed(folder / f"heard-{number}.npz", **{**heard, **lists})
