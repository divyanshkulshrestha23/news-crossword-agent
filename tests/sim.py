"""A simulated world for tests: made-up news, and a fake `llm` with known behaviour."""

import random
import re

from crossword.news import Article

HEAD = ("TRAILER WICKET ALBUM BUDGET MEDAL MERGER ACTOR SINGER STRIKER TARIFF ELECTION SEQUEL OSCAR CRICKET "
        "MINISTER DRUMMER INNINGS STREAMER ROBOT PENALTY COACH NOVEL SITCOM GUITAR").split()
BODY = {
    "sports": "KEEPER STUMPS TROPHY RELAY SPRINT DEFENDER CORNER UMPIRE LEAGUE TENNIS ROWER PITCH".split(),
    "entertainment": "SCRIPT DIRECTOR CHORUS TENOR STUDIO CAMEO PIANO TICKET OPERA SONATA ACTRESS DIVA".split(),
    "current_affairs": "SENATE TREATY INTEREST SERVER LENDER TRADER PATENT RETAIL CABINET EDITOR LEDGER NOTE".split(),
}


def articles(day):
    out = []
    for i, word in enumerate(HEAD):
        topic = list(BODY)[i % 3]
        extra = BODY[topic][(i // 3) % 12]
        more = BODY[topic][(i // 3 + 6) % 12]
        out.append(Article(f"{day}-{i}", f"Story about {word.title()} number {i}", topic, topic,
                           f"https://example.com/{day}/{i}", day, f"A detail on {extra.lower()} and {more.lower()}."))
    return out


class SimLLM:
    """solve[(persona topic, kind)] is the chance that a persona knows a word."""

    def __init__(self, solve, seed=0, lessons=True):
        self.solve, self.rng, self.lessons = solve, random.Random(seed), lessons
        self.prompts = []
        self.answers = {}  # clue -> (answer, group)

    def __call__(self, purpose, prompt, schema):
        self.prompts.append((purpose, prompt))
        return getattr(self, purpose)(prompt)

    def write(self, prompt):
        words = []
        for number, topic_or_title, rest in re.findall(r"^\[(\d+)\] (\(\w+\) .*|.*)\n?(A detail.*)?", prompt, re.M):
            if rest:
                topic = next(t for t, ws in BODY.items() if any(w.lower() in rest for w in ws))
                found = [w for w in BODY[topic] if re.search(rf"\b{w.lower()}\b", rest)]
                group = topic
            else:
                found = [w for w in HEAD if re.search(rf"\b{w}\b", topic_or_title, re.I)]
                group = "headline"
            for w in found:
                clue = f"Puzzler {sum(map(ord, w)) * 7 + len(w)}-{w[::-1].lower()}"
                self.answers[clue] = (w, group)
                words.append({"answer": w, "clue": clue, "article": int(number)})
        self.rng.shuffle(words)
        return {"words": words}

    def review(self, prompt):
        n = len(re.findall(r"^\d+\. ", prompt, re.M))
        return {"reviews": [{"number": i, "true": True, "clear": True, "whole": True, "fun": 3} for i in range(n)]}

    def read(self, prompt):
        return {"articles": [{"headline": "h", "points": [" ".join(HEAD + sum(BODY.values(), []))]}]}

    def play(self, prompt):
        topic = "sports" if "a sports fan" in prompt else "entertainment" if "an entertainment fan" in prompt else "current_affairs"
        guesses = []
        for word_id, clue in re.findall(r"^(\d+[AD]): (.*?) \(\d+ letters\)", prompt, re.M):
            answer, group = self.answers[clue]
            kind = "headline" if group == "headline" else "own_article" if group == topic else "other_article"
            # Knowing a word is decided once per persona and clue, as for a real reader.
            known = random.Random(f"{topic}{clue}{len(self.answers)}").random() < self.solve[kind]
            guesses.append({"number": word_id, "guess": answer if known else "", "sure": 8 if known else 0})
        return {"guesses": guesses}

    def reflect(self, prompt):
        first = re.search(r"^(\d+[AD]) ", prompt, re.M).group(1)
        add = [{"lesson": "Name the person's role in the clue", "word_ids": [first]}] if self.lessons else []
        return {"diagnosis": "Some clues were vague.", "add": add, "remove": []}
