"""How the creator improves itself, using only how the personas played.

Two updates after every round, with no human step:

1. The mix (code, no model). Count how often each persona solves headline words, words from
   its own topic and words from other topics. Then choose the mix of 8 words that gives
   the best chance of every persona solving 5 or 6. Older rounds count for less, because the
   clue style has changed since.
2. The playbook (model). A reflection step sees each clue with every persona's guesses, and may
   add up to 2 clue-writing lessons and remove ones that are not working. Code rejects a
   lesson that cites no real word from the round, or that names an answer (which would be
   memorising one day's news, not learning).
"""

from __future__ import annotations

import itertools
import re
from dataclasses import replace

from crossword.creator import GROUPS, TOPICS, State, today
from crossword.grid import WORDS
from crossword.player import PERSONAS

TARGET = (5, 6)
DECAY = 0.6  # weight of the past each time a new round arrives
PRIOR = 4  # how many words the shared average counts for
MIN_GAIN = 0.15  # change the mix only for this much more expected personas on target (out of 3)
KINDS = ("headline", "own_article", "other_article")
MAX_LESSONS = 6
MAX_NEW = 2

REFLECT_SCHEMA = {
    "type": "object", "required": ["diagnosis", "add", "remove"],
    "properties": {
        "diagnosis": {"type": "string"},
        "add": {"type": "array", "items": {
            "type": "object", "required": ["lesson", "word_ids"],
            "properties": {"lesson": {"type": "string"},
                           "word_ids": {"type": "array", "items": {"type": "string"}}}}},
        "remove": {"type": "array", "items": {
            "type": "object", "required": ["id", "reason"],
            "properties": {"id": {"type": "string"}, "reason": {"type": "string"}}}},
    },
}


def kind(persona, group: str) -> str:
    return "headline" if group == "headline" else "own_article" if group == persona.topic else "other_article"


def solved_ids(play: dict, words: list[dict]) -> set[str]:
    answers = {w["id"]: w["answer"] for w in words}
    return {a["word"] for a in play["attempts"] if a["guess"] == answers[a["word"]]}


def update_rates(rates: dict, words: list[dict], plays: list[dict]) -> dict:
    """persona -> kind -> [solved, seen], with older rounds decayed."""
    by_name = {p["persona"]: p for p in plays}
    out = {}
    for persona in PERSONAS:
        old = rates.get(persona.name, {})
        counts = {k: [x * DECAY for x in old.get(k, (0, 0))] for k in KINDS}
        solved = solved_ids(by_name[persona.name], words)
        for w in words:
            c = counts[kind(persona, w["group"])]
            c[0] += w["id"] in solved
            c[1] += 1
        out[persona.name] = {k: [round(x, 3) for x in v] for k, v in counts.items()}
    return out


def solve_rate(rates: dict, name: str, k: str) -> float:
    """How often a persona solves this kind of word. With little evidence of its own, a persona's
    rate is pulled towards the average of all personas, and that average towards 50%."""
    solved, seen = (sum(r[k][i] for r in rates.values()) for i in (0, 1))
    average = (solved + 1) / (seen + 2)
    own_solved, own_seen = rates[name][k]
    return (own_solved + PRIOR * average) / (own_seen + PRIOR)


def chance_on_target(rates: dict, mix: dict) -> dict:
    """persona -> probability of solving 5 or 6 words, treating words as independent."""
    out = {}
    for persona in PERSONAS:
        dist = [1.0]
        for group in GROUPS:
            p = solve_rate(rates, persona.name, kind(persona, group))
            for _ in range(mix[group]):
                dist = [(dist[i] if i < len(dist) else 0) * (1 - p) + (dist[i - 1] * p if i else 0)
                        for i in range(len(dist) + 1)]
        out[persona.name] = sum(dist[TARGET[0]:TARGET[1] + 1])
    return out


def best_mix(rates: dict, current: dict) -> dict:
    """The mix with the best total chance, or the current one if the gain would be too small to
    tell from luck. Every topic keeps at least one word, so each fan has something of their own.
    Ties go to the more even mix."""
    options = []
    for own in itertools.product(range(1, 4), repeat=len(TOPICS)):
        headline = WORDS - sum(own)
        if headline >= 0:
            mix = {"headline": headline, **dict(zip(TOPICS, own))}
            total = sum(chance_on_target(rates, mix).values())
            options.append((round(total, 9), -(max(own) - min(own)), tuple(mix.values()), mix))
    best = max(options)
    now = sum(chance_on_target(rates, current).values())
    return best[3] if best[0] - now >= MIN_GAIN else dict(current)


