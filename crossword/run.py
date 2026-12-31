"""Train the creator, then run it on unseen days.

    python -m crossword.run train    # 5 rounds, one per day of news, improving after each
    python -m crossword.run final    # trained creator on 3 unseen days, against the untrained one

Writes:
    runs/train/round-N.json      each puzzle and how it was played
    runs/creator-state.json      what the creator learned (mix, playbook, what it has seen)
    IMPROVEMENT_LOG.md / runs/improvement-log.json
    puzzles/final-N.json         the 3 puzzles to submit
    runs/comparison.json         trained creator vs untrained creator on the same days
"""

from __future__ import annotations

import argparse
import json
from functools import partial
from pathlib import Path

from check_puzzle import check
from crossword import news, player
from crossword.creator import GROUPS, State, create
from crossword.learn import TARGET, improve

ROOT = Path(__file__).resolve().parents[1]
TRAIN_DAYS = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-26", "2026-12-27"]
FINAL_DAYS = ["2026-12-30", "2026-12-31", "2027-01-01"]  # up to the day before submitting


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def make_puzzle(llm, state: State, day: str, puzzle_id: str, load, seed: int = 0):
    """Create, check and play one puzzle. Returns (puzzle file, words with their group)."""
    articles = load(day)
    print(f"\n{day}: " + ", ".join(f"{sum(a.topic == t for a in articles)} {t}" for t in news.SECTIONS))
    grid, words = create(llm, state, articles, seed=seed)
    plays = player.play_all(llm, words, articles)
    puzzle = {"puzzle_id": puzzle_id, "news_date": day, "grid": grid,
              "words": [{k: v for k, v in w.items() if k != "group"} for w in words], "plays": plays}
    errors = check(puzzle)
    if errors:
        raise RuntimeError(f"{puzzle_id} fails check_puzzle.py: {errors}")
    return puzzle, words


def show(puzzle: dict) -> None:
    print(f"\n{puzzle['puzzle_id']} ({puzzle['news_date']})")
    print("\n".join("  " + " ".join(row.replace("#", ".")) for row in puzzle["grid"]))
    for w in puzzle["words"]:
        print(f"  {w['id']:>3} {w['clue']} -> {w['answer']}  [{w['topic']}: {w['source']['title'][:60]}]")
    for p in puzzle["plays"]:
        print(f"  {p['persona']}: {p['words_solved']}/8" + (" (gave up)" if p["gave_up"] else ""))
        print("      " + ", ".join(f"{a['word']} {a['guess'] or '-'}" for a in p["attempts"]))


def log_markdown(entries: list[dict]) -> str:
    names = [p.name for p in player.PERSONAS]
    out = ["# Improvement log", "", "Written by `crossword/run.py`. Target: every persona solves 5 or 6 of 8 words.", "",
           "| Round | News | " + " | ".join(names) + " | On target | Mix used (headline / sports / ent. / affairs) |",
           "|---|---|" + "---|" * len(names) + "---|---|"]
    for e in entries:
        out.append(f"| {e['round']} | {e['news_date']} | " + " | ".join(
            f"{e['solved'][n]}{' (gave up)' if n in e['gave_up'] else ''}" for n in names)
            + f" | {e['on_target']} of 3 | {' / '.join(str(e['mix_used'][g]) for g in GROUPS)} |")
    for e in entries:
        c = e["playbook"]
        out += ["", f"## After round {e['round']}", "", f"**Diagnosis:** {c['diagnosis']}", "", "**What changed:**", ""]
        before, after = ("/".join(str(e[k][g]) for g in GROUPS) for k in ("mix_used", "mix_next"))
        out.append(f"- Mix {before} to {after}" if before != after else f"- Mix kept at {before}")
        x = e["crossings"]
        out.append(f"- Crossings: words a reader hadn't read about are solved {x['many']['other_article']:.0%} of the time when at "
                   f"least {x['cut']:.0%} of their letters are crossed, {x['few']['other_article']:.0%} otherwise. Used to choose the next grid"
                   if x else "- Crossings: no clear effect found yet")
        out += [f"- Added {a['id']}: {a['lesson']} (evidence: {', '.join(a['evidence'])})" for a in c["added"]]
        out += [f"- Removed {r['id']}: {r['reason']}" for r in c["removed"]]
        out += [f"- Rejected by code ({r['why']}): {r['lesson']}" for r in c["rejected"]]
    prints = sorted({e["player_fingerprint"] for e in entries})
    out += ["", f"Player fingerprint: `{'`, `'.join(prints)}` ({'unchanged in every round' if len(prints) == 1 else 'CHANGED'})", ""]
    return "\n".join(out)


def train(llm, load=news.load, days=TRAIN_DAYS, root: Path = ROOT) -> State:
    state, entries = State(), []
    for number, day in enumerate(days, 1):
        puzzle, words = make_puzzle(llm, state, day, f"train-{number}", load, seed=number)
        show(puzzle)
        state, entry = improve(llm, state, number, words, puzzle["plays"], entries)
        entries.append({**entry, "news_date": day, "player_fingerprint": player.fingerprint()})
        print(f"  learned: mix {entry['mix_used']} -> {entry['mix_next']}")
        for a in entry["playbook"]["added"]:
            print(f"  learned: {a['lesson']}")
        # Saved after every round, so a crash never loses finished rounds.
        save(root / "runs" / "train" / f"round-{number}.json", puzzle)
        save(root / "runs" / "creator-state.json", state.to_json())
        save(root / "runs" / "improvement-log.json", entries)
        (root / "IMPROVEMENT_LOG.md").write_text(log_markdown(entries), encoding="utf-8")
    return state


def summary(puzzles: list[dict]) -> dict:
    scores = [p["words_solved"] for x in puzzles for p in x["plays"]]
    return {
        "solved": {x["news_date"]: {p["persona"]: p["words_solved"] for p in x["plays"]} for x in puzzles},
        "on_target": sum(TARGET[0] <= s <= TARGET[1] for s in scores),
        "out_of": len(scores),
        "average_distance_from_target": round(
            sum(max(TARGET[0] - s, 0, s - TARGET[1]) for s in scores) / len(scores), 2),
    }


def final(llm, load=news.load, days=FINAL_DAYS, root: Path = ROOT) -> dict:
    trained = State.from_json(json.loads((root / "runs" / "creator-state.json").read_text(encoding="utf-8")))
    results = {}
    for name, state in (("trained", trained), ("untrained", State())):
        puzzles = []
        for i, day in enumerate(days, 1):
            is_final = name == "trained"
            puzzle, _ = make_puzzle(llm, state, day, f"final-{i}" if is_final else f"untrained-{i}", load, seed=100 + i)
            save(root / ("puzzles" if is_final else "runs/untrained") / f"{puzzle['puzzle_id']}.json", puzzle)
            show(puzzle)
            puzzles.append(puzzle)
        results[name] = summary(puzzles)
        print(f"\n{name}: {results[name]['on_target']} of {results[name]['out_of']} persona scores on target")
    save(root / "runs" / "comparison.json", results)
    return results


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("stage", choices=["train", "final"])
    p.add_argument("--days", nargs="+", help="news dates, YYYY-MM-DD (defaults: see TRAIN_DAYS and FINAL_DAYS)")
    args = p.parse_args()

    from crossword.llm import Gemini

    llm = Gemini()
    load = partial(news.load_sorted, llm)
    if args.stage == "train":
        train(llm, load=load, days=args.days or TRAIN_DAYS)
    else:
        final(llm, load=load, days=args.days or FINAL_DAYS)
    print("\ntokens used:", dict(llm.usage))


if __name__ == "__main__":
    main()
