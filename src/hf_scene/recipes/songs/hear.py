"""What two speech models hear in a voice, and when. The GPU half of the word times: `timing.py` does the rest on the CPU.

- letters, every 20 ms: a wav2vec 2.0 for many languages (omniASR)
- pieces of words every 80 ms, starts and ends of words every 10 ms: the two timing heads of Cohere Transcribe
"""

import json
import re
import unicodedata

import numpy as np
import torch

LETTERS = {"id": "SajayR/omniasr-ctc-300m-forced-aligner", "revision": "3bf7ccf2e5215a7ae70e3d64442732c6cbdde945"}
BOUNDS = {"id": "CohereLabs/cohere-transcribe-2.0", "revision": "e7a14c47621a0b2f905fe22e42f601ac0e218201"}
RATE = 16000
BATCH = 4  # windows of 30 s at once
ALPHABET = "abcdefghijklmnopqrstuvwxyzàâäçéèêëîïôöùûüÿ'"
letters = bounds = None


def load(letters_folder: str, bounds_folder: str) -> None:
    global letters, bounds
    letters, bounds = Letters(letters_folder), Bounds(bounds_folder)


def spoken(text: str, language: str) -> str:
    """The letters that are sung: numbers in words, no punctuation, lower case."""
    from num2words import num2words

    def in_words(number):
        try:
            return f" {num2words(int(number[0]), lang=language)} "
        except NotImplementedError:  # a language that num2words does not know
            return " "

    text = unicodedata.normalize("NFKC", text).lower().replace("’", "'").replace("œ", "oe").replace("æ", "ae")
    text = re.sub(r"\d+", in_words, text).replace("_", " ")
    return " ".join(re.sub(r"[^\w']+", " ", unicodedata.normalize("NFKC", text)).split()).strip("'")


