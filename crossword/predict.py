"""Predict how each persona will do on a grid, from how they did on past ones. Code only.

Every word a persona has met is one observation: what kind of word it was, what share of
its letters were crossed by other words, and whether it was solved. From these the creator
estimates two things:

- how often each kind of word is solved (a headline word, one from an article the persona
  reads, one from an article it doesn't);
- whether crossings matter, and from what share of crossed letters. No rule about this is
  given: a cut is used only if splitting the past words there explains the results clearly better.

With the estimates it can score a grid before anyone plays it: the chance that each persona
solves 5 or 6 words. grid.py builds many grids for the same words, and the best-scoring one is used.
"""

from __future__ import annotations

from collections import Counter
from math import log

from crossword.player import PERSONAS

TARGET = (5, 6)
KINDS = ("headline", "own_article", "other_article")
DECAY = 0.8  # weight of an observation for each round since; clue style keeps changing
PRIOR = 4  # how many words the shared average counts for in one persona's rate
CUTS = (1 / 4, 1 / 3, 2 / 5, 1 / 2)
MIN_EVIDENCE = 2.0  # log-likelihood gain needed before crossings are believed to matter


def kind(persona, group: str) -> str:
    return "headline" if group == "headline" else "own_article" if group == persona.topic else "other_article"


def cells(word: dict) -> list[tuple[int, int]]:
    down = word["direction"] == "down"
    return [(word["row"] + i * down, word["col"] + i * (not down)) for i in range(len(word["answer"]))]


def crossed_shares(words: list[list[tuple[int, int]]]) -> list[float]:
    """For each word, given as its cells, the share of its letters that belong to another word too."""
    used = Counter(c for w in words for c in w)
    return [sum(used[c] > 1 for c in w) / len(w) for w in words]


def observe(number: int, words: list[dict], solved: dict[str, set[str]]) -> list[dict]:
    """One observation per persona and word. solved: persona name -> ids of the words it solved."""
    shares = crossed_shares([cells(w) for w in words])
    return [{"round": number, "persona": p.name, "kind": kind(p, w["group"]), "crossed": round(s, 3),
             "solved": w["id"] in solved[p.name]} for p in PERSONAS for w, s in zip(words, shares)]


class Rates:
    """Solve rates estimated from past observations."""

    def __init__(self, seen: tuple | list):
        now = max((o["round"] for o in seen), default=0)
        self.seen = [(o["persona"], o["kind"], o["crossed"], o["solved"], DECAY ** (now - o["round"])) for o in seen]
        self.cut = self._find_cut()
        self._memo: dict = {}

    def _count(self, k: str, side=None, name=None) -> tuple[float, float]:
        solved = total = 0.0
        for persona, a_kind, crossed, ok, weight in self.seen:
            if a_kind == k and name in (None, persona) and side in (None, self._side(crossed)):
                solved += weight * ok
                total += weight
        return solved, total

    def _side(self, crossed: float) -> str:
        return "many" if self.cut and crossed >= self.cut - 0.001 else "few"

    def _find_cut(self) -> float | None:
        def fit(solved, total):
            p = (solved + 0.5) / (total + 1)
            return solved * log(p) + (total - solved) * log(1 - p)

        best, best_gain = None, MIN_EVIDENCE
        for cut in CUTS:
            self.cut, gain = cut, 0.0
            for k in KINDS:
                gain += fit(*self._count(k, "few")) + fit(*self._count(k, "many")) - fit(*self._count(k))
            if gain > best_gain:
                best, best_gain = cut, gain
        return best

    def kind_rate(self, k: str, side: str | None = None) -> float:
        """All personas together, pulled towards 50% (and one side towards both) when there is little evidence."""
        solved, total = self._count(k)
        average = (solved + 1) / (total + 2)
        if side is None or self.cut is None:
            return average
        solved, total = self._count(k, side)
        return (solved + average) / (total + 1)

    def rate(self, name: str, k: str, crossed: float | None = None) -> float:
        """The chance that one persona solves one word. crossed=None means the grid isn't known yet."""
        side = self._side(crossed) if crossed is not None and self.cut else None
        key = (name, k, side)
        if key not in self._memo:
            solved, total = self._count(k, side, name)
            self._memo[key] = (solved + PRIOR * self.kind_rate(k, side)) / (total + PRIOR)
        return self._memo[key]


def chance_on_target(chances: list[float]) -> float:
    """Probability of solving 5 or 6 words, given the chance of solving each, treated as independent."""
    dist = [1.0]
    for p in chances:
        dist = [(dist[i] if i < len(dist) else 0) * (1 - p) + (dist[i - 1] * p if i else 0)
                for i in range(len(dist) + 1)]
    return sum(dist[TARGET[0]:TARGET[1] + 1])


def mix_chances(rates: Rates, mix: dict) -> dict:
    """persona -> chance of being on target with this mix, before any grid exists."""
    return {p.name: chance_on_target([rates.rate(p.name, kind(p, g)) for g, n in mix.items() for _ in range(n)])
            for p in PERSONAS}


def grid_chances(rates: Rates, words: list[tuple[str, list[tuple[int, int]]]]) -> dict:
    """persona -> chance of being on target with this grid. words: (group, cells)."""
    shares = crossed_shares([c for _, c in words])
    return {p.name: chance_on_target([rates.rate(p.name, kind(p, g), s) for (g, _), s in zip(words, shares)])
            for p in PERSONAS}
