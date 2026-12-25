"""Do these lyrics fit in this many seconds? Known before paying: the standard library only, the command line imports it too.

A singer who gets too little time drops lines, most often the first ones. `suggest` proposes a length, `warning` says what is wrong.
"""

import re
import unicodedata

# Syllables per second, over the whole song. Up to the second number a take loses about 5 % of its words, above the first 17 % or more.
# Measured on 380 takes of 14 songs in 5 languages (benchmarks/data/song_runs.json, "lengths")
RATES = {"sung": (1.9, 1.5), "rap": (3.3, 2.6)}
AROUND = 4.0  # seconds for a beginning and an ending
SHORTEST, LONGEST, INSTRUMENTAL = 10, 240, 30  # seconds
VOWELS = "aeiouyœæøаеёиоуыэюяіїєαεηιουωאוי"
ONE_EACH = r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"  # kana, Chinese characters, hangul: one syllable each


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


def seconds_needed(lyrics: str, style: str = "") -> tuple[float, float]:
    """The shortest song that can hold these words, and a comfortable one."""
    count = sum(syllables(word["text"]) for word in parse(lyrics)[0])
    fastest, usual = RATES["rap" if re.search(r"\b(rap|rapper|hip[- ]?hop|drill)\b", style.lower()) else "sung"]
    return count / fastest, AROUND + count / usual


def suggest(lyrics: str, style: str = "") -> int:
    """A length in seconds for these lyrics; of an instrumental, without lyrics: 30."""
    if not parse(lyrics)[0]:
        return INSTRUMENTAL
    return min(LONGEST, max(SHORTEST, round(seconds_needed(lyrics, style)[1])))


def warning(lyrics: str, style: str, duration: float) -> str | None:
    """What will go wrong with this length, or None."""
    words = len(parse(lyrics)[0])
    if not words:
        return None
    least, usual = seconds_needed(lyrics, style)
    if least > LONGEST:
        return f"{words} words are many for one song of at most {LONGEST} s: make two songs."
    if duration < least:
        return f"{words} words in {duration:g} s is fast: the singer is likely to drop lines. Give {suggest(lyrics, style)} s, or fewer words."
    if duration > 2.5 * usual:
        return f"{words} words for {duration:g} s: long parts without a voice, or words that were not asked. {suggest(lyrics, style)} s would do."
    return None
