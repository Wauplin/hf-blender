"""When each word is sung, from what `hear.py` heard. numpy only, on the CPU.

The best path of all the words through three clues at once: the letters (50 per second), the starts and ends of words (100 per second)
and the level of the voice. A word that was not sung may be left out, and anything may be sung between two words.
"""

import numpy as np

# Chance that a start is right within 100 ms, fitted on songs whose times are known (a logistic regression on `clues`)
CONFIDENCE = (4.374, 0.253, -0.424, 0.244, 0.188, -0.523, -1.281)
GAP, LETTER, PAUSE, HOLD = range(4)  # the states: between words, a letter, between its letters, before or after them
STAR = 3.0  # what something else than a word costs per frame, under the best letter
BUSY, EMPTY = 1.0, 1.0  # what a voice outside words costs per frame, and a word without voice
QUIET_DB = -30.0  # the level between both
APART = (
    0.05  # per frame between two words of one line: a hum in the intro is not the first word. 0.02 to 0.1 do the same
)


def simple_path(logp: np.ndarray, words: list[list[int]], blank: int) -> list[int]:
    """First frame of each word on the best path that sings them all, from one model alone."""
    frames = len(logp)
    gap = np.maximum(logp[:, blank], np.delete(logp, blank, 1).max(1) - STAR)
    ids, kinds, owner = [], [], []
    for number, tokens in enumerate(words):
        ids += [blank] + [i for token in tokens for i in (token, blank)][:-1]
        kinds += [GAP] + [k for _ in tokens for k in (LETTER, PAUSE)][:-1]
        owner += [number] * (2 * len(tokens))
    ids, kinds, owner = np.array(ids + [blank]), np.array(kinds + [GAP]), np.array(owner + [len(words)])
    states, place = len(ids), np.arange(len(ids))
    letter = kinds == LETTER
    # from a letter to the next without a pause, unless it is the same letter twice
    jump = letter & np.roll(letter, 2) & (ids != np.roll(ids, 2)) & (place >= 2)
    score = np.full(states, -np.inf)
    score[:2] = 0
    back = np.zeros((frames, states), np.int8)
    for t in range(frames):
        if t:
            arcs = np.stack([score, np.roll(score, 1), np.where(jump, np.roll(score, 2), -np.inf)])
            arcs[1, 0] = -np.inf
            back[t] = arcs.argmax(0)
            score = arcs[back[t], place]
        score = score + np.where(kinds == GAP, gap[t], logp[t, ids])
    starts, state = [0] * (len(words) + 1), states - 1 if score[-1] >= score[-2] else states - 2
    for t in range(frames - 1, -1, -1):
        if kinds[state] != GAP:
            starts[owner[state]] = t
        state -= int(back[t, state])
    return starts[: len(words)]


class Graph:
    """The states of all the words, and the arcs into each: (from, type). Types: 0 inside, 1 a word starts, 2 one ends, 3 both."""

    def __init__(self, words: list[list[int]]):
        self.kind, self.token, self.arcs, self.owner = [], [], [], []
        self.gaps, self.first, self.words = [], [], words
        ends: list[int] = []
        for number, tokens in enumerate(words):
            ends = self._word(number, tokens, ends)
        self.ends = ends
        self._gap(len(words), ends)
        most = max(map(len, self.arcs))
        none = len(self.kind)
        self.source = np.array([[a for a, _ in arcs] + [none] * (most - len(arcs)) for arcs in self.arcs]).T
        self.type = np.array([[b for _, b in arcs] + [0] * (most - len(arcs)) for arcs in self.arcs]).T
        self.kind, self.token, self.gaps = np.array(self.kind), np.array(self.token), np.array(self.gaps)

    def _add(self, kind: int, token: int, owner: int, arcs: list[tuple[int, int]]) -> int:
        """A new state, which may last."""
        here = len(self.kind)
        self.kind.append(kind)
        self.token.append(token)
        self.owner.append(owner)
        self.arcs.append([(here, 0), *arcs])
        return here

    def _gap(self, number: int, ends: list[int]) -> int:
        self.gaps.append(self._add(GAP, 0, number, [(end, 2) for end in ends]))
        return self.gaps[-1]

    def _word(self, number: int, tokens: list[int], ends: list[int]) -> list[int]:
        """gap, hold, letter, pause, letter... hold. Returns the states where the word may end: its last letter, or the hold."""
        gap = self._gap(number, ends)
        hold = self._add(HOLD, 0, number, [(gap, 1), *((end, 3) for end in ends)])
        # straight from the word before, but not from a letter to the same letter
        joined = [(end, 3) for end in ends if self.kind[end] == HOLD or self.token[end] != tokens[0]]
        last = self._add(LETTER, tokens[0], number, [(hold, 0), (gap, 1), *joined])
        self.first.append(last)
        for before, token in zip(tokens, tokens[1:]):
            pause = self._add(PAUSE, 0, number, [(last, 0)])
            last = self._add(LETTER, token, number, [(pause, 0)] + ([(last, 0)] if token != before else []))
        return [last, self._add(HOLD, 0, number, [(last, 0)])]


