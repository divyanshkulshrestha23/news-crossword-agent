"""The player agent: three fixed personas who solve a puzzle from the day's news.

It never changes and keeps nothing between puzzles. For each puzzle a persona:
1. reads the full articles on its own topic once, *before* seeing the puzzle, and
   keeps short notes. It plays from the notes, so it can forget, like a person;
2. sees every headline of the day;
3. looks through every open clue, writes the answer it is surest of, and is told only right or
   wrong. Letters from solved words show up in the words that cross them.

Rules enforced by code, not by the prompt:
- the give-up limit;
- at most two wrong guesses per word, and a new try only after new crossing letters;
- a persona knows what it read. The model behind it knows far more than a sports fan or a film
  fan does, so a word that is in none of the headlines or the persona's own notes can only be
  worked out from crossings, once a third of its letters are showing. This looks at the guess,
  never at the answer, so right and wrong guesses are treated alike.
A guess that doesn't fit the boxes is never written, as a person counting squares would notice.
If no guess fits, that is a miss. The answers never appear in a prompt.

Replay a saved puzzle to see what each persona remembered and said (uses the cached news):
    python -m crossword.player runs/train/round-1.json
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import sys
from dataclasses import dataclass

from crossword.news import Article, load_sorted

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
    "type": "object", "required": ["articles"],
    "properties": {"articles": {"type": "array", "items": {
        "type": "object", "required": ["headline", "points"],
        "properties": {"headline": {"type": "string"},
                       "points": {"type": "array", "items": {"type": "string"}}}}}},
}


def guess_schema(ids: list[str]) -> dict:
    """The reply format for one turn. Only the numbers of open clues are allowed."""
    return {
        "type": "object", "required": ["guesses"],
        "properties": {"guesses": {"type": "array", "items": {
            "type": "object", "required": ["number", "guess", "sure"],
            "properties": {"number": {"type": "string", "enum": ids}, "guess": {"type": "string"},
                           "sure": {"type": "integer", "minimum": 0, "maximum": 10}}}}},
    }


def clue_number(text: str) -> str:
    """"2D" from "2D", "2d" or "2D: Pop superstar ..."; "" if there is none."""
    m = re.match(r"\s*(\d+)\s*([AD])", str(text).upper())
    return m.group(1) + m.group(2) if m else ""


def read(llm, persona: Persona, articles: list[Article]) -> list[str]:
    mine = [a for a in articles if a.topic == persona.topic]
    if not mine:
        return []
    text = "\n\n".join(f"HEADLINE: {a.title}\n{a.body}" for a in mine)
    prompt = f"""You are {persona.about}. You have just read today's articles on your subject.
Write down what a keen reader would remember an hour later: for every article, two or three short
points with the people, teams, places, titles and turning points that stood out. Do not copy sentences.

{text}"""
    return [str(p) for a in llm("read", prompt, NOTES_SCHEMA)["articles"] for p in a["points"][:3]]


def pattern(word: dict, letters: dict) -> str:
    dr, dc = (0, 1) if word["direction"] == "across" else (1, 0)
    return "".join(letters.get((word["row"] + i * dr, word["col"] + i * dc), "_")
                   for i in range(len(word["answer"])))


def fit(said: str, shown: str) -> str:
    """The guess as it would be written in the boxes, or "" if it can't be. When a full name is
    given ("Virat Kohli"), the part that fits the boxes is used."""
    parts = [re.sub(r"[^A-Z]", "", p) for p in said.upper().split()]
    for guess in ["".join(parts), *reversed(parts)]:
        if len(guess) == len(shown) and all(s in ("_", g) for s, g in zip(shown, guess)):
            return guess
    return ""


def can_know(guess: str, shown: str, seen: set[str]) -> bool:
    """True if the persona read this word today, or enough letters are showing to work it out."""
    return guess in seen or 3 * sum(c != "_" for c in shown) >= len(shown)


def play(llm, persona: Persona, words: list[dict], articles: list[Article], trace=lambda line: None) -> dict:
    notes = read(llm, persona, articles)
    for n in notes:
        trace(f"  remembers: {n}")
    headlines = "\n".join(f"- {a.title}" for a in articles) or "(none)"
    remembered = "\n".join(f"- {n}" for n in notes) or "(nothing)"
    seen = set(re.findall(r"[A-Z]+", f"{headlines} {remembered}".upper()))
    by_id = {w["id"]: w for w in words}
    letters: dict = {}
    solved: set[str] = set()
    tries: dict[str, list[str]] = {w["id"]: [] for w in words}  # letters showing at each try or blank
    wrong: dict[str, list[str]] = {w["id"]: [] for w in words}
    attempts, streak = [], 0

    while streak < persona.limit:
        choices = [w for w in words if w["id"] not in solved and len(wrong[w["id"]]) < MAX_TRIES
                   and pattern(w, letters) not in tries[w["id"]]]
        if not choices:
            break
        clues = "\n".join(
            f"{w['id']}: {w['clue']} ({len(w['answer'])} letters) {pattern(w, letters)}"
            + (f" [already wrong: {', '.join(wrong[w['id']])}]" if wrong[w["id"]] else "")
            for w in choices)
        prompt = f"""You are {persona.about}, doing today's news crossword on your phone.

Headlines you saw today:
{headlines}

What you remember from the articles you read in full:
{remembered}

Clues you can still try (underscores are unknown letters):
{clues}

Go through every clue above. For each one, give its number (like {choices[0]['id']}), your best guess and how sure you are, from 0 to 10.
A guess must be a single word of exactly the right length that matches the letters shown. For a person,
give only the name that fits, usually the surname. Use only the headlines, what you remember and what
someone like you would know. Leave a guess empty only if you have no idea for that clue."""
        options = []
        replies = llm("play", prompt, guess_schema([w["id"] for w in choices]))["guesses"]
        if replies and not any(clue_number(g["number"]) in by_id for g in replies):
            # Stop rather than score a persona 0 for replies we could not read.
            raise RuntimeError(f"No clue numbers in the player's reply: {replies[:2]}")
        for g in replies:
            word, said = by_id.get(clue_number(g["number"])), str(g["guess"]).strip()
            if word not in choices:
                continue
            if not said:
                trace(f"  {word['id']}: no guess")
                continue
            shown = pattern(word, letters)
            guess = fit(said, shown)
            known = can_know(guess, shown, seen)
            trace(f"  {word['id']} {shown}: thinks {said!r}, {g['sure']}/10"
                  + (", does not fit" if not guess else "" if known else ", but never read about it"))
            if guess and known and guess not in wrong[word["id"]]:
                options.append((g["sure"], word, guess))
        # The surest guess is written. With nothing to write, the first open clue counts as a miss.
        _, word, guess = max(options, key=lambda o: o[0], default=(0, choices[0], ""))
        shown = pattern(word, letters)
        trace(f"  -> {word['id']} {guess or '(no idea)'} {'RIGHT' if guess == word['answer'] else 'miss'}")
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


def main() -> None:
    from crossword.llm import Gemini

    with open(sys.argv[1], encoding="utf-8") as f:
        puzzle = json.load(f)
    llm = Gemini()
    articles = load_sorted(llm, puzzle["news_date"])
    for w in puzzle["words"]:
        print(f"{w['id']:>3} {w['clue']} -> {w['answer']}")
    for persona in PERSONAS:
        print(f"\n{persona.name}")
        result = play(llm, persona, puzzle["words"], articles, trace=print)
        print(f"  solved {result['words_solved']}/8" + (" (gave up)" if result["gave_up"] else ""))
    print("\ntokens used:", dict(llm.usage))


if __name__ == "__main__":
    main()
