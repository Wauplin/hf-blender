"""Lyrics and a style -> a song in the project: audio/<name>/song.flac, with its beats and the times of its words."""

import re
from collections.abc import Callable
from pathlib import Path

from ..projects import update_project_page
from ..recipes.songs import fit
from ..spec import UserError
from . import place as places
from . import presets, takes, work
from .asset import Asset
from .place import Place

LANGUAGES = "en fr es de it pt nl pl ru ja zh ko".split()  # ACE-Step sings more. Tested: see docs/songs.md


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
    tell_length(words, style, duration, audio, say)
    seconds = duration or (fit.suggest(words, style) if not audio else 60)
    first, number = takes.next_number(place, "song", name), 1 if audio else count
    asked = {"duration": duration or 0, "bpm": bpm or 0, "key": key or "", "language": language or guess(words), "takes": number}
    asked = {**asked, "seed": first - 1, **preset.settings, **(settings or {})}
    inputs = {"style": style, "lyrics": words, "audio": Path(audio).expanduser() if audio else None}
    request = work.Request(inputs, asked, f"audio/{name}/takes/{first}", number * seconds / 60)
    made = work.make("song", preset, [request], place, on, max_usd, typed, say)
    source = Path(lyrics or audio).name if lyrics or audio else style
    song = record(place, name, source, words, list(range(first, first + number)), preset.name, made)
    update_project_page(place.store, place.project)
    return song


def read_lyrics(path: str | None) -> str:
    if not path:
        return ""
    file = Path(path).expanduser()
    if not file.is_file():
        raise UserError(f"--lyrics {path} does not exist: write the words in a text file, one line per sung line.")
    return file.read_text(encoding="utf-8").strip()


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


def guess(words: str) -> str:
    """The language of the lyrics, from its small words. `--language` when it is wrong."""
    said = words.lower().split()
    if any("\u3040" <= letter <= "\u30ff" for letter in words):
        return "ja"
    count = {language: sum(word in common.split() for word in said) for language, common in COMMON.items()}
    best = max(count, key=count.get)
    return best if count[best] > count["en"] else "en"


def record(place: Place, name: str, source: str, words: str, numbers: list[int], preset: str, made: work.Made) -> Asset:
    """Writes song.json with the new takes, and chooses the one with the best measures."""
    said = takes.results(place, "song", name, numbers)
    failed = {number: one["error"] for number, one in said.items() if one.get("error")}
    good = {number: one for number, one in said.items() if number not in failed}
    if not good:
        raise UserError(f"No take of {name} worked: {'; '.join(dict.fromkeys(failed.values()))}\n{made.trouble}".strip())
    if words:
        root = f"{place.folder('song', name)}/takes"
        place.store.upload({f"{root}/{number}/lyrics.txt": f"{words}\n".encode() for number in good})
    known = takes.read(place, "song", name) or {"takes": []}
    cost, run = round(made.cost_usd / len(good), 4), made.run.id if made.run else None
    known["takes"] = [*known["takes"], *(takes.described(n, one, source, preset, run, cost) for n, one in good.items())]
    best = max(good, key=lambda number: good[number].get("score", 0))
    return Asset(place, "song", name, takes.choose(place, "song", name, known, best), list(good), failed)


def film_lines(song: Asset) -> list[str]:
    """What to paste in film.toml. Its paths start at the folder of the film."""
    folder = f"audio/{song.name}"
    lines = ["[audio]", f'file = "{folder}/song.flac"', f'beats = "{folder}/beats.json"']
    if (song.folder / "captions.json").is_file():
        lines += ["", "[captions]  # each line on screen while it is sung; ctx.words in the shots", f'file = "{folder}/captions.json"']
    return lines
