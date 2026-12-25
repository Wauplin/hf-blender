"""Lyrics and a style -> songs with their beats and the times of their words. See shared/host.py for what each function does.

`fit.py` lengths, `singer.py` the models that sing, `separate.py` the voice alone, `hear.py` and `timing.py` the words, `cut.py` the exact length,
`report.py` what was measured.
"""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

import cut
import fit
import hear
import numpy as np
import report
import separate
import singer
import timing
from host import Refused

LISTENERS = [separate.MODEL, hear.LETTERS, hear.BOUNDS]
CARD = {
    "name": "ace-step-1.5-xl",
    "makes": "lyrics and a style -> sung songs, 48 kHz stereo, with beats and word times",
    "models": [*map(singer.model, singer.SINGERS), *LISTENERS],
    # name: (default, allowed values) or (default, lowest, highest)
    "settings": {
        # seconds of one song. 0: from the lyrics; the whole song when `audio` is given
        "duration": (0.0, 0, fit.LONGEST),
        "takes": (4, 1, 4),  # of each singer, each with its own seed: seed, seed + 1...
        "seed": (0, 0, 2**31 - 8),
        "bpm": (0, 0, 300),  # 0: the model chooses
        "key": ("",),  # "C major". Empty: the model chooses
        "language": ("en",),  # of the lyrics
        "singer": (
            "auto",
            ("auto", *singer.SINGERS),
        ),  # auto: turbo; on a Job, then sft when no take of turbo is good enough
        "steps": (0, 0, 100),  # 0: 8 for turbo, 50 for sft. More does not help
    },
}
STYLE_LETTERS, LYRICS_LETTERS = 1000, 6000


def on_space() -> bool:
    return bool(os.environ.get("SPACES_ZERO_GPU"))


def load() -> None:
    with ThreadPoolExecutor(5) as pool:
        if not on_space():  # there, no GPU is present yet
            pool.submit(wake)
        second = pool.submit(fetch, singer.model("sft"), ["transformer/*"]) if on_space() else None
        folders = list(pool.map(fetch, [singer.model("turbo"), *LISTENERS]))
    singer.load("turbo", folders[0])
    separate.load(folders[1])
    hear.load(*folders[2:])
    if second:  # it waits in CPU memory: on the GPU it would slow every call down
        singer.load("sft", second.result(), "cpu")


def fetch(model: dict, only=("*.json", "*.safetensors", "*.txt", "*.model", "*.py", "*.jinja", separate.FILE)) -> str:
    from huggingface_hub import snapshot_download

    return snapshot_download(model["id"], revision=model["revision"], allow_patterns=list(only))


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


def singers(settings: dict) -> list[str]:
    """Who may sing, in order. A Space keeps to the first: the second is another call, which the caller chooses to pay."""
    if settings["singer"] != "auto":
        return [settings["singer"]]
    return ["turbo"] if on_space() else ["turbo", "sft"]


def gpu_seconds(work, settings: dict) -> int:
    """Usual seconds on ZeroGPU, with 6 for the models to reach the GPU, and 4 more for the second singer."""
    length = (work or {}).get("ask") or settings["duration"] or fit.LONGEST / 2
    listening = 0.04 if work is None or work["words"] else 0.0  # per second of song
    if work and work["song"] is not None:
        return round(6 + listening * len(work["song"]) / 48000)
    name = singers(settings)[0]
    one = singer.gpu_seconds(name, length, settings["steps"]) + listening * length
    return round(6 + 4 * (name != "turbo") + settings["takes"] * one)


def generate(work: dict, settings: dict):
    if work["song"] is not None:
        takes = [{"number": 1, "singer": None, "seed": None, "song": work["song"], "heard": None, "done": None}]
        yield from listen(takes, work, settings, 0.1, 0.9)
        return {**work, "takes": takes}
    names, takes = singers(settings), []
    for turn, name in enumerate(names):
        start, end = 0.05 + 0.85 * turn / len(names), 0.05 + 0.85 * (turn + 1) / len(names)
        if takes:
            yield start, "checking the words"
            examine(takes, work, settings)
            if any(report.enough(take["done"].facts, settings["language"]) for take in takes):
                break
        if name not in singer.pipes:
            yield start, f"no take is good enough: getting the second singer, {name}"
            singer.load(name, fetch(singer.model(name), ["transformer/*"]))
        new: list[dict] = []
        yield from sing(name, len(takes), new, work, settings, start, (start + end) / 2)
        yield from listen(new, work, settings, (start + end) / 2, end)
        takes += new
    return {**work, "takes": takes}


def sing(name: str, before: int, takes: list, work: dict, settings: dict, start: float, end: float):
    """Adds the takes of one singer to `takes`. `before`: how many there are already."""
    asked = {key: settings[key] for key in ("bpm", "key", "language", "steps")}
    lyrics, count = fit.plain_tags(work["lyrics"]), settings["takes"]
    for i in range(count):
        number, seed = before + i + 1, settings["seed"] + i
        yield start + (end - start) * i / count, f"singing take {number} of {before + count}"
        song = singer.sing(name, work["style"], lyrics, work["ask"], seed, **asked)
        takes.append({"number": number, "singer": name, "seed": seed, "song": song, "heard": None, "done": None})