def joint_path(graph: Graph, lines: list[int], logp, bounds, level, skip: float, skip_letter: float) -> list:
    """The best path. Leaving a word out costs `skip`, and `skip_letter` per letter.
    For each word: None, or (first frame, last frame, {number of the letter: frame})."""
    frames, count, states = len(logp), len(graph.words), len(graph.kind)
    quiet = logp[:, 0]
    gap = np.maximum(quiet, logp[:, 1:].max(1) - STAR)
    edge = _halved(bounds, frames)
    active = 1 / (1 + np.exp(-(_halved(level, frames) - QUIET_DB) / 3))
    cost = np.concatenate([[0], np.cumsum([skip + skip_letter * len(tokens) for tokens in graph.words])])
    apart = np.zeros(states)
    apart[graph.gaps[1:-1]] = APART * (np.diff(lines) == 0)
    score = np.full(states + 1, -1e30)  # the last one is nowhere: arcs that do not exist come from there
    score[graph.gaps] = -cost
    bonus = np.stack([np.zeros(frames), edge[:, 0], edge[:, 1], edge.sum(1)], 1)
    back, jump = np.zeros((frames, states), np.int8), np.zeros((frames, count + 1), np.int32)
    letter, is_gap, place, order = graph.kind == LETTER, graph.kind == GAP, np.arange(states), np.arange(count + 1)
    for t in range(frames):
        arcs = score[graph.source] + bonus[t][graph.type]
        back[t] = arcs.argmax(0)
        here = np.where(letter, logp[t][graph.token], quiet[t]) - EMPTY * (1 - active[t])
        new = arcs[back[t], place] + np.where(is_gap, gap[t] - BUSY * active[t] - apart, here)
        free = new[graph.gaps] + cost  # from a gap to a later one: the words between them are left out
        best = np.maximum.accumulate(free)
        jump[t] = np.maximum.accumulate(np.where(free >= best, order, 0))
        new[graph.gaps] = best - cost
        score[:states] = new
    state = max([states - 1, *graph.ends], key=lambda i: score[i] + (bonus[-1][2] if i != states - 1 else 0))
    return _walk(graph, logp, back, jump, state)


def _halved(values: np.ndarray, frames: int) -> np.ndarray:
    """100 per second to 50 per second: the larger of two."""
    short = max(0, 2 * frames - len(values))
    padded = np.pad(values, ((0, short), *[(0, 0)] * (values.ndim - 1)), mode="edge")[: 2 * frames]
    return padded.reshape(frames, 2, *values.shape[1:]).max(1)


def _walk(graph: Graph, logp, back, jump, state: int) -> list:
    """The path from its end to its beginning."""
    out: list = [None] * len(graph.words)
    number = {gap: i for i, gap in enumerate(graph.gaps)}
    for t in range(len(back) - 1, -1, -1):
        if graph.kind[state] == GAP:
            state = graph.gaps[jump[t, number[state]]]
        else:
            word = graph.owner[state]
            _, last, seen = out[word] or (t, t, {})
            if graph.kind[state] == LETTER:
                index, token = (state - graph.first[word]) // 2, graph.token[state]
                if index not in seen or logp[t, token] > logp[seen[index], token]:
                    seen[index] = t
            out[word] = (t, last, seen)
        state = graph.source[back[t, state], state]
    return out


