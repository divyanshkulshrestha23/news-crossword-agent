"""The creator agent: turns one day's news into a crossword.

What it can change about itself is its State: the *mix* of word types in a puzzle, a
*playbook* of clue-writing lessons, and what it has *seen* of how words get solved, which it
uses to choose between grids. crossword/learn.py updates all three after each round.

Word types ("groups"):
- headline: the answer is in a headline, which every persona sees;
- sports / entertainment / current_affairs: the answer is only in an article's body, so
  only the persona who reads that topic in full should know it.

The model proposes words and clues. Code checks every one against the articles, and
crossword/grid.py builds the grid, because language models are unreliable at both.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from crossword.grid import Candidate, build, usable
from crossword.news import Article
from crossword.predict import Rates, grid_chances

TOPICS = ("sports", "entertainment", "current_affairs")
GROUPS = ("headline", *TOPICS)
ON_TARGET = 10.0  # what one more persona on target is worth when choosing a grid; a word's fun is worth up to 2.5
GOOD = 3  # words the reviewer scores below this for fun are used only if there is no other way
WANTED = {"headline": 16, "sports": 9, "entertainment": 9, "current_affairs": 9}

WRITE_SCHEMA = {
    "type": "object", "required": ["words"],
    "properties": {"words": {"type": "array", "items": {
        "type": "object", "required": ["answer", "clue", "article"],
        "properties": {"answer": {"type": "string"}, "clue": {"type": "string"},
                       "article": {"type": "integer"}}}}},
}
REVIEW_SCHEMA = {
    "type": "object", "required": ["reviews"],
    "properties": {"reviews": {"type": "array", "items": {
        "type": "object", "required": ["number", "true", "clear", "whole", "fun"],
        "properties": {"number": {"type": "integer"}, "true": {"type": "boolean"},
                       "clear": {"type": "boolean"}, "whole": {"type": "boolean"},
                       "fun": {"type": "integer", "minimum": 1, "maximum": 5}}}}},
}


@dataclass(frozen=True)
class State:
    """Everything the creator has learned. The starting state is an even split and no lessons."""

    mix: dict = field(default_factory=lambda: {g: 2 for g in GROUPS})
    playbook: tuple = ()  # ({"id", "lesson", "evidence", "added_round"}, ...)
    seen: tuple = ()  # one observation per persona and word played, see predict.py

    def to_json(self) -> dict:
        return {**asdict(self), "playbook": list(self.playbook), "seen": list(self.seen)}

    @classmethod
    def from_json(cls, d: dict) -> "State":
        return cls(mix=d["mix"], playbook=tuple(d["playbook"]), seen=tuple(d["seen"]))


@dataclass(frozen=True)
class Word:
    answer: str
    clue: str
    group: str
    article: Article
    fun: int = 3


def has_word(text: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE) is not None


def gives_away(clue: str, answer: str) -> bool:
    """True if the clue contains the answer or an obvious form of it (WINNER in 'won by the winners')."""
    if answer.lower() in re.sub(r"[^a-z]", "", clue.lower()):
        return True
    stem = answer.lower()[:max(4, len(answer) - 2)]
    return any(t.startswith(stem) or (len(t) >= 4 and answer.lower().startswith(t))
               for t in re.findall(r"[a-z]+", clue.lower()))


def problem(answer: str, clue: str, group: str, article: Article | None, articles: list[Article]) -> str | None:
    """Why a proposed word can't be used, or None. This is what keeps clues tied to the real news."""
    if not usable(answer):
        return "not a single word of 3 to 9 letters"
    if article is None:
        return "no such article"
    if not clue.strip() or gives_away(clue, answer):
        return "clue is empty or gives the answer away"
    if group == "headline":
        return None if has_word(article.title, answer) else "answer is not in the headline"
    if article.topic != group:
        return "article is from another topic"
    if not has_word(article.body, answer):
        return "answer is not in the article"
    if any(has_word(a.title, answer) for a in articles):
        return "answer is in a headline, so everyone could know it"
    return None


def today(day: str) -> str:
    """Models tend to treat dates after their training as the future, and use out-of-date job titles."""
    return (f"Today is {day}. The stories below are today's real news, even where they differ from what you know. "
            "Trust them for who holds which job, what has been released and what has happened.")


