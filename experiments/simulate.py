"""Does choosing grids by predicted difficulty help? A free test in a simulated world, with no API calls.

    python -m experiments.simulate 24    # worlds per setting; about 6 minutes

The simulated reader goes through the real player code, with its real rules. Only the model is
fake: it remembers a share of the words it reads, and knows some others from general knowledge.
Each creator trains for 5 rounds, then makes 3 new puzzles. The numbers show whether the learning
works in principle. They are not results on real news.
"""

import contextlib
import io
import random
import re
import statistics
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

from crossword import creator, grid, run
from tests.sim import BODY, SimLLM, articles

READERS = {"an average reader": (0.75, 0.7), "a forgetful reader": (0.6, 0.5), "a very knowledgeable reader": (0.85, 0.9)}
CREATORS = ("untrained", "learns the mix only", "learns the mix and crossings")
build = creator.build


def topic_of(prompt: str) -> str:
    return "sports" if "a sports fan" in prompt else "entertainment" if "an entertainment fan" in prompt else "current_affairs"


class World(SimLLM):
    def __init__(self, seed, remembers, general):
        super().__init__({}, seed, lessons=False)
        self.seed, self.remembers, self.general, self.reads = seed, remembers, general, 0

    def chance(self, *key) -> float:
        return random.Random(f"{self.seed}{key}{self.reads}").random()

    def read(self, prompt):
        self.reads += 1
        words = [w for w in BODY[topic_of(prompt)] if self.chance("read", w) < self.remembers]
        return {"articles": [{"headline": "h", "points": [" ".join(words)]}]}

    def play(self, prompt):
        topic, guesses = topic_of(prompt), []
        for word_id, clue in re.findall(r"^(\d+[AD]): (.*?) \(\d+ letters\)", prompt, re.M):
            answer, group = self.answers[clue]
            p = 0.98 if group == "headline" else max(self.general, 0.9) if group == topic else self.general
            known = self.chance(topic, clue) < p
            guesses.append({"number": word_id, "guess": answer if known else "", "sure": 8 if known else 0})
        return {"guesses": guesses}


def one(job):
    seed, reader, name = job
    grid.ATTEMPTS = 600
    creator.build = build
    if name == "learns the mix only":
        creator.build = lambda *a, prefer=None, **k: build(*a, **k)
    world = World(seed, *READERS[reader])
    with contextlib.redirect_stdout(io.StringIO()), tempfile.TemporaryDirectory() as root:
        state = run.State() if name == "untrained" else run.train(world, load=articles, root=Path(root))
        scores = []
        for i in range(3):
            puzzle, _ = run.make_puzzle(world, state, f"2026-12-{29 + i}", "x", articles, seed=1000 * seed + i)
            scores += [p["words_solved"] for p in puzzle["plays"]]
    return job, statistics.mean(5 <= s <= 6 for s in scores)


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    results = {}
    with Pool() as pool:
        for (_, reader, name), share in pool.imap_unordered(one, [(s, r, c) for r in READERS for c in CREATORS for s in range(n)]):
            results.setdefault((reader, name), []).append(share)
    print("Share of scores on 5 or 6 (95% margin)")
    for (reader, name), v in sorted(results.items()):
        margin = 1.96 * statistics.stdev(v) / len(v) ** 0.5 if len(v) > 1 else 0
        print(f"  {reader:28} {name:30} {statistics.mean(v):.0%} ± {margin:.0%}")
