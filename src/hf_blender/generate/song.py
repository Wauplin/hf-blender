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
    on: str = "auto",
    max_usd: float = 1.0,
    project: str | None = None,
    typed: str = "",
    place: Place | None = None,
    say: Callable[[str], None] = lambda text: None,
) -> Asset:
    """`lyrics`: a text file. Without it, `instrumental` music. `audio`: a song made elsewhere, whose beats and words are found."""
    words = read_lyrics(lyrics)
    if not audio and not words and not instrumental:
        raise UserError("Give --lyrics FILE, or --instrumental for music without a voice.")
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
    made = {first: work.make("song", preset, [request], place, on, max_usd, typed, say)}
    if two and made[first].place == "space" and not enough(place, name, first):
        made |= second_singer(preset, request, seconds, place, name, first + number, on, max_usd, typed, say)
    source = Path(lyrics or audio).name if lyrics or audio else style
    song = record(place, name, source, words, style, preset.name, made, range(first, first + request.takes))
    update_project_page(place.store, place.project)
    return song


def enough(place: Place, name: str, number: int) -> bool:
    """Whether the recipe found a take of this call good enough: nearly every word is sung, and clear."""
    said = place.store.read_json(f"{place.folder('song', name)}/takes/{number}/result.json") or {}
    return said.get("enough", True)


def second_singer(preset, request: work.Request, seconds: float, place: Place, name: str, first: int, on, max_usd, typed, say) -> dict[int, work.Made]:
    """A Job does this by itself. On a Space it is another call: a model that is slower and skips fewer words."""
    say("No take sings every word clearly: a second singer tries, slower and more careful.")
    settings = {**request.settings, "singer": "sft", "duration": request.settings["duration"] or seconds}
    try:
        again = work.Request(request.inputs, settings, f"audio/{name}/takes/{first}", request.amount, request.settings["takes"])
        return {first: work.make("song", preset, [again], place, on, max_usd, typed, say)}
    except UserError as error:  # the first takes are there, and paid
        say(f"{error} Keeping the takes of the first singer.")
        return {}


def read_lyrics(path: str | None) -> str:
    if not path:
        return ""
    file = Path(path).expanduser()
    if not file.is_file():
        raise UserError(f"--lyrics {path} does not exist: write the words in a text file, one line per sung line.")
    try:
        words = file.read_text(encoding="utf-8-sig").strip()
    except UnicodeDecodeError:
        raise UserError(f"--lyrics {path} is not a text file in UTF-8. Save it as plain text, UTF-8: not .docx, .pdf or .rtf.") from None
    if not fit.parse(words)[0]:
        raise UserError(f"--lyrics {path} has no words to sing. For music without a voice: --instrumental, without --lyrics.")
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


def record(place: Place, name: str, source: str, words: str, style: str, preset: str, made: dict[int, work.Made], numbers: range) -> Asset:
    """Writes song.json with the new takes, and chooses the one with the best measures. `made`: {first take of a call: how it was made}.
    `numbers`: those kept for this command, more than were needed when the first singer was good enough."""
    said = {number: one for number, one in takes.results(place, "song", name, list(numbers)).items() if number in made or one != takes.NOTHING}
    takes.free(place, "song", name, [number for number in numbers if number not in said])
    failed = {number: one["error"] for number, one in said.items() if one.get("error")}
    good = {number: one for number, one in said.items() if number not in failed}
    if not good:
        raise UserError(f"No take of {name} worked: {'; '.join(dict.fromkeys(failed.values()))}\n{next(iter(made.values())).trouble}".strip())
    if words:
        root = f"{place.folder('song', name)}/takes"
        place.store.upload({f"{root}/{number}/lyrics.txt": f"{words}\n".encode() for number in good})
    known = takes.read(place, "song", name) or {"takes": []}
    call = {number: max(first for first in made if first <= number) for number in good}
    for number, one in good.items():
        how = made[call[number]]
        cost = round(how.cost_usd / list(call.values()).count(call[number]), 4)
        known["takes"].append(takes.described(number, one | {"settings": {"style": style, **one.get("settings", {})}}, source, preset, how.run.id if how.run else None, cost))
    best = max(good, key=lambda number: (good[number].get("enough", False) and good[number].get("best", False), good[number].get("score", 0)))
    return Asset(place, "song", name, takes.choose(place, "song", name, known, best), list(good), failed)


def film_lines(song: Asset) -> list[str]:
    """What to paste in film.toml. Its paths start at the folder of the film."""
    folder = f"audio/{song.name}"
    lines = ["[audio]", f'file = "{folder}/song.flac"', f'beats = "{folder}/beats.json"']
    if (song.folder / "captions.json").is_file():
        lines += ["", "[captions]  # each line on screen while it is sung; ctx.words in the shots", f'file = "{folder}/captions.json"']
    return lines
