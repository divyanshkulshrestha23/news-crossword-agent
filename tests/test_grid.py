import json
import random
from pathlib import Path

import pytest

from check_puzzle import check
from crossword.grid import Candidate, build, crossings_if_placed

SAMPLE = json.loads((Path(__file__).parents[1] / "sample_puzzle.json").read_text())
WORDS = ("TRAILER WICKET ALBUM BUDGET MEDAL MERGER ACTOR SINGER STRIKER GOAL TARIFF ELECTION SEQUEL "
         "OSCAR CRICKET MINISTER INFLATION DRUMMER TEST INNINGS STREAMING VOTE RATES CHIP ROBOT DERBY "
         "PENALTY COACH NOVEL SITCOM GUITAR BANK STRIKE TREATY").split()
GROUPS = ["headline", "sports", "entertainment", "current_affairs"]
QUOTAS = {"headline": 4, "sports": 2, "entertainment": 1, "current_affairs": 1}


def pool(seed=0):
    rng = random.Random(seed)
    words = WORDS[:]
    rng.shuffle(words)
    return [Candidate(w, GROUPS[i % 4]) for i, w in enumerate(words)]


def as_puzzle(grid):
    """Dress a grid up as a puzzle file, so the official checker can judge it."""
    p = json.loads(json.dumps(SAMPLE))
    p["grid"] = grid.rows()
    p["words"] = [{**SAMPLE["words"][0], "id": i, "direction": w.direction, "row": w.row + 1,
                   "col": w.col + 1, "answer": w.candidate.answer, "clue": "?"} for i, w in grid.numbered()]
    p["plays"] = [{"persona": x, "attempts": [], "gave_up": False, "words_solved": 0}
                  for x in ("sports_fan", "entertainment_fan", "current_affairs_fan")]
    return p


def test_sample_passes_official_checker():
    assert check(SAMPLE) == []


@pytest.mark.parametrize("seed", range(25))
def test_grids_pass_official_checker_and_meet_quotas(seed):
    grid = build(pool(seed), QUOTAS, seed=seed, max_attempts=300)
    assert grid is not None
    assert check(as_puzzle(grid)) == []
    groups = [p.candidate.group for p in grid.placed]
    assert {g: groups.count(g) for g in GROUPS} == QUOTAS


def test_same_seed_gives_same_grid():
    a, b = (build(pool(), QUOTAS, seed=3, max_attempts=100, seconds=60) for _ in range(2))
    assert a == b


def test_impossible_requests_return_none():
    assert build([Candidate("ABC", "headline")], QUOTAS) is None
    no_shared_letters = [Candidate(w, "headline") for w in
                         ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH")]
    assert build(no_shared_letters, {"headline": 8}, max_attempts=20) is None


def test_quotas_must_total_eight():
    with pytest.raises(ValueError):
        build(pool(), {"headline": 7})


def test_words_may_cross_but_not_touch():
    letters = {(2, c): ch for c, ch in enumerate("ALBUM")}
    assert crossings_if_placed(letters, "BUDGET", 2, 2, "down") == 1
    assert crossings_if_placed(letters, "CAT", 3, 0, "across") is None  # directly below
    assert crossings_if_placed(letters, "SOS", 2, 5, "across") is None  # end to end
    assert crossings_if_placed(letters, "CAT", 2, 2, "down") is None  # letter clash


def test_a_word_cannot_lie_on_top_of_another():
    letters = {(r, 0): ch for r, ch in enumerate("STRIKE")}
    assert crossings_if_placed(letters, "STRIKER", 0, 0, "down") is None


def test_one_word_per_story():
    words = [Candidate(c.answer, c.group, 0, f"story{i // 2}") for i, c in enumerate(pool(2))]
    grid = build(words, QUOTAS, seed=2)
    stories = [p.candidate.story for p in grid.placed]
    assert len(set(stories)) == 8
