"""What was measured on a take: its captions, its warnings, and a score to choose between takes. Nobody listened."""

from __future__ import annotations

import fit

from hf_blender.audio.beats import BeatGrid
from hf_blender.audio.narrate import group_words

UNSURE = 2.2  # under this confidence, detect_beats is often wrong
SURE = 0.85  # confidence of a word. On generated songs, five times in six a word under it is more than 0.2 s from where a second aligner puts it
# A take is good enough when this share of its words was found with a confidence over SURE, and with this score. The study of the singers
# asks 95 % of the words from a speech recogniser, which this recipe has not. On its 80 takes, "90 % are sure" says the same for 48 of the 49
# good ones and for 21 of the 31 others; of the 10 let through, 3 had less than 90 % of the words (short jingles, mostly)
ENOUGH_SURE, ENOUGH_SCORE, ENOUGH_SUNG = 0.9, 0.9, 0.95
UNREAD = (
    "ja",
    "ko",
    "zh",
)  # languages where the confidence says nothing (Japanese: 0.02 to 0.4 for good takes; the others: not tried)
LONG_SILENCE = 2.0  # seconds


def captions(lyrics: str, times: list, length: float, singer: str) -> dict:
    """captions.json as `hf_blender.audio.narrate` writes it, with `sections`, `missing`: the words that were not sung, and `sure`, for each
    word: the chance that its time is right."""
    words, lines, sections = fit.parse(lyrics)
    for word, time in zip(words, times):
        word["start"], word["end"], word["sure"] = (round(value, 3) for value in time) if time else (None, None, 0.0)
    sung = [word for word in words if word["start"] is not None]
    timed = [{key: word[key] for key in ("text", "start", "end", "line", "sure")} for word in sung]
    return {
        "voice": "sung",
        "model": singer,
        "duration": round(length, 3),
        "lines": [
            {"text": line["text"], "asked": None, **span([w for w in sung if w["line"] == i])}
            for i, line in enumerate(lines)
        ],
        "words": timed,
        "groups": group_words(timed) if timed else [],
        "sections": [{**s, **span([w for w in sung if w["section"] == i])} for i, s in enumerate(sections)],
        "missing": [{"text": word["text"], "line": word["line"]} for word in words if word["start"] is None],
    }


def span(words: list[dict]) -> dict:
    if not words:
        return {"start": None, "end": None}
    return {"start": min(word["start"] for word in words), "end": max(word["end"] for word in words)}


def sections_on(grid: BeatGrid, timed: dict) -> list[dict]:
    """The sections that are sung, for beats.json: each begins on the beat nearest to its first word."""
    out = []
    for section in timed["sections"]:
        if section["start"] is not None:
            beat = max(0, round(grid.beat(section["start"])))
            out.append({"name": section["name"].lower(), "start": round(grid.time(beat), 4), "start_beat": beat})
    ends = [section["start"] for section in out[1:]] + [grid.duration]
    return [{**section, "end": round(end, 4)} for section, end in zip(out, ends)]


def tempo_error(bpm: float, asked: int) -> float:
    """Share of the asked tempo. The double and the half are the same music, counted otherwise."""
    return min(abs(bpm * factor / asked - 1) for factor in (0.5, 1, 2)) if asked else 0.0


def said(words: list[dict], most: int = 6) -> str:
    """The words between quotes, one group per line of the lyrics."""
    lines: dict[int, list[str]] = {}
    for word in words:
        lines.setdefault(word["line"], []).append(word["text"])
    groups = [f'"{" ".join(line)}"' for line in lines.values()]
    return ", ".join(groups[:most]) + (f" and in {len(groups) - most} more lines" if len(groups) > most else "")


def enough(take: dict, language: str) -> bool:
    """Is there nothing to sing again? The words are there, and nothing that breaks a film."""
    if not take["words"]:
        return True
    if take["sung"] < ENOUGH_SUNG:  # what is not even found is missing for certain
        return False
    return language[:2].lower() in UNREAD or take["clear"] >= ENOUGH_SURE and take["score"] >= ENOUGH_SCORE


def judge(take: dict) -> tuple[float, list[str]]:
    """A score of 0 to 1, and what is wrong in words. Words count most, then tempo, a real ending, no long silence."""
    warnings, quality = [], take["quality"]
    if take["missing"]:
        warnings.append(f"not in the song, {len(take['missing'])} of {take['words']} words: {said(take['missing'])}")
    if len(take["unsure"]) > (1 - ENOUGH_SURE) * take["words"]:
        warnings.append(
            f"the times of {len(take['unsure'])} words are not sure, and some may not be sung as written: do not cut on them"
        )
    error = tempo_error(take["bpm"], take["asked_bpm"])
    if error > 0.02:
        warnings.append(f"the tempo is {take['bpm']:g}, not the {take['asked_bpm']:g} asked")
    if take["bpm_confidence"] < UNSURE:
        warnings.append("no clear beat: check beats.json before you cut on it")
    if take["ending"] == "faded":
        lost = f", {take['words_cut']} words later than that are lost" if take.get("words_cut") else ""
        warnings.append(f"the song did not end in time: it is faded out{lost}")
    if take["quiet_end"] > LONG_SILENCE:
        warnings.append(f"the last {take['quiet_end']:g} s are silent")
    silence = quality["longest_silence_s"] - take["quiet_end"]
    if silence > LONG_SILENCE:
        warnings.append(f"a silence of {silence:.1f} s in the middle")
    if quality["clipped_samples"]:
        warnings.append(f"{quality['clipped_samples']} clipped samples")
    parts = [
        (0.6, take["sung"] * (0.5 + 0.5 * take["sure"]) if take["words"] else 1.0),
        (0.15, max(0.0, 1 - error / 0.05)),
        (0.05, min(1.0, take["bpm_confidence"] / (2 * UNSURE))),
        (0.1, 1.0 if take["ending"] == "real" and take["quiet_end"] <= LONG_SILENCE else 0.0),
        (0.1, 0.0 if silence > LONG_SILENCE or quality["clipped_samples"] else 1.0),
    ]
    return round(sum(weight * value for weight, value in parts), 3), warnings
