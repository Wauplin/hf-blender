# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "kokoro>=0.9.4", "misaki[en]>=0.9.4", "soundfile", "numpy", "torch>=2.4,<2.9",
#   "en-core-web-sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl",
# ]
# [tool.uv.sources]
# torch = { index = "pytorch-cpu" }
# [[tool.uv.index]]
# name = "pytorch-cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
# ///
"""Narration with word timestamps (Kokoro-82M, Apache-2.0). Runs on a CPU job:

hf jobs uv run --flavor cpu-upgrade --timeout 15m -l hf-blender=1 \
  -v hf://buckets/<user>/blender-projects/<project>/audio:/out \
  narrate.py --out /out --duration 20 --line "0.5: Every frame starts as an idea." --line "6: Then the light arrives."

In a film, `hf blender film narrate` does all of this. Writes narration.wav and .flac (48 kHz mono, each line at its
time), captions.json (words and lines with start and end), captions.srt, and captions.toml (word-by-word captions for film.toml).
"""

import argparse
import json
import re
import time
from pathlib import Path

RATE = 24_000


def parse_line(raw: str) -> tuple[float | None, str]:
    match = re.match(r"\s*(\d+(?:\.\d+)?)\s*:\s*(.+)", raw, re.S)
    return (float(match[1]), match[2].strip()) if match else (None, raw.strip())


def group_words(words: list[dict], most: int = 4, gap: float = 0.35) -> list[dict]:
    """Short on-screen captions: phrases (cut at punctuation, pauses, new lines) in even groups of up to `most` words."""
    phrases: list[list[dict]] = [[]]
    for word, following in zip(words, words[1:] + [None]):
        phrases[-1].append(word)
        if following and (
            re.search(r"[.,;:!?]$", word["text"])
            or following["line"] != word["line"]
            or following["start"] - word["end"] > gap
        ):
            phrases.append([])
    groups = []
    for phrase in filter(None, phrases):
        count = -(-len(phrase) // most)
        for i in range(count):
            part = phrase[i * len(phrase) // count : (i + 1) * len(phrase) // count]
            groups.append(
                {
                    "text": " ".join(w["text"] for w in part),
                    "start": part[0]["start"],
                    "end": part[-1]["end"],
                    "words": part,
                }
            )
    return groups


def to_srt(groups: list[dict]) -> str:
    def stamp(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"

    return "\n".join(f"{i}\n{stamp(g['start'])} --> {stamp(g['end'])}\n{g['text']}\n" for i, g in enumerate(groups, 1))


def to_film_toml(words: list[dict]) -> str:
    """One `[[text]]` caption per line of narration, to paste at the end of film.toml."""
    blocks = []
    for index in dict.fromkeys(w["line"] for w in words):
        line = [w for w in words if w["line"] == index]
        at = max(0.0, round(line[0]["start"] - 0.1, 3))  # on screen just before the voice
        timed = ", ".join(f"[{json.dumps(w['text'], ensure_ascii=False)}, {round(w['start'] - at, 3)}]" for w in line)
        text = json.dumps(" ".join(w["text"] for w in line), ensure_ascii=False)
        blocks.append(
            f'[[text]]\nstyle = "caption"\ntext = {text}\nat = {at}\nduration = {round(line[-1]["end"] - at + 0.35, 3)}\n'
            f"words = [{timed}]\n"
        )
    return "\n".join(blocks)


def merge_tokens(tokens, at: float, line: int) -> list[dict]:
    """Kokoro tokens to words: punctuation joins the word before it."""
    words = []
    for token in tokens:
        text = token.text.strip()
        if not text:
            continue
        timed = token.start_ts is not None and token.end_ts is not None
        glued = words and not words[-1]["space"]
        if not re.search(r"\w", text) or not timed or glued:
            if words:
                words[-1]["text"] += text
                words[-1]["space"] = bool(token.whitespace)
                if timed and re.search(r"\w", text):
                    words[-1]["end"] = round(at + token.end_ts, 3)
            continue
        words.append(
            {
                "text": text,
                "start": round(at + token.start_ts, 3),
                "end": round(at + token.end_ts, 3),
                "line": line,
                "space": bool(token.whitespace),
            }
        )
    return [{k: v for k, v in w.items() if k != "space"} for w in words]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--line", action="append", default=[], help='text, or "<seconds>: text" to place it; repeat it')
    parser.add_argument("--lines-file", help="text file with one such line per row")
    parser.add_argument(
        "--voice", default="af_heart", help="see VOICES.md of hexgrad/Kokoro-82M; its first letter sets the language"
    )
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--gap", type=float, default=0.4, help="pause between lines without a time")
    parser.add_argument("--duration", type=float, help="length of narration.wav (default: end of the speech)")
    parser.add_argument("--out", default=".")
    args = parser.parse_args()
    raw = args.line + (Path(args.lines_file).read_text().splitlines() if args.lines_file else [])
    lines = [parse_line(x) for x in raw if x.strip()]
    if not lines:
        parser.error("give at least one --line or a --lines-file")

    began = time.time()
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline

    pipeline = KPipeline(lang_code=args.voice[0], repo_id="hexgrad/Kokoro-82M")
    loaded = time.time()
    placed, words, spoken, cursor = [], [], [], 0.0
    for index, (at, text) in enumerate(lines):
        if at is not None and at < cursor - 1e-3 and index:
            print(f"warning: line {index + 1} starts at {at}s but the one before ends at {cursor:.2f}s; it is moved")
        start = max(at if at is not None else cursor + (args.gap if index else 0), cursor)
        began_at = start
        for result in pipeline(text, voice=args.voice, speed=args.speed):
            audio = result.audio.numpy()
            placed.append((start, audio))
            if result.tokens:  # word times exist for English voices only
                words += merge_tokens(result.tokens, start, index)
            start += len(audio) / RATE
        cursor = start
        shown = re.sub(r"\[([^\]]+)\]\(/[^)]*/\)", r"\1", text)  # without the sounds given for a word
        spoken.append({"text": shown, "asked": at, "start": round(began_at, 3), "end": round(start, 3)})
    total = args.duration or cursor + 0.2
    if cursor > total:
        print(f"warning: the speech ends at {cursor:.2f}s, after the {total}s asked: the end is cut")
    track = np.zeros(int(round(total * RATE)), dtype=np.float32)
    for start, audio in placed:
        a = int(start * RATE)
        part = audio[: max(0, len(track) - a)]
        track[a : a + len(part)] += part
    track *= 0.89 / max(np.abs(track).max(), 1e-6)
    track = np.interp(np.arange(len(track) * 2) / 2, np.arange(len(track)), track)  # 48 kHz like the music
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sf.write(out / "narration.wav", track, RATE * 2)
    sf.write(out / "narration.flac", track, RATE * 2)
    groups = group_words(words)
    captions = {"voice": args.voice, "model": "hexgrad/Kokoro-82M", "duration": total, "lines": spoken, "words": words}
    captions["groups"] = groups
    (out / "captions.json").write_text(json.dumps(captions, indent=1) + "\n")
    (out / "captions.srt").write_text(to_srt(groups))
    (out / "captions.toml").write_text(to_film_toml(words))
    print(
        json.dumps(
            {
                "speech_s": round(cursor, 2),
                "words": len(words),
                "load_s": round(loaded - began, 1),
                "synthesis_s": round(time.time() - loaded, 1),
            }
        )
    )


if __name__ == "__main__":
    main()
