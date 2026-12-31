"""One day's news, cached to disk.

Two sources, both with full article text (the personas need it) and past dates:
- newsapi.ai, limited to large Indian outlets, if NEWSAPI_AI_KEY is set;
- otherwise the Guardian Open Platform, with GUARDIAN_API_KEY.

Each day is saved to cache/, so later runs of that day use the same articles and need
no network. The cache holds full article text and is not committed.

A day is the publication date in India for newsapi.ai, and in UTC for the Guardian.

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
from datetime import date, datetime, timedelta, timezone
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

INDIA_URL = "https://eventregistry.org/api/v1/article/getArticles"
INDIA_SOURCES = ["timesofindia.indiatimes.com", "hindustantimes.com", "indianexpress.com", "thehindu.com", "ndtv.com"]
INDIA_CATEGORIES = {
    "sports": ["news/Sports"],
    "entertainment": ["news/Arts_and_Entertainment"],
    "current_affairs": ["news/Politics", "news/Business", "news/Technology"],
}
IST = timezone(timedelta(hours=5, minutes=30))
# Pages that aren't one news story.
NOT_A_STORY = re.compile(r"horoscope|live updates?|wordle|quiz|lottery|\bhints?\b|photos?:|watch:|box office collection day",
                         re.IGNORECASE)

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


def call(request: urllib.request.Request, key_name: str, retries: int = 4) -> dict:
    for i in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            # Never let the request, which holds the API key, reach a log.
            if exc.code in (401, 403):
                raise SystemExit(f"The news source rejected {key_name}. Check the key.") from None
            if exc.code != 429 and exc.code < 500 or i == retries - 1:
                raise SystemExit(f"News source error {exc.code}") from None
        except (urllib.error.URLError, TimeoutError):
            if i == retries - 1:
                raise SystemExit("Could not reach the news source") from None
        time.sleep(2 ** (i + 1))
    raise AssertionError("unreachable")


def get_json(params: dict) -> dict:
    return call(urllib.request.Request(f"{URL}?{urllib.parse.urlencode(params)}"), "GUARDIAN_API_KEY")["response"]


def post_json(body: dict) -> dict:
    data = call(urllib.request.Request(INDIA_URL, json.dumps(body).encode(), {"Content-Type": "application/json"}),
                "NEWSAPI_AI_KEY")
    if "articles" not in data:
        raise SystemExit(f"newsapi.ai error: {str(data.get('error', data))[:300]}")
    return data["articles"]


def fetch_india(day: str, post=post_json, pages: int = 3) -> list[Article]:
    """Stories from large Indian outlets, spread over the day. Costs up to 9 of the 2,000 free tokens."""
    articles, seen, events = [], set(), set()
    for topic, categories in INDIA_CATEGORIES.items():
        usable = []
        for page in range(1, pages + 1):
            found = post({
                "apiKey": os.environ["NEWSAPI_AI_KEY"], "resultType": "articles", "categoryUri": categories,
                "sourceUri": INDIA_SOURCES, "lang": "eng", "dateStart": day, "dateEnd": day,
                "isDuplicateFilter": "skipDuplicates", "articlesSortBy": "date",
                "articlesPage": page, "articlesCount": 100, "articleBodyLen": -1,
            })
            for r in found["results"]:
                published = datetime.fromisoformat((r.get("dateTimePub") or r["dateTime"]).replace("Z", "+00:00"))
                title, body, event = clean(r["title"]), clean(r["body"]), r.get("eventUri")
                if (published.astimezone(IST).date().isoformat() != day or len(body) < 400
                        or NOT_A_STORY.search(title) or r["uri"] in seen or (event and event in events)):
                    continue  # `event` groups reports of the same story, so each story appears once
                seen.add(r["uri"])
                events.add(event)
                usable.append(Article(r["uri"], title, topic, r["source"]["title"], r["url"], day, body[:MAX_BODY_CHARS]))
            if page >= found.get("pages", 1):
                break
        articles.extend(spread(usable, PER_TOPIC))
    return articles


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
        raise SystemExit("Set NEWSAPI_AI_KEY or GUARDIAN_API_KEY first")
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
    source, fetcher = ("india", fetch_india) if os.environ.get("NEWSAPI_AI_KEY") else ("guardian", fetch)
    path = cache / f"{source}-{day}.json"
    if path.exists():
        return [Article(**a) for a in json.loads(path.read_text(encoding="utf-8"))]
    if day >= datetime.now(IST).date().isoformat():
        raise SystemExit(f"{day} is not over yet, so its news is incomplete")
    articles = fetcher(day, **kwargs)
    if not articles:
        raise SystemExit(f"No articles found for {day}")
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(a) for a in articles], ensure_ascii=False, indent=1), encoding="utf-8")
    return articles


def main() -> None:
    for day in sys.argv[1:]:
        articles = load(day)
        counts = {t: sum(a.topic == t for a in articles) for t in SECTIONS if any(a.topic == t for a in articles)}
        print(f"{day}: {len(articles)} articles {counts}")
        for topic in counts:
            for a in [a for a in articles if a.topic == topic][:3]:
                print(f"   [{topic}] {a.title} ({a.section})")


if __name__ == "__main__":
    main()