def place_boundaries(bounds: np.ndarray, spans: list[tuple[int, int]], reach=3, penalty=0.02, least=3) -> list:
    """Start and end of each word to 10 ms: the best sum of the scores of `bounds`, in order, at most `reach` from `spans`."""
    if not spans:
        return []
    last = len(bounds)
    scores = np.concatenate([bounds, bounds[-1:]]).astype(np.float64)
    where, back, value = [], [], np.zeros(1)
    for k, anchor in enumerate(time for span in spans for time in span):
        apart = least if k % 2 else 0  # a word lasts, but may follow another at once
        a, b = max(0, anchor - reach), min(last, anchor + reach)
        if where:
            a = max(a, where[-1][0] + apart)
        at = np.arange(min(a, last), max(min(a, last), b) + 1)
        now = scores[at, k % 2] - penalty * np.abs(at - anchor)
        if where:
            best = np.maximum.accumulate(value)
            index = np.maximum.accumulate(np.where(value >= best, np.arange(len(value)), 0))
            near = np.minimum(at - apart - where[-1][0], len(value) - 1)
            now = np.where(near >= 0, now + best[near], -1e9)
            back.append(index[np.maximum(near, 0)])
        where.append(at)
        value = now
    j = int(np.argmax(value))
    path = [int(where[-1][j])]
    for at, step in zip(where[-2::-1], back[::-1]):
        j = int(step[j])
        path.append(int(at[j]))
    path.reverse()
    return list(zip(path[::2], path[1::2]))


def held(starts: list[float], ends: list[float], level: np.ndarray, floor=-32.0, drop=22.0) -> list[float]:
    """A held note goes on after its last letter was heard: a word lasts until the voice stops or the next word starts."""
    out = []
    for i, (start, end) in enumerate(zip(starts, ends)):
        limit = starts[i + 1] if i + 1 < len(starts) else len(level) / 100
        at, first, stop = int(end * 100), int(start * 100), min(int(limit * 100), len(level))
        peak = level[first : max(at, first + 1) + 1].max(initial=-60)
        while at < stop and level[at] > max(floor, peak - drop):
            at += 1
        least = start + 0.03
        out.append(min(max(at / 100, min(end, limit), least), max(limit, least)))
    return out


def lonely(path: list, lines: list[int]) -> None:
    """One or two words found in a line whose others are not there were taken from the neighbours: leaves them out."""
    for line in set(lines):
        mine = [i for i, other in enumerate(lines) if other == line]
        if 0 < sum(path[i] is not None for i in mine) <= len(mine) / 3:
            for i in mine:
                path[i] = None


def locate(heard: dict, lines: list[int]) -> list:
    """For each word None (not sung) or (start, end, chance that the start is right within 100 ms), in seconds.
    `lines`: the line of each word. A first pass sings every word: it shows how well this singer is heard, which sets the price of
    leaving a word out in the second."""
    logp, tokens, bounds, level = (heard[name] for name in ("letters", "tokens", "bounds", "level"))
    if not tokens:
        return []

    def misfit(path):
        return [
            None if p is None else -float(np.mean([logp[t, word[i]] for i, t in p[2].items()]))
            for p, word in zip(path, tokens)
        ]

    graph = Graph(tokens)
    everything = [m for m in misfit(joint_path(graph, lines, logp, bounds, level, 1000.0, 1.5)) if m is not None]
    if not everything:
        return [None] * len(tokens)
    usual = float(np.percentile(everything, 75))
    path = joint_path(graph, lines, logp, bounds, level, 8.0, 1 + usual)
    fits = misfit(path)
    lonely(path, lines)
    found = [i for i, p in enumerate(path) if p is not None]
    placed = place_boundaries(bounds, [(path[i][0] * 2, (path[i][1] + 1) * 2) for i in found])
    ends = held([start / 100 for start, _ in placed], [end / 100 for _, end in placed], level)
    others = [np.array(simple_path(logp, tokens, 0)) * 0.02]
    others.append(np.array(simple_path(heard["pieces"], heard["piece_tokens"], heard["pieces"].shape[1] - 1)) * 0.08)
    out: list = [None] * len(tokens)
    for i, (start, _), end in zip(found, placed, ends):
        edge = float(bounds[max(0, start - 3) : start + 4, 0].max(initial=-9.0))
        far = [float(abs(other[i] - start / 100) > 0.3) for other in others]
        clues = (1.0, fits[i] - usual, fits[i], max(edge, -8.0), far[0], far[1], far[0] * far[1])
        out[i] = (start / 100, end, float(1 / (1 + np.exp(-np.dot(CONFIDENCE, clues)))))
    return out