def write(llm, state: State, group: str, articles: list[Article], avoid: set[str]) -> list[Word]:
    if group == "headline":
        shown = list(enumerate(articles))
        listing = "\n".join(f"[{i}] ({a.topic}) {a.title} | {a.body[:600]}" for i, a in shown)
        rule = ("Each answer must be a word that appears in the headline you cite, and the clue must be "
                "answerable by someone who saw only that headline. The text after | is there so that you get "
                "the facts right. Spread the words over all the topics.")
    else:
        shown = [(i, a) for i, a in enumerate(articles) if a.topic == group]
        listing = "\n\n".join(f"[{i}] {a.title}\n{a.body}" for i, a in shown)
        rule = ("Each answer must be a word that appears in the article you cite but in none of its "
                "headlines, so only somebody who read the article would know it.")
    lessons = "\n".join(f"- {p['lesson']}" for p in state.playbook) or "- (none yet)"
    prompt = f"""You write a daily news crossword that people play for fun on their phones.
Propose {WANTED[group]} words with clues from the news below. {today(articles[0].published_date)}

Rules:
- {rule}
- Answers are single English words or names of 3 to 9 letters, A-Z only. Mix short and long ones.
- The answer should be what the story is about: a person, team, place, title, company or the key thing
  that happened. Never an incidental word that merely appears in the text.
- The answer must stand on its own. Never use a piece of a name that nobody says alone, such as YORK
  for New York.
- The player sees only the clue and the date, not the story. Say enough to know who or what it is about:
  which team, event, film or company, and men's or women's where both exist. Never "the match", "the
  film" or "his team" without saying which.
- Take each answer from a different story, and prefer stories that many people in India,
  where the players live, would talk about.
- One clue per answer, under 20 words, about this specific news. Never use the answer or a form of it.
- Skip stories about death, violence or abuse: this is a game.
- Do not use these answers: {', '.join(sorted(avoid)) or '(none)'}

Lessons from how past puzzles were played:
{lessons}

News (cite the number in brackets as "article"):
{listing}"""
    out, seen = [], set(avoid)
    by_number = dict(shown)
    for w in llm("write", prompt, WRITE_SCHEMA)["words"]:
        answer = str(w["answer"]).strip().upper()
        clue = " ".join(str(w["clue"]).split())
        article = by_number.get(w["article"])
        if answer in seen or problem(answer, clue, group, article, articles):
            continue
        seen.add(answer)
        out.append(Word(answer, clue, group, article))
    return out


def review(llm, words: list[Word]) -> list[Word]:
    """Check every clue against its full story, drop wrong or vague ones, and score the rest for fun. This never sees how anyone played."""
    if not words:
        return []
    stories = list({w.article.id: w.article for w in words}.values())
    number = {a.id: i for i, a in enumerate(stories)}
    texts = "\n\n".join(f"STORY {i}: {a.title}\n{a.body}" for i, a in enumerate(stories))
    listing = "\n".join(f"{i}. {w.clue} -> {w.answer} (story {number[w.article.id]})" for i, w in enumerate(words))
    prompt = f"""You are the strict editor of a news crossword. {today(stories[0].published_date)}
Players see only the clue and the date. For each clue, compare it with its story and decide:
- true: is every detail in the clue supported by the story, including job titles, teams and numbers?
- clear: does the clue alone, without the story, make sense and say who or what it is about, well enough
  to point to this one answer? False if it is vague ("the match", "his team"), leaves out that it is
  women's sport, or is clumsy or ungrammatical.
- whole: does the answer stand on its own? False if it is a piece of a name that nobody says alone.
- fun (1 to 5): would a casual player in India enjoy it? 5 is a specific, vivid or witty clue to something
  people there talk about. 1 is dull, an answer that is only incidental to the story, or a person or
  brand most people in India have never heard of.

Clues:
{listing}

{texts}"""
    verdicts = {r["number"]: r for r in llm("review", prompt, REVIEW_SCHEMA)["reviews"]}
    out = []
    for i, w in enumerate(words):
        v = verdicts.get(i)
        if v and v["true"] and v["clear"] and v["whole"]:
            out.append(Word(w.answer, w.clue, w.group, w.article, max(1, min(5, v["fun"]))))
    return out


def create(llm, state: State, articles: list[Article], seed: int = 0, tries: int = 4) -> tuple[list[str], list[dict]]:
    """(grid rows, words in puzzle-file format plus a private "group" key)."""
    rates = Rates(state.seen)

    def prefer(grid) -> float:
        return ON_TARGET * sum(grid_chances(rates, [(p.candidate.group, p.cells()) for p in grid.placed]).values())

    if not state.seen:
        prefer = None  # nothing learned yet: take the most tightly crossed grid
    pool: list[Word] = []
    for attempt in range(tries):
        avoid = {w.answer for w in pool}
        fresh = []
        for group in GROUPS:
            if state.mix[group]:
                written = write(llm, state, group, articles, avoid)
                avoid |= {w.answer for w in written}
                fresh.extend(written)
        pool.extend(review(llm, fresh))
        for words in ([w for w in pool if w.fun >= GOOD], pool):
            grid = build([Candidate(w.answer, w.group, w.fun / 2, w.article.id) for w in words],
                         state.mix, seed=seed + attempt, prefer=prefer)
            if grid:
                break
        if grid:
            break
    else:
        counts = {g: sum(w.group == g for w in pool) for g in GROUPS}
        raise RuntimeError(f"No grid after {tries} tries. Usable words: {counts}, needed: {state.mix}")
    by_answer = {w.answer: w for w in pool}
    words = []
    for word_id, p in grid.numbered():
        w = by_answer[p.candidate.answer]
        words.append({
            "id": word_id, "direction": p.direction, "row": p.row + 1, "col": p.col + 1,
            "answer": w.answer, "clue": w.clue, "topic": w.article.topic,
            "source": {"title": w.article.title, "url": w.article.url, "published_date": w.article.published_date},
            "group": w.group,
        })
    return grid.rows(), words
