"""Lyrics and a style -> a song in the project: audio/<name>/song.flac, with its beats and the times of its words."""

import re
from collections.abc import Callable
from pathlib import Path

from ..projects import update_project_page
from ..recipes.songs import fit
from ..spec import UserError
from . import place as places
from . import presets, takes, work
from .asset import Asset, seed_of
from .place import Place


def make(
    lyrics: str | None = None,
    style: str = "",
    *,
    audio: str | None = None,
    name: str | None = None,
    instrumental: bool = False,
    duration: float | None = None,
    bpm: int | None = None,
    key: str | None = None,
    language: str | None = None,
    count: int = 4,
    preset: str | None = None,
    settings: dict | None = None,
    max_usd: float = 1.0,
    project: str | None = None,
    typed: str = "",
    place: Place | None = None,
    say: Callable[[str], None] = lambda text: None,
) -> Asset:
    """`lyrics`: a text file. Without it, `instrumental` music. `audio`: a song made elsewhere, whose beats and words are found."""
    words = read_lyrics(lyrics)
    if not audio and not words and not instrumental:
        raise UserError("Give a text file with the lyrics, or --instrumental for music without a voice.")
    if instrumental and words:
        raise UserError("--instrumental has no lyrics: leave one of the two out.")
    if not audio and not style.strip():
        raise UserError('Describe the music: --style "warm indie folk, female voice, fingerpicked guitar, hopeful".')
    if audio and not Path(audio).expanduser().is_file():
        raise UserError(f"--audio {audio} does not exist.")
    place, preset = place or places.find(project), presets.find("song", preset)
    name = places.check_name(name or Path(lyrics or audio or "music").stem)
    takes.check_free(place, "song", name)
    first = takes.next_number(place, "song", name)
    asked = {"duration": duration or 0, "bpm": bpm or 0, "key": key or "", "language": language or guess(words), "takes": 1 if audio else count}
    asked = {**asked, "seed": first - 1, **preset.settings, **(settings or {})}
    seed_of(asked, 0)
    if preset.recipe == "songs" and (wrong := fit.refused(style, words, {**asked, "duration": 0} if audio else asked)):
        raise UserError(wrong)
    tell_length(words, style, asked["duration"], audio, say)
    if words and not language:
        say(f"Language of the lyrics: {asked['language']} (--language to choose).")
    seconds, number = asked["duration"] or (60 if audio else fit.suggest(words, style)), asked["takes"]
    inputs = {"style": style, "lyrics": words, "audio": Path(audio).expanduser() if audio else None}
    two = bool(words) and not audio and asked.get("singer") == "auto"  # the second one has the numbers after those of the first
    request = work.Request(inputs, asked, f"audio/{name}/takes/{first}", number * seconds / 60, number * (1 + two))
    made = work.make("song", preset, [request], place, max_usd, typed, say, f"{number} takes" if number > 1 else "")
    source = Path(lyrics or audio).name if lyrics or audio else style
    song = record(place, name, source, words, style, preset.name, made, range(first, first + request.takes))
    update_project_page(place.store, place.project)
    return song


def read_lyrics(path: str | None) -> str:
    if not path:
        return ""
    file = Path(path).expanduser()
    if not file.is_file():
        raise UserError(f"Lyrics {path}: no such file. Write the words in a text file, one line per sung line.")
    try:
        words = file.read_text(encoding="utf-8-sig").strip()
    except UnicodeDecodeError:
        raise UserError(f"Lyrics {path}: not a text file in UTF-8. Save it as plain text, UTF-8: not .docx, .pdf or .rtf.") from None
    if not fit.parse(words)[0]:
        raise UserError(f"Lyrics {path}: no words to sing. For music without a voice, give --instrumental and no lyrics.")
    return words


def tell_length(words: str, style: str, duration: float | None, audio: str | None, say) -> None:
    """A singer who gets too little time drops lines: said before it costs anything."""
    if audio or not words:
        return
    if not re.search(r"^\s*\[.+\]\s*$", words, re.M):
        say("Note: no [verse] or [chorus] line in the lyrics. With them, fewer words get lost.")
    if not duration:
        say(f"{len(fit.parse(words)[0])} words: a song of about {fit.suggest(words, style)} s (--duration to choose).")
    elif warning := fit.warning(words, style, duration):
        say(f"WARNING: {warning}")