def windows(sound: np.ndarray, size: int, side: int) -> np.ndarray:
    """The sound in pieces of `size`, each with `side` samples of its neighbours at both ends, silence outside."""
    step = size - 2 * side
    count = max(1, -(-len(sound) // step))
    padded = np.pad(sound, (side, count * step + side - len(sound)))
    return np.stack([padded[i * step : i * step + size] for i in range(count)])


class Letters:
    HOP, SIZE, SIDE = 320, 30 * RATE, 2 * RATE

    def __init__(self, folder: str):
        from transformers import AutoFeatureExtractor, Wav2Vec2ForCTC

        with open(f"{folder}/config.json") as config, open(f"{folder}/vocab.json") as vocab:
            blank, self.vocab = json.load(config).get("pad_token_id"), json.load(vocab)
        self.blank = next((self.vocab[name] for name in ("<blank>", "[PAD]", "<pad>") if name in self.vocab), blank)
        self.net = Wav2Vec2ForCTC.from_pretrained(folder, dtype=torch.float16).eval().to("cuda")
        self.features = AutoFeatureExtractor.from_pretrained(folder)

    def hear(self, sound: np.ndarray, words: list[str]) -> tuple[np.ndarray, list[list[int]]]:
        """Log probabilities of silence, of each letter that counts, of the best other one; and the columns of each word."""
        parts = windows(sound, self.SIZE, self.SIDE)
        side, frames = self.SIDE // self.HOP, (self.SIZE - 2 * self.SIDE) // self.HOP
        used = [c for c in dict.fromkeys(ALPHABET + "".join(words)) if c in self.vocab and c != " "]
        columns = [self.vocab[c] for c in used]
        quiet = [self.blank] + ([self.vocab["|"]] if "|" in self.vocab else [])
        out = []
        for start in range(0, len(parts), BATCH):
            given = self.features(list(parts[start : start + BATCH]), sampling_rate=RATE, return_tensors="pt")
            logp = self.net(given["input_values"].to("cuda", torch.float16)).logits.float().log_softmax(-1)
            logp = logp[:, side : side + frames].flatten(0, 1)
            rest = logp.clone()
            rest[:, quiet + columns] = -99
            out.append(torch.cat([logp[:, quiet].amax(1, True), logp[:, columns], rest.amax(1, True)], 1).cpu())
        place = {c: i + 1 for i, c in enumerate(used)}
        return torch.cat(out).numpy()[: len(sound) // self.HOP], [self._columns(word, place) for word in words]

    @staticmethod
    def _columns(word: str, place: dict) -> list[int]:
        """A letter that the model does not know counts without its accent."""
        known = [c if c in place else unicodedata.normalize("NFD", c)[0] for c in word]
        return [place[c] for c in known if c in place] or [len(place) + 1]


class Bounds:
    UNIT, FRAMES, SIDE = 1280, 376, 32  # samples per frame, frames per window, frames shared with each neighbour

    def __init__(self, folder: str):
        """Without the decoder, and without the layers of the encoder that the timing heads do not read."""
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

        whole = AutoModelForSpeechSeq2Seq.from_pretrained(folder, dtype=torch.bfloat16)
        head, encoder = whole.alignment_head, whole.model.encoder
        encoder.layers = encoder.layers[: 1 + max(head.config.word_timestamp_layer, head.config.word_boundary_layer)]
        self.head, self.encoder = head.eval().to("cuda"), encoder.eval().to("cuda")
        processor = AutoProcessor.from_pretrained(folder)
        self.features, self.tokenizer = processor.feature_extractor, processor.alignment_tokenizer
        self.blank = self.tokenizer.convert_tokens_to_ids(processor.word_start_token)

    def hear(self, sound: np.ndarray, words: list[str]) -> tuple[np.ndarray, list[list[int]], np.ndarray]:
        """Log probabilities of each piece that counts, of the best other one and of silence; the columns of each word;
        log probabilities that a word starts, and ends."""
        parts = windows(sound, self.FRAMES * self.UNIT, self.SIDE * self.UNIT)
        inside = slice(self.SIDE, self.FRAMES - self.SIDE)
        ids = [self._ids(word) for word in words]
        used = sorted({i for word in ids for i in word})
        pieces, edges = [], []
        for start in range(0, len(parts), BATCH):
            given = self.features(
                list(parts[start : start + BATCH]), sampling_rate=RATE, return_tensors="pt", return_attention_mask=True
            )
            x, mask = given["input_features"].to("cuda", torch.bfloat16), given["attention_mask"].to("cuda")
            seen = self.head(self.encoder(x, attention_mask=mask, output_hidden_states=True).hidden_states, x, mask)
            logp = seen.word_timestamp_logits[:, inside].float().log_softmax(-1).flatten(0, 1)
            rest = logp.clone()
            rest[:, [*used, self.blank]] = -99
            pieces.append(torch.cat([logp[:, used], rest.amax(1, True), logp[:, [self.blank]]], 1).cpu())
            edge = seen.word_boundary_logits[:, inside.start * 8 : inside.stop * 8].float()
            edges.append(torch.nn.functional.logsigmoid(edge).flatten(0, 1).cpu())
        frames = -(-len(sound) // self.UNIT)
        columns = [[used.index(i) for i in word] or [len(used)] for word in ids]
        return torch.cat(pieces).numpy()[:frames], columns, torch.cat(edges).numpy()[: frames * 8]

    def _ids(self, word: str) -> list[int]:
        ids = self.tokenizer.encode(unicodedata.normalize("NFKC", word).casefold(), add_special_tokens=False)
        return [i for i in ids if i != self.blank]


def level(sound: np.ndarray) -> np.ndarray:
    """How loud the voice is every 10 ms, in dB under its loud parts."""
    total = np.concatenate([[0.0], np.cumsum(sound.astype(np.float64) ** 2)])
    at = np.arange(0, len(sound), RATE // 100)
    power = total[np.minimum(at + 200, len(sound))] - total[np.maximum(at - 200, 0)]
    db = 10 * np.log10(power / 400 + 1e-12)
    return db - np.percentile(db, 95)


def hear(voice: np.ndarray, words: list[str], language: str) -> dict:
    """All that `timing.locate` needs, for one voice (mono, 16 kHz) and the words that were asked."""
    sound = voice / max(1e-6, float(np.abs(voice).max())) * 0.9
    said = [spoken(word, language) for word in words]
    with torch.inference_mode():
        logp, tokens = letters.hear(sound, said)
        pieces, piece_tokens, edges = bounds.hear(sound, said)
    return {
        "letters": logp,
        "tokens": tokens,
        "pieces": pieces,
        "piece_tokens": piece_tokens,
        "bounds": edges,
        "level": level(sound),
    }
