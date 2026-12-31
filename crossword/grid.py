"""Build a 9x9 crossword from candidate answers. Plain search, no LLM.

`build` picks exactly 8 candidates that satisfy a quota per group (for example
4 "headline" words and 2 "sports" words) and places them so that:
- every word after the first crosses at least one placed word, so all connect;
- no two words touch except where they cross, so no accidental words appear.

It is a randomised greedy search with restarts: each restart shuffles the
candidates, places words at their best-crossing position, and keeps the grid
with the highest score (more crossings, more preferred candidates, and whatever the
caller's `prefer` adds).
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

SIZE = 9
WORDS = 8
MIN_LEN, MAX_LEN = 3, SIZE
ATTEMPTS = 2000  # about 2 seconds; around 1 attempt in 15 succeeds


@dataclass(frozen=True)
class Candidate:
    answer: str
    group: str  # quota group this word counts towards
    quality: float = 0.0  # higher is preferred when several grids are possible
    story: str = ""  # two words from the same story never share a grid


@dataclass(frozen=True)
class Placed:
    candidate: Candidate
    row: int  # 0-based
    col: int
    direction: str  # "across" or "down"

    def cells(self):
        dr, dc = (0, 1) if self.direction == "across" else (1, 0)
        return [(self.row + i * dr, self.col + i * dc) for i in range(len(self.candidate.answer))]


@dataclass(frozen=True)
class Grid:
    placed: tuple[Placed, ...]
    crossings: int

    def rows(self) -> list[str]:
        g = [["#"] * SIZE for _ in range(SIZE)]
        for p in self.placed:
            for (r, c), ch in zip(p.cells(), p.candidate.answer):
                g[r][c] = ch
        return ["".join(row) for row in g]

    def numbered(self) -> list[tuple[str, Placed]]:
        """(id, word) in reading order, e.g. ("1D", ...). Row and col stay 0-based."""
        starts = sorted({(p.row, p.col) for p in self.placed})
        number = {cell: i + 1 for i, cell in enumerate(starts)}
        out = [(f"{number[(p.row, p.col)]}{p.direction[0].upper()}", p) for p in self.placed]
        return sorted(out, key=lambda x: (number[(x[1].row, x[1].col)], x[1].direction))


def usable(answer: str) -> bool:
    return MIN_LEN <= len(answer) <= MAX_LEN and answer.isascii() and answer.isalpha() and answer.isupper()


def crossings_if_placed(letters: dict, answer: str, row: int, col: int, direction: str) -> int | None:
    """How many placed letters the word would cross there, or None if it doesn't fit."""
    dr, dc = (0, 1) if direction == "across" else (1, 0)
    end_r, end_c = row + dr * (len(answer) - 1), col + dc * (len(answer) - 1)
    if row < 0 or col < 0 or end_r >= SIZE or end_c >= SIZE:
        return None
    if (row - dr, col - dc) in letters or (end_r + dr, end_c + dc) in letters:
        return None  # would run into another word
    crossed, previous_crossed = 0, False
    for i, ch in enumerate(answer):
        r, c = row + i * dr, col + i * dc
        there = letters.get((r, c))
        if there is None:
            if (r + dc, c + dr) in letters or (r - dc, c - dr) in letters:
                return None  # would touch a parallel word
            previous_crossed = False
        elif there != ch or previous_crossed:
            # Two filled cells in a row already belong to a word in this direction,
            # so this would lie on top of it (STRIKER over STRIKE).
            return None
        else:
            crossed += 1
            previous_crossed = True
    return crossed


def positions(letters: dict, answer: str):
    """Every legal placement that crosses at least one placed letter: (crossings, row, col, dir)."""
    seen = set()
    for (r, c), ch in letters.items():
        for i, a in enumerate(answer):
            if a != ch:
                continue
            for spot in ((r, c - i, "across"), (r - i, c, "down")):
                if spot in seen:
                    continue
                seen.add(spot)
                n = crossings_if_placed(letters, answer, *spot)
                if n:
                    yield (n, *spot)


def attempt(candidates: list[Candidate], quotas: dict[str, int], rng: random.Random) -> Grid | None:
    left = dict(quotas)
    pool = [c for c in candidates if left.get(c.group, 0) > 0]
    # Shuffled, with a pull towards better clues. How much long words are favoured varies between
    # attempts: long words cross more easily, but too many of them fill the grid before 8 fit.
    length_pull = rng.uniform(-1.5, 1.0)
    pool.sort(key=lambda c: -(length_pull * len(c.answer) / SIZE + 0.3 * c.quality + rng.random()))
    letters: dict = {}
    placed: list[Placed] = []
    crossings = 0

    def put(cand, row, col, direction):
        p = Placed(cand, row, col, direction)
        placed.append(p)
        letters.update(zip(p.cells(), cand.answer))
        left[cand.group] -= 1

    first = pool.pop(0) if pool else None
    if first is None:
        return None
    if rng.random() < 0.5:
        put(first, rng.randrange(SIZE), rng.randrange(SIZE - len(first.answer) + 1), "across")
    else:
        put(first, rng.randrange(SIZE - len(first.answer) + 1), rng.randrange(SIZE), "down")

    progress = True
    while len(placed) < WORDS and progress:
        progress = False
        for cand in list(pool):
            if left[cand.group] <= 0 or any(p.candidate.answer == cand.answer or
                                            (cand.story and p.candidate.story == cand.story) for p in placed):
                pool.remove(cand)
                continue
            spots = list(positions(letters, cand.answer))
            if not spots:
                continue
            best = max(s[0] for s in spots)
            n, row, col, direction = rng.choice([s for s in spots if s[0] == best])
            put(cand, row, col, direction)
            crossings += n
            pool.remove(cand)
            progress = True
            if len(placed) == WORDS:
                break
    return Grid(tuple(placed), crossings) if len(placed) == WORDS else None


def build(candidates: list[Candidate], quotas: dict[str, int], seed: int = 0,
          seconds: float = 15.0, max_attempts: int | None = None, prefer=None) -> Grid | None:
    """The best grid found, or None if no grid meets the quotas."""
    if sum(quotas.values()) != WORDS:
        raise ValueError(f"quotas must add up to {WORDS}, got {quotas}")
    pool = [c for c in candidates if usable(c.answer)]
    for group, need in quotas.items():
        if len({c.answer for c in pool if c.group == group}) < need:
            return None
    rng = random.Random(seed)
    best, best_score = None, float("-inf")
    deadline = time.monotonic() + seconds
    for _ in range(max_attempts or ATTEMPTS):
        grid = attempt(pool, quotas, rng)
        if grid is not None:
            score = sum(p.candidate.quality for p in grid.placed) + (prefer(grid) if prefer else grid.crossings)
            if score > best_score:
                best, best_score = grid, score
        if time.monotonic() > deadline:
            break
    return best