COMMON = {
    "fr": "le la les et je tu dans une des est pas sur nous vous",
    "es": "el los las y yo tú en una es no con por que mi",
    "de": "der die das und ich du ist nicht mit ein eine wir",
    "it": "il lo gli e io tu nel una è non con per che mia",
    "pt": "o os as e eu você em uma é não com por que minha",
    "en": "the and i you in a is not on with we my of to",
}


SCRIPTS = {
    "ja": r"[\u3040-\u30ff]",  # kana: before Chinese, Japanese has both
    "ko": r"[\uac00-\ud7af]",
    "zh": r"[\u3400-\u9fff]",
    "uk": r"[іїєґ]",
    "ru": r"[а-яё]",
    "ar": r"[\u0600-\u06ff]",
    "he": r"[\u0590-\u05ff]",
    "el": r"[α-ω]",
    "hi": r"[\u0900-\u097f]",
    "th": r"[\u0e00-\u0e7f]",
}


def guess(words: str) -> str:
    """The language of the lyrics, from its letters or its small words. `--language` when it is wrong."""
    sung = re.sub(r"\[.*?\]", " ", words).lower()  # [verse] is English in every song
    if (letters := len(re.findall(r"[^\W\d_]", sung))) == 0:
        return "en"
    for language, script in SCRIPTS.items():
        if len(re.findall(script, sung)) > letters * (0.02 if language == "uk" else 0.2):
            return language
    count = {language: sum(word in common.split() for word in re.findall(r"\w+", sung)) for language, common in COMMON.items()}
    best = max(count, key=count.get)
    return best if count[best] > count["en"] else "en"


def record(place: Place, name: str, source: str, words: str, style: str, preset: str, made: work.Made, numbers: range) -> Asset:
    """Writes song.json with the new takes, and chooses the one with the best measures. `numbers`: those kept for this command,
    more than were needed when the first singer was good enough."""
    said = {number: one for number, one in takes.results(place, "song", name, list(numbers)).items() if number == numbers[0] or one != takes.NOTHING}
    takes.free(place, "song", name, [number for number in numbers if number not in said])
    failed = {number: one["error"] for number, one in said.items() if one.get("error")}
    good = {number: one for number, one in said.items() if number not in failed}
    if not good:
        raise UserError(f"No take of {name} worked: {'; '.join(dict.fromkeys(failed.values()))}\n{made.trouble}".strip())
    if words:
        root = f"{place.folder('song', name)}/takes"
        place.store.upload({f"{root}/{number}/lyrics.txt": f"{words}\n".encode() for number in good})
    known = takes.read(place, "song", name) or {"takes": []}
    cost = round(made.cost_usd / len(good), 4)
    for number, one in good.items():
        known["takes"].append(takes.described(number, one | {"settings": {"style": style, **one.get("settings", {})}}, source, preset, made.run.id, cost))
    best = max(good, key=lambda number: (good[number].get("enough", False) and good[number].get("best", False), good[number].get("score", 0)))
    known["suggested"] = {"take": best, "why": why(good[best])}
    return Asset(place, "song", name, takes.choose(place, "song", name, known, best), list(good), failed)


def why(facts: dict) -> str:
    said = [facts.get("sung") is not None and f"{facts['sung']:.0%} of the words", bool(facts.get("bpm")) and f"{facts['bpm']:.0f} BPM", not facts.get("warnings") and "no warning"]
    return "best measures: " + ", ".join(filter(None, said))


def film_lines(song: Asset) -> list[str]:
    """What to paste in film.toml. Its paths start at the folder of the film."""
    folder = f"audio/{song.name}"
    lines = ["[audio]", f'file = "{folder}/song.flac"', f'beats = "{folder}/beats.json"']
    if (song.folder / "captions.json").is_file():
        lines += ["", "[captions]  # each line on screen while it is sung; ctx.words in the shots", f'file = "{folder}/captions.json"']
    return lines
