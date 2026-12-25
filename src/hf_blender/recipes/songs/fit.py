"""Do these lyrics fit in this many seconds? Known before paying: the standard library only, the command line imports it too.

A singer who gets too little time drops lines, most often the first ones. `suggest` proposes a length, `warning` says what is wrong,
`plain_tags` gives the sections the names that the singers know.
"""

import math
import re
import unicodedata

# Syllables per second, over the whole song: (lines are lost in most takes, some takes lose a line). At most the second is comfortable.
# Measured on 380 takes of 14 songs in 5 languages (benchmarks/data/song_runs.json, "lengths"): share of the words that one take sings,
# 96 % under 1.5, 88 % up to 1.9, 83 % up to 2.2
RATES = {"sung": (1.9, 1.5), "rap": (3.3, 2.6)}
AROUND = 4.0  # seconds for a beginning and an ending
SHORTEST, LONGEST, INSTRUMENTAL = 10, 240, 30  # seconds
TAKES = 4  # of one singer, in one call
STYLE_LETTERS, LYRICS_LETTERS = 1000, 6000
VOWELS = "aeiouyœæøаеёиоуыэюяіїєαεηιουωאוי"
ONE_EACH = r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"  # kana, Chinese characters, hangul: one syllable each

# Section names that the singers do not know -> the ones they do. With [Build] and [Drop], a third of an electro song was not sung:
# 67 % of its words, 83 % with these names (24 takes)
PLAIN = {
    "build": "Pre-Chorus",
    "drop": "Chorus",
    "hook": "Chorus",
    "refrain": "Chorus",
    "couplet": "Verse",
    "pont": "Bridge",
}


def plain_tags(lyrics: str) -> str:
    """The lyrics for the model: [Drop 2] is [Chorus 2]. The files keep the names of the user."""
    known = "|".join(PLAIN)
    return re.sub(rf"\[\s*({known})(?:[- ]?up)?\b", lambda tag: f"[{PLAIN[tag[1].lower()]}", lyrics, flags=re.I)


def parse(lyrics: str) -> tuple[list[dict], list[dict], list[dict]]:
    """Words (text, line, section, backing), lines and sections. A line in [brackets] names a section and is not sung,
    words in (parentheses) are for the backing voices."""
    words, lines, sections, backing = [], [], [], False
    for raw in filter(None, map(str.strip, lyrics.splitlines())):
        if tag := re.fullmatch(r"\[([^\]]*)\]", raw):
            sections.append({"name": tag[1].strip(), "lines": []})
            continue
        if not sections:
            sections.append({"name": "", "lines": []})
        tokens = re.sub(r"\[[^\]]*\]", " ", raw).split()
        if not any(re.search(r"\w", token) for token in tokens):
            continue
        for token in tokens:
            backing = backing or token.startswith("(")
            first = not words or words[-1]["line"] != len(lines)
            if re.search(r"\w", token):
                words.append({"text": token, "line": len(lines), "section": len(sections) - 1, "backing": backing})
            elif not first:  # a lone "?" or "!", as French writes it, belongs to the word before
                words[-1]["text"] += "\u00a0" + token
            backing = backing and ")" not in token
        sections[-1]["lines"].append(len(lines))
        lines.append({"text": " ".join(tokens), "section": len(sections) - 1})
    return words, lines, sections


def syllables(word: str) -> int:
    """Groups of vowels: near enough for the languages with an alphabet."""
    word = re.sub(r"[éèê](?=\W*$)", "i", unicodedata.normalize("NFC", word.lower()))  # an accent is always sung
    plain = "".join(c for c in unicodedata.normalize("NFD", word) if not unicodedata.combining(c))
    if each := len(re.findall(ONE_EACH, word)):
        return each
    if digits := len(re.findall(r"\d", plain)):
        return 2 * digits
    if re.fullmatch(r"\W*[a-z']+\W*", plain) and len(re.findall(f"[{VOWELS}]+", plain)) > 1:
        plain = re.sub(r"(?<![l])e(s?)(\W*)$", r"\1\2", plain)  # the silent e of "home" and "lune"
    return max(1, len(re.findall(f"[{VOWELS}]+", plain)))


def rates(style: str) -> tuple[float, float]:
    return RATES["rap" if re.search(r"\b(rap|rapper|hip[- ]?hop|drill)\b", style.lower()) else "sung"]


def count(lyrics: str) -> int:
    return sum(syllables(word["text"]) for word in parse(lyrics)[0])


def comfortable(lyrics: str, style: str = "") -> int:
    """Seconds that these words need, however many."""
    return math.ceil(AROUND + count(lyrics) / rates(style)[1])


def suggest(lyrics: str, style: str = "") -> int:
    """A length in seconds for these lyrics; of an instrumental, without lyrics: 30."""
    if not parse(lyrics)[0]:
        return INSTRUMENTAL
    return min(LONGEST, max(SHORTEST, comfortable(lyrics, style)))


def refused(style: str, lyrics: str, settings: dict) -> str | None:
    """Why the recipe does not take these. The command line asks too, before a Job is paid."""
    if len(style) > STYLE_LETTERS or len(lyrics) > LYRICS_LETTERS:
        return f"Too long: at most {STYLE_LETTERS} letters of style and {LYRICS_LETTERS} of lyrics."
    takes, seconds, bpm, key = (settings.get(name) or 0 for name in ("takes", "duration", "bpm", "key"))
    if wrong := next((name for name, value in (("takes", takes), ("duration", seconds), ("bpm", bpm)) if not isinstance(value, (int, float))), None):
        return f"{wrong}: {settings[wrong]!r} is not a number."
    if "takes" in settings and not 1 <= takes <= TAKES:
        return f"takes: 1 to {TAKES} in one command. Run it again for more: the takes of before stay."
    if seconds and not SHORTEST <= seconds <= LONGEST:
        return f"duration: {SHORTEST} to {LONGEST} seconds."
    if bpm and not 30 <= bpm <= 300:
        return "bpm: 30 to 300, or 0 to let the model choose."
    if key and not re.fullmatch(r"[A-G][#b♯♭]? (major|minor)", str(key)):
        return "key: such as 'C major' or 'F# minor'."
    return None


def warning(lyrics: str, style: str, duration: float) -> str | None:
    """What will go wrong with this length, and the seconds that would do, or None."""
    words = len(parse(lyrics)[0])
    if not words:
        return None
    lost, usual = rates(style)
    speed, enough = count(lyrics) / duration, comfortable(lyrics, style)
    if speed > usual:
        likely = "whole lines will be missing" if speed > lost else "some takes may miss a line"
        cure = (
            f"{enough} s would do, or fewer words"
            if enough <= LONGEST
            else f"Make two songs, or use fewer words: {LONGEST} s is the longest"
        )
        return f"{words} words in {duration:g} s is fast, {speed:.1f} syllables per second where {usual:g} is comfortable: {likely}. {cure}."
    if duration > 2.5 * enough:
        return f"{words} words for {duration:g} s: long parts without a voice, or words that were not asked. {suggest(lyrics, style)} s would do."
    return None
