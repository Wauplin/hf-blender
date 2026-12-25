"""Lyrics and a style -> sung songs, with ACE-Step 1.5 XL turbo. See shared/host.py for what each function does."""

import re
from pathlib import Path

import torch
from host import Refused
from huggingface_hub import snapshot_download

MODEL = ("ACE-Music/acestep-v15-xl-turbo-diffusers", "200ba991ae448051e14b0183157e35c2d27c9fb0")

CARD = {
    "name": "ace-step-1.5-xl-turbo",
    "makes": "lyrics and a style -> sung songs, 48 kHz stereo",
    "models": [{"id": MODEL[0], "revision": MODEL[1]}],
    # name: (default, allowed values) or (default, lowest, highest)
    "settings": {
        "duration": (60.0, 10, 240),  # seconds of one song
        "takes": (2, 1, 4),  # each with its own seed: seed, seed + 1...
        "seed": (0, 0, 2**31 - 8),
        "bpm": (0, 0, 300),  # 0: the model chooses
        "key": ("",),  # "C major". Empty: the model chooses
        "language": ("en",),  # of the lyrics
        "steps": (8, 4, 20),
    },
}
STYLE_LETTERS, LYRICS_LETTERS = 1000, 6000
pipe = None


def load() -> None:
    global pipe
    from diffusers import AceStepPipeline

    pipe = AceStepPipeline.from_pretrained(snapshot_download(MODEL[0], revision=MODEL[1]), dtype=torch.bfloat16)
    pipe.vae.enable_tiling()
    pipe.set_progress_bar_config(disable=True)
    pipe.to("cuda")


def prepare(inputs: dict, settings: dict) -> dict:
    style, lyrics = ((inputs.get(name) or "").strip() for name in ("style", "lyrics"))
    if not style:
        raise Refused("Describe the style: genre, mood, instruments, voice.")
    if len(style) > STYLE_LETTERS or len(lyrics) > LYRICS_LETTERS:
        raise Refused(f"Too long: at most {STYLE_LETTERS} letters of style and {LYRICS_LETTERS} of lyrics.")
    if settings["bpm"] and settings["bpm"] < 30:
        raise Refused("bpm: 30 to 300, or 0 to let the model choose.")
    if settings["key"] and not re.fullmatch(r"[A-G][#b♯♭]? (major|minor)", settings["key"]):
        raise Refused("key: such as 'C major' or 'F# minor'.")
    return {"style": style, "lyrics": lyrics or "[Instrumental]"}


def gpu_seconds(work, settings: dict) -> int:
    # twice what was measured on ZeroGPU (25 Dec 2026): 2.8 s for a minute, 7.7 s for four minutes, 5.7 s for 4 takes of a minute
    return round(8 + settings["takes"] * (1 + settings["duration"] * settings["steps"] / 8 * 0.06))


def generate(work: dict, settings: dict):
    songs, takes = [], settings["takes"]
    for take in range(takes):
        yield 0.05 + 0.85 * take / takes, f"singing take {take + 1} of {takes}"
        with torch.no_grad():
            audio = pipe(
                prompt=work["style"],
                lyrics=work["lyrics"],
                audio_duration=settings["duration"],
                vocal_language=settings["language"],
                num_inference_steps=settings["steps"],
                bpm=settings["bpm"] or None,
                keyscale=settings["key"] or None,
                generator=torch.Generator("cuda").manual_seed(settings["seed"] + take),
            ).audios[0]
        songs.append(audio.float().cpu().numpy())
    return songs


def finish(result, settings: dict, folder: Path):
    import numpy as np
    import soundfile

    files, takes = {}, []
    for number, audio in enumerate(result, 1):
        name, loudest = f"take-{number}.flac", float(np.abs(audio).max())
        files[name] = folder / name
        # 24 bits, as the model made it, but never above full scale: mastering comes later
        soundfile.write(files[name], (audio / max(1.0, loudest)).T, pipe.sample_rate, subtype="PCM_24")
        length = round(audio.shape[1] / pipe.sample_rate, 2)
        takes.append({"file": name, "seed": settings["seed"] + number - 1, "length": length, "peak": round(loudest, 3)})
    return files, {"takes": takes}
