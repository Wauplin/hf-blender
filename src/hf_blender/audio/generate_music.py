# /// script
# requires-python = ">=3.11"
# dependencies = ["torch>=2.6", "diffusers>=0.38", "transformers", "accelerate", "soundfile", "numpy", "scipy"]
# ///
"""Generated music at a given tempo and exact length (ACE-Step 1.5 XL Turbo, MIT licence). Runs on a GPU job:

hf jobs uv run --flavor a10g-small --timeout 15m -l hf-blender=1 \
  -v hf://buckets/<user>/blender-projects/<project>/audio:/out \
  generate_music.py --out /out --mood upbeat --bpm 120 --duration 30 --takes 6

Loading takes over a minute and a take about 3 seconds, so ask for several takes and choose. For each one, writes
take-N.wav (mastered to -14 LUFS, first downbeat at 0, ending kept) and take-N.beats.json, and ranks them in takes.json.
"""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MODEL = "ACE-Step/acestep-v15-xl-turbo-diffusers"
REPO = "https://github.com/Wauplin/hf-blender"

PROMPTS = {
    "ambient": (
        "slow evolving warm synth pads, soft felt piano, distant glassy bells, deep calm sub bass, spacious, contemplative, no drums",
        72,
    ),
    "upbeat": (
        "upbeat electronic, driving four on the floor kick, bright plucked synth arpeggio, side-chained chords, punchy bass, energetic",
        122,
    ),
    "cinematic": (
        "cinematic orchestral trailer, staccato string ostinato, low brass, big taiko drums, piano motif, rising to an epic climax",
        90,
    ),
    "lofi": (
        "lo-fi hip hop, dusty swung drums, warm electric piano jazz chords, mellow upright bass, vinyl crackle, relaxed",
        80,
    ),
    "playful": (
        "playful quirky, pizzicato strings, marimba melody, finger snaps, light percussion, cheerful cartoon mood",
        112,
    ),
    "corporate": (
        "clean corporate, palm-muted electric guitar, bright piano chords, soft claps, warm pads, optimistic, polished",
        110,
    ),
}


def load_package():
    """hf_blender.audio, from the environment or a fresh clone of the public repository."""
    try:
        import hf_blender.audio  # noqa: F401
    except ImportError:
        folder = tempfile.mkdtemp()
        subprocess.run(["git", "clone", "-q", "--depth", "1", REPO, folder], check=True)
        sys.path.insert(0, f"{folder}/src")
    from hf_blender.audio import check, detect_beats, master
    from hf_blender.audio.fit import fit_to_duration

    return check, detect_beats, master, fit_to_duration


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mood", choices=PROMPTS, default="corporate", help="ready-made prompt and tempo")
    parser.add_argument("--prompt", help="your own description, instead of the mood's")
    parser.add_argument("--bpm", type=int, help="tempo, 50 to 200")
    parser.add_argument("--key", help='such as "A minor"')
    parser.add_argument("--duration", type=float, default=30.0, help="exact length in seconds")
    parser.add_argument("--takes", type=int, default=4)
    parser.add_argument("--seed", type=int, default=0, help="seed of the first take")
    parser.add_argument("--lyrics", default="[Instrumental]")
    parser.add_argument("--out", default=".")
    args = parser.parse_args()
    if not 5 <= args.duration <= 590:
        parser.error("--duration must be between 5 and 590 seconds")
    check, detect_beats, master, fit_to_duration = load_package()

    began = time.time()
    import soundfile as sf
    import torch
    from diffusers import AceStepPipeline

    pipe = AceStepPipeline.from_pretrained(MODEL, torch_dtype=torch.bfloat16).to("cuda")
    pipe.vae.enable_tiling()
    loaded = time.time()
    description, bpm = PROMPTS[args.mood]
    bpm = args.bpm or bpm
    prompt = args.prompt or f"Instrumental, {description}"
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    takes, music_seconds = [], 0.0
    for index in range(args.takes):
        started = time.time()
        # the model ends its pieces a few seconds early, then leaves near silence: ask for more and cut whole bars
        audio = (
            pipe(
                prompt=prompt,
                lyrics=args.lyrics,
                audio_duration=args.duration + 8,
                bpm=bpm,
                keyscale=args.key,
                timesignature="4",
                generator=torch.Generator("cuda").manual_seed(args.seed + index),
            )
            .audios[0]
            .float()
            .cpu()
            .numpy()
            .T
        )
        music_seconds += time.time() - started
        grid = detect_beats(audio, low=max(40, bpm * 0.75), high=bpm * 1.4)
        fitted, fitted_grid = fit_to_duration(audio.astype("float64"), args.duration, grid)
        fitted = master(fitted)
        name = f"take-{index + 1}"
        sf.write(out / f"{name}.wav", fitted, pipe.sample_rate, subtype="PCM_24")
        fitted_grid.info.update(source="ACE-Step 1.5 XL Turbo", seed=args.seed + index, asked_bpm=bpm)
        fitted_grid.save(out / f"{name}.beats.json")
        takes.append(
            {
                "name": name,
                "seed": args.seed + index,
                "bpm": grid.bpm,
                "bpm_error": round(abs(grid.bpm - bpm), 2),
                "beat_confidence": grid.info["confidence"],
                "joins": fitted_grid.info["joins"],
                **check(fitted),
            }
        )
        print(json.dumps(takes[-1]), flush=True)
    takes.sort(key=lambda t: (t["bpm_error"] > 0.3, t["longest_silence_s"] > 1.0, -t["beat_confidence"]))
    report = {
        "model": MODEL,
        "license": "MIT",
        "prompt": prompt,
        "bpm": bpm,
        "key": args.key,
        "gpu": torch.cuda.get_device_name(),
        "load_s": round(loaded - began, 1),
        "generation_s": round(music_seconds, 1),
        "takes_best_first": takes,
    }
    (out / "takes.json").write_text(json.dumps(report, indent=1) + "\n")
    print(f"best on tempo and steadiness: {takes[0]['name']} (nobody listened: do)")


if __name__ == "__main__":
    main()
