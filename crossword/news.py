"""One day's news from the Guardian Open Platform, cached to disk.

Needs GUARDIAN_API_KEY (free developer key). Each day is saved to
cache/news-YYYY-MM-DD.json, so later runs of that day use the same articles and
need no network. The cache holds full article text and is not committed.

A day means the Guardian's publication date in UTC.

Usage: python -m crossword.news 2026-12-22 2026-12-23
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

URL = "https://content.guardianapis.com/search"
CACHE = Path(__file__).resolve().parents[1] / "cache"

# The brief's persona topics, as Guardian sections. World and UK news belong to
# no persona's full-reading list, so everybody sees only their headlines.
SECTIONS = {
    "sports": ["sport", "football"],
    "entertainment": ["film", "music", "culture", "tv-and-radio"],
    "current_affairs": ["politics", "business", "technology"],
    "other": ["world", "uk-news", "us-news", "science", "environment"],
}
# Stories that players in India are likelier to enjoy. They are kept first when a topic is full.
PRIORITY_TAGS = "world/india|sport/cricket"
PER_TOPIC = 15
MAX_BODY_CHARS = 3500


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    topic: str
    section: str
    url: str
    published_date: str
    body: str


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def get_json(params: dict, retries: int = 4) -> dict:
    request = f"{URL}?{urllib.parse.urlencode(params)}"
    for i in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)["response"]
        except urllib.error.HTTPError as exc:
            # Never let the request URL, which holds the API key, reach a log.
            if exc.code in (401, 403):
                raise SystemExit("The Guardian rejected GUARDIAN_API_KEY. Check the key.") from None
            if exc.code != 429 and exc.code < 500 or i == retries - 1:
                raise SystemExit(f"Guardian API error {exc.code}") from None
        except (urllib.error.URLError, TimeoutError):
            if i == retries - 1:
                raise SystemExit("Could not reach the Guardian API") from None
        time.sleep(2 ** (i + 1))
    raise AssertionError("unreachable")


def parse(results: list[dict], topic: str, day: str) -> list[Article]:
    out = []
    for r in results:
        body = clean(r.get("fields", {}).get("bodyText", ""))
        # Only articles really published that day, with enough text to write a clue from.
        if r["webPublicationDate"][:10] != day or r.get("type") != "article" or len(body) < 400:
            continue
        out.append(Article(r["id"], clean(r["webTitle"]), topic, r["sectionId"], r["webUrl"],
                           day, body[:MAX_BODY_CHARS]))
    return out


def fetch(day: str, get=get_json, pause: float = 1.1) -> list[Article]:
    key = os.environ.get("GUARDIAN_API_KEY")
    if not key:
        raise SystemExit("Set GUARDIAN_API_KEY first (free key: open-platform.theguardian.com/access)")
    common = {"api-key": key, "from-date": day, "to-date": day, "type": "article",
              "show-fields": "bodyText", "page-size": 200, "order-by": "oldest"}
    topic_of = {section: topic for topic, sections in SECTIONS.items() for section in sections}

    results = get({**common, "tag": PRIORITY_TAGS})["results"]
    priority = [a for r in results for a in parse([r], topic_of.get(r["sectionId"], "other"), day)]
    articles, seen = [], {a.id for a in priority}
    for topic, sections in SECTIONS.items():
        time.sleep(pause)  # the developer key allows one call per second
        response = get({**common, "section": "|".join(sections)})
        rest = [a for a in parse(response["results"], topic, day) if a.id not in seen]
        first = spread([a for a in priority if a.topic == topic], PER_TOPIC // 2)
        articles.extend(first + spread(rest, PER_TOPIC - len(first)))
    return articles


def spread(items: list, n: int) -> list:
    """n items spaced evenly through the list, so the whole day is covered."""
    if len(items) <= n:
        return items
    return [items[i * len(items) // n] for i in range(n)]


def load(day: str, cache: Path = CACHE, **kwargs) -> list[Article]:
    date.fromisoformat(day)
    path = cache / f"news-{day}.json"
    if path.exists():
        return [Article(**a) for a in json.loads(path.read_text(encoding="utf-8"))]
    if day >= date.today().isoformat():
        raise SystemExit(f"{day} is not over yet, so its news is incomplete")
    articles = fetch(day, **kwargs)
    if not articles:
        raise SystemExit(f"No articles found for {day}")
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(a) for a in articles], ensure_ascii=False, indent=1), encoding="utf-8")
    return articles


def main() -> None:
    for day in sys.argv[1:]:
        articles = load(day)
        counts = {t: sum(a.topic == t for a in articles) for t in SECTIONS}
        print(f"{day}: {len(articles)} articles {counts}")
        for topic in SECTIONS:
            for a in [a for a in articles if a.topic == topic][:3]:
                print(f"   [{topic}] {a.title}")


if __name__ == "__main__":
    main()
