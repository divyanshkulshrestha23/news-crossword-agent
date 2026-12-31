"""The player agent: three fixed personas who solve a puzzle from the day's news.

It never changes and keeps nothing between puzzles. For each puzzle a persona:
1. reads the full articles on its own topic once, *before* seeing the puzzle, and
   keeps short notes. It plays from the notes, so it can forget, like a person;
2. sees every headline of the day;
3. picks a clue, guesses, and is told only right or wrong. Letters from solved
   words show up in the words that cross them.

Rules enforced by code, not by the prompt: the give-up limit, and that a word can be
tried a second time only if new crossing letters have appeared since the first try.
The answers never appear in a prompt.
"""

from __future__ import annotations

import hashlib
import inspect
import sys
from dataclasses import dataclass

from crossword.news import Article

MAX_TRIES = 2


@dataclass(frozen=True)
class Persona:
    name: str
    topic: str
    limit: int
    about: str


PERSONAS = (
    Persona("sports_fan", "sports", 3, "a sports fan who follows cricket, football and other sports"),
    Persona("entertainment_fan", "entertainment", 4, "an entertainment fan who follows films, music and celebrities"),
    Persona("current_affairs_fan", "current_affairs", 6,
            "a current affairs fan who follows politics, business and technology"),
)

NOTES_SCHEMA = {
    "type": "object", "required": ["notes"],
    "properties": {"notes": {"type": "array", "items": {"type": "string"}}},
}
MOVE_SCHEMA = {
    "type": "object", "required": ["word", "guess"],
    "properties": {"word": {"type": "string"}, "guess": {"type": "string"}},
}


def read(llm, persona: Persona, articles: list[Article]) -> list[str]:
    mine = [a for a in articles if a.topic == persona.topic]
    if not mine:
        return []
    text = "\n\n".join(f"HEADLINE: {a.title}\n{a.body}" for a in mine)
    prompt = f"""You are {persona.about}. You have just read today's articles on your subject.
Write down what a keen reader would remember an hour later: for each article, two or three short
points with the names, places, numbers and turning points that stood out. Do not copy sentences.

{text}"""
    return [str(n) for n in llm("read", prompt, NOTES_SCHEMA)["notes"]]


def pattern(word: dict, letters: dict) -> str:
    dr, dc = (0, 1) if word["direction"] == "across" else (1, 0)
    return "".join(letters.get((word["row"] + i * dr, word["col"] + i * dc), "_")
                   for i in range(len(word["answer"])))


def play(llm, persona: Persona, words: list[dict], articles: list[Article]) -> dict:
    notes = read(llm, persona, articles)
    headlines = "\n".join(f"- {a.title}" for a in articles) or "(none)"
    remembered = "\n".join(f"- {n}" for n in notes) or "(nothing)"
    by_id = {w["id"]: w for w in words}
    letters: dict = {}
    solved: set[str] = set()
    tries: dict[str, list[str]] = {w["id"]: [] for w in words}  # pattern shown at each try
    wrong: dict[str, list[str]] = {w["id"]: [] for w in words}
    attempts, streak = [], 0

    while streak < persona.limit:
        choices = [w for w in words if w["id"] not in solved and len(tries[w["id"]]) < MAX_TRIES
                   and pattern(w, letters) not in tries[w["id"]]]
        if not choices:
            break
        clues = "\n".join(
            f"{w['id']}: {w['clue']} ({len(w['answer'])} letters) {pattern(w, letters)}"
            + (f" [already wrong: {', '.join(wrong[w['id']])}]" if wrong[w["id"]] else "")
            for w in choices)
        move = llm("play", f"""You are {persona.about}, doing today's news crossword on your phone.

Headlines you saw today:
{headlines}

What you remember from the articles you read in full:
{remembered}

Clues you can still try (underscores are unknown letters):
{clues}

Pick the ONE clue you are most sure about and answer it. The guess must be a single word of exactly
the right length and must match the letters shown. Use only the headlines, what you remember and what
someone like you would know. If you have no real idea for any clue, pick one and leave the guess empty.""",
                   MOVE_SCHEMA)
        word = by_id.get(str(move.get("word", "")).strip().upper())
        if word not in choices:
            word = choices[0]
            move = {"guess": ""}
        guess = "".join(ch for ch in str(move.get("guess", "")).upper() if "A" <= ch <= "Z")
        shown = pattern(word, letters)
        if len(guess) != len(shown) or any(s not in ("_", g) for s, g in zip(shown, guess)):
            guess = ""  # it would not fit in the boxes
        tries[word["id"]].append(shown)
        attempts.append({"word": word["id"], "guess": guess})
        if guess == word["answer"]:
            solved.add(word["id"])
            streak = 0
            dr, dc = (0, 1) if word["direction"] == "across" else (1, 0)
            for i, ch in enumerate(word["answer"]):
                letters[(word["row"] + i * dr, word["col"] + i * dc)] = ch
        else:
            streak += 1
            if guess:
                wrong[word["id"]].append(guess)
    return {"persona": persona.name, "attempts": attempts, "gave_up": streak >= persona.limit,
            "words_solved": len(solved)}


def play_all(llm, words: list[dict], articles: list[Article]) -> list[dict]:
    return [play(llm, p, words, articles) for p in PERSONAS]


def fingerprint() -> str:
    """Hash of this file and the player's model settings, logged every round to show it never changed."""
    from crossword.llm import SETTINGS

    source = inspect.getsource(sys.modules[__name__]) + repr([SETTINGS["read"], SETTINGS["play"]])
    return hashlib.sha256(source.encode()).hexdigest()[:12]