def report(words: list[dict], plays: list[dict]) -> str:
    lines = []
    for w in words:
        where = "in a headline" if w["group"] == "headline" else f"only in a {w['group']} article"
        lines.append(f"{w['id']} {w['answer']} ({where}). Clue: {w['clue']}")
        for p in plays:
            guesses = [a["guess"] or "(no idea)" for a in p["attempts"] if a["word"] == w["id"]]
            lines.append(f"    {p['persona']}: {', '.join(guesses) if guesses else 'never tried it'}")
    for p in plays:
        lines.append(f"{p['persona']} solved {p['words_solved']} of {WORDS}" + (" and gave up" if p["gave_up"] else ""))
    return "\n".join(lines)


def reflect(llm, state: State, number: int, words: list[dict], plays: list[dict], history: list[dict]):
    """(new playbook, what changed)."""
    past = "\n".join(f"round {h['round']}: {h['solved']}" for h in history) or "(this is the first round)"
    current = "\n".join(f"{p['id']} (since round {p['added_round']}): {p['lesson']}" for p in state.playbook) or "(empty)"
    day = words[0].get("source", {}).get("published_date", "the day of this news")
    result = llm("reflect", f"""You improve a news crossword writer by studying how three readers played its puzzle.
{today(day)}
Each reader should solve 5 or 6 of the 8 words. Fewer is too hard, more is too easy.
The sports, entertainment and current affairs fans read full articles on their own topic and only
headlines on the rest. The number of words per topic is adjusted separately: you only change HOW clues are written.

This round:
{report(words, plays)}

Scores in earlier rounds:
{past}

Current lessons ({len(state.playbook)} of at most {MAX_LESSONS}; when it is full, a new lesson needs a weaker one removed):
{current}

Look for causes: clues that needed a detail nobody remembers, clues that fit several answers, or clues that were
too obvious. Compare solved clues with missed ones. Then:
- add at most {MAX_NEW} lessons, each one instruction for writing clues or choosing words on ANY day's news, with the
  ids of the words that show it. Never mention this puzzle's answers, people or stories. Add nothing if the evidence is weak.
- remove a lesson if it is too narrow to help on other days, repeats another, or if later rounds show it did not help or it pushes scores away from 5 or 6.
Give the diagnosis in one or two sentences.""", REFLECT_SCHEMA)

    ids = {w["id"] for w in words}
    known = {p["id"] for p in state.playbook}
    removed = [r for r in result["remove"] if r["id"] in known]
    gone = {r["id"] for r in removed}
    playbook = [p for p in state.playbook if p["id"] not in gone]
    added, rejected = [], []
    for i, a in enumerate(result["add"][:MAX_NEW], 1):
        lesson = " ".join(a["lesson"].split())
        evidence = [x for x in a["word_ids"] if x in ids]
        if not evidence:
            rejected.append({"lesson": lesson, "why": "cites no word from this round"})
        elif any(re.search(rf"\b{w['answer']}\b", lesson, re.IGNORECASE) for w in words):
            rejected.append({"lesson": lesson, "why": "names an answer from this puzzle"})
        elif len(playbook) >= MAX_LESSONS:
            rejected.append({"lesson": lesson, "why": "playbook is full"})
        else:
            item = {"id": f"L{number}.{i}", "lesson": lesson, "evidence": evidence, "added_round": number}
            playbook.append(item)
            added.append(item)
    return tuple(playbook), {"diagnosis": result["diagnosis"], "added": added, "removed": removed, "rejected": rejected}


def improve(llm, state: State, number: int, words: list[dict], plays: list[dict], history: list[dict]):
    """(new state, log entry)."""
    rates = update_rates(state.rates, words, plays)
    mix = best_mix(rates, state.mix)
    playbook, changes = reflect(llm, state, number, words, plays, history)
    entry = {
        "round": number,
        "solved": {p["persona"]: p["words_solved"] for p in plays},
        "gave_up": [p["persona"] for p in plays if p["gave_up"]],
        "on_target": sum(TARGET[0] <= p["words_solved"] <= TARGET[1] for p in plays),
        "mix_used": state.mix,
        "mix_next": mix,
        "solve_rates": {n: {k: round(solve_rate(rates, n, k), 2) for k in KINDS} for n in rates},
        "expected_chance_on_target": {n: round(c, 2) for n, c in chance_on_target(rates, mix).items()},
        "playbook": changes,
    }
    return replace(state, mix=mix, playbook=playbook, rates=rates), entry