def listen(takes: list, work: dict, settings: dict, start: float, end: float):
    """Adds what the listeners hear to each take."""
    for i, take in enumerate(takes if work["words"] else []):
        at, number = start + (end - start) * i / len(takes), take["number"]
        yield at, f"taking the voice out of take {number}"
        voice = separate.voice(take["song"], 48000).cpu().numpy()
        yield at + (end - start) / len(takes) / 2, f"listening to the words of take {number}"
        take["heard"] = hear.hear(voice, work["words"], settings["language"])


def examine(takes: list, work: dict, settings: dict) -> None:
    """Cuts and measures the takes that were not yet, on the CPU."""

    def one(take):
        take["done"] = take["done"] or examined(take, work, settings)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, takes))


def finish(result: dict, settings: dict, folder: Path):
    if keep := os.environ.get("HF_BLENDER_KEEP_RAW"):  # for benchmarks: what the models gave, to work on offline
        save_raw(result, Path(keep) / folder.name)
    examine(result["takes"], result, settings)
    with ThreadPoolExecutor(4) as pool:
        written = pool.map(lambda take: write(take["done"], f"take-{take['number']}", folder), result["takes"])
        files = {path.name: path for paths in written for path in paths}
    takes = [take["done"].facts for take in result["takes"]]
    good = [take for take in takes if report.enough(take, settings["language"])]
    best = max(good or takes, key=lambda take: take["score"])
    warning = fit.warning(result["lyrics"], result["style"], result["ask"]) if result["song"] is None else None
    return files, {
        "takes": takes,
        "best": best["take"],
        "enough": bool(good),
        "warnings": [warning] if warning else [],
    }


class Examined(NamedTuple):
    """One take, ready to be written."""

    audio: np.ndarray
    grid: object
    captions: dict | None
    facts: dict


def examined(sung: dict, result: dict, settings: dict) -> Examined:
    from hf_blender.audio import check, master

    song, heard, name = sung["song"], sung["heard"], sung["singer"]
    bpm, lines = settings["bpm"], [w["line"] for w in fit.parse(result["lyrics"])[0]]
    model = singer.SINGERS[name]["name"] if name else ""
    times = timing.locate(heard, lines) if heard else []
    audio, times, grid, facts = arrange(song, times, result, bpm)
    audio = master(audio) if name else audio
    timed = report.captions(result["lyrics"], times, len(audio) / 48000, model)
    grid.sections = report.sections_on(grid, timed)
    grid.info.update(source=model or "a file", asked_bpm=bpm or None)
    sure = [time[2] for time in times if time]
    take = {
        "take": sung["number"],
        "singer": name,
        "seed": sung["seed"],
        "seconds": round(len(audio) / 48000, 4),
        "bpm": grid.bpm,
        "asked_bpm": bpm or None,
        "bpm_confidence": grid.info["confidence"],
        "words": len(times),
        "sung": round(len(sure) / len(times), 3) if times else None,
        "sure": round(sum(sure) / len(sure), 3) if sure else 0.0,
        "clear": round(sum(chance >= report.SURE for chance in sure) / len(times), 3) if times else None,
        "missing": timed["missing"],
        "unsure": [word for word in timed["words"] if word["sure"] < report.SURE],
        "models": [singer.model(name)] * bool(name) + LISTENERS * bool(heard),
        **facts,
        "quality": check(audio),
    }
    take["score"], take["warnings"] = report.judge(take)
    return Examined(audio, grid, timed if heard else None, take)


def write(take: Examined, name: str, folder: Path) -> list[Path]:
    import soundfile

    song, beats, captions = (folder / f"{name}.{end}" for end in ("song.flac", "beats.json", "captions.json"))
    soundfile.write(song, take.audio, 48000, subtype="PCM_24")
    take.grid.save(beats)
    if not take.captions:
        return [song, beats]
    captions.write_text(json.dumps(take.captions, indent=1, ensure_ascii=False) + "\n")
    return [song, beats, captions]


def arrange(song, times: list, result: dict, bpm: int):
    """The song at its length, with its words and its beats at their new places."""
    from hf_blender.audio import detect_beats
    from hf_blender.audio.fit import fit_to_duration

    # wider, a slow ballad was heard at 4/3 of its tempo
    grid = detect_beats(song, *((bpm * 0.88, bpm * 1.14) if bpm else (60, 180)))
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
    import soundfile

    folder.mkdir(parents=True, exist_ok=True)
    for number, song, heard in ((take["number"], take["song"], take["heard"]) for take in result["takes"]):
        soundfile.write(folder / f"raw-{number}.flac", np.clip(song, -1, 1), 48000, subtype="PCM_16")
        if heard:
            lists = {k: np.array(json.dumps(v)) for k, v in heard.items() if isinstance(v, list)}
            np.savez_compressed(folder / f"heard-{number}.npz", **{**heard, **lists})
