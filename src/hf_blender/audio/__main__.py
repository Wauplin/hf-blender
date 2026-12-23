"""Command line: python -m hf_blender.audio make|fit|beats|mix|check|tempo (see docs/audio.md)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _section(raw: str) -> dict:
    """ "intro=16" is 16 beats, "intro=8s" 8 seconds; "drop=16@0.9" also sets the energy."""
    name, _, rest = raw.partition("=")
    length, _, energy = rest.partition("@")
    section: dict = {"name": name}
    if length.endswith("s"):
        section["seconds"] = float(length[:-1])
    elif length:
        section["beats"] = int(length.rstrip("b"))
    return {**section, "energy": float(energy)} if energy else section


def _event(raw: str) -> dict:
    """ "impact@4.5" is 4.5 seconds, "impact@16b" beat 16; "impact@16b:-3" is 3 dB quieter."""
    kind, _, rest = raw.partition("@")
    at, _, gain = rest.partition(":")
    event: dict = {"type": kind, "beat": float(at[:-1])} if at.endswith("b") else {"type": kind, "t": float(at)}
    return {**event, "gain_db": float(gain)} if gain else event


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m hf_blender.audio", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("make", help="compose a soundtrack")
    make.add_argument("out", help="output .wav; beats.json is written next to it")
    make.add_argument("--mood", default="corporate")
    make.add_argument("--bpm", type=float)
    make.add_argument("--duration", type=float, default=30)
    make.add_argument(
        "--section", action="append", type=_section, help="intro=16 (beats) or intro=8s, @0.9 for the energy; repeat it"
    )
    make.add_argument(
        "--event",
        action="append",
        type=_event,
        help="whoosh@4.5 (seconds) or whoosh@8b (beat), :-3 for the gain; repeat it",
    )
    make.add_argument("--key")
    make.add_argument("--seed", type=int, default=0)
    make.add_argument("--no-auto-sfx", action="store_true")
    make.add_argument("--stems", action="store_true")
    fit = commands.add_parser("fit", help="trim or loop a track of yours to an exact length, on its beats")
    fit.add_argument("track")
    fit.add_argument("out")
    fit.add_argument("--duration", type=float, required=True)
    fit.add_argument("--bpm", type=float, help="the tempo, when you know it")
    beats = commands.add_parser("beats", help="detect the beats of a track and write beats.json")
    beats.add_argument("track")
    beats.add_argument("out", nargs="?", default="beats.json")
    beats.add_argument("--bpm", type=float, help="the tempo, when you know it")
    mix = commands.add_parser("mix", help="put a narration over music, with ducking and mastering")
    mix.add_argument("music")
    mix.add_argument("voice")
    mix.add_argument("out")
    mix.add_argument("--at", type=float, default=0.0)
    mix.add_argument("--duck", type=float, default=10.0, help="dB")
    check = commands.add_parser("check", help="loudness, peaks, silence, tempo and key of a file, as JSON")
    check.add_argument("track")
    tempo = commands.add_parser("tempo", help="tempos whose beats fall on cuts you already have")
    tempo.add_argument("cuts", nargs="+", type=float, help="seconds")
    tempo.add_argument("--fps", type=float, help="only tempos with whole frames per beat")
    tempo.add_argument("--low", type=float, default=80)
    tempo.add_argument("--high", type=float, default=130)
    args = parser.parse_args(argv)

    try:
        import soundfile as sf
    except ImportError:
        raise SystemExit(
            "needs numpy, scipy and soundfile: run with `uv run --with numpy --with scipy --with soundfile ...`"
        ) from None
    from . import beats as grids
    from . import check as quality
    from . import detect_key, make_soundtrack, master, suggest_bpm
    from . import mix as mixdown
    from .dsp import SR
    from .fit import fit_to_duration, read_audio

    def detect(x, bpm):
        return grids.detect_beats(x, *((bpm * 0.97, bpm * 1.03) if bpm else (60, 180)))

    if args.command == "make":
        track = make_soundtrack(
            args.mood,
            args.bpm,
            args.duration,
            args.section,
            args.event,
            args.seed,
            key=args.key,
            auto_sfx=not args.no_auto_sfx,
        )
        wav, beats_path = track.save(args.out, stems=args.stems)
        report = {
            "wav": str(wav),
            "beats": str(beats_path),
            **track.grid.info,
            "bpm": track.grid.bpm,
            **quality(track.audio),
        }
    elif args.command == "fit":
        x = read_audio(args.track)
        fitted, grid = fit_to_duration(x, args.duration, detect(x, args.bpm))
        fitted = master(fitted)
        sf.write(args.out, fitted, SR, subtype="PCM_24")
        grid.save(Path(args.out).with_suffix(".beats.json"))
        report = {"bpm": grid.bpm, **grid.info, **quality(fitted)}
    elif args.command == "beats":
        grid = detect(read_audio(args.track), args.bpm)
        grid.save(args.out)
        report = {"beats": args.out, "bpm": grid.bpm, "offset": grid.offset, **grid.info}
    elif args.command == "mix":
        mixed = mixdown(read_audio(args.music), read_audio(args.voice), args.at, duck_db=args.duck)
        sf.write(args.out, mixed, SR, subtype="PCM_24")
        report = quality(mixed)
    elif args.command == "check":
        x = read_audio(args.track)
        grid = detect(x, None)
        report = {
            **quality(x),
            "bpm": grid.bpm,
            "beat_confidence": grid.info["confidence"],
            "key": detect_key(x)["key"],
        }
    else:
        report = suggest_bpm(args.cuts, args.low, args.high, args.fps)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
