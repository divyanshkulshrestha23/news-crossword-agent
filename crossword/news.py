"""One day's news, cached to disk.

Two sources, both with full article text (the personas need it) and past dates:
- World News API (worldnewsapi.com), limited to large Indian outlets, if WORLD_NEWS_API_KEY is set;
- otherwise the Guardian Open Platform, with GUARDIAN_API_KEY.

Each day is saved to cache/, so later runs of that day use the same articles and need
no network. The cache holds full article text and is not committed.

A day is the publication date each source reports.

News services often file stories under the wrong topic (a politician joining a party under
"sports"), and topics decide what each persona reads in full. So sort_topics() has a model
sort each day's stories once, and the result is cached with the news.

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
from dataclasses import asdict, dataclass, replace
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

INDIA_URL = "https://api.worldnewsapi.com/search-news"
INDIA_SOURCES = ["timesofindia.indiatimes.com", "hindustantimes.com", "indianexpress.com", "thehindu.com",
                 "ndtv.com", "indiatoday.in", "news18.com", "espncricinfo.com"]
INDIA_CATEGORIES = {
    "sports": "sports",
    "entertainment": "entertainment",
    "current_affairs": "politics,business,technology",
}
# Two searches per topic, so that evening stories don't crowd out the morning.
WINDOWS = (("00:00:00", "11:59:59"), ("12:00:00", "23:59:59"))
IST = timezone(timedelta(hours=5, minutes=30))
# Pages that aren't one news story.
NOT_A_STORY = re.compile(r"horoscope|live updates?|wordle|quiz|lottery|\bhints?\b|photos?:|watch:|box office collection day",
                         re.IGNORECASE)

ABOUT_INDIA = re.compile(r"\b(india|indian|indians|bollywood|bcci|ipl|delhi|mumbai|bengaluru|chennai|kolkata|hyderabad"
                         r"|modi|rupee|sensex|crore|lakh)\b", re.IGNORECASE)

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
            if exc.code == 402:
                raise SystemExit("Today's free news points are used up. They reset at midnight UTC (5:30 am IST).") from None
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


def get_india(params: dict) -> dict:
    request = urllib.request.Request(f"{INDIA_URL}?{urllib.parse.urlencode(params)}",
                                     headers={"x-api-key": os.environ["WORLD_NEWS_API_KEY"],
                                              "User-Agent": "news-crossword-agent"})
    return call(request, "WORLD_NEWS_API_KEY")


def same_story(a: str, b: str) -> bool:
    """True if two headlines share at least half of their longer words."""
    x, y = ({w for w in re.findall(r"[a-z]+", t.lower()) if len(w) > 3} for t in (a, b))
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.5


def fetch_india(day: str, get=get_india, pause: float = 1.2) -> list[Article]:
    """Stories from large Indian outlets, spread over the day. Costs 9 of the 50 free points a day."""
    articles: list[Article] = []
    for topic, categories in INDIA_CATEGORIES.items():
        usable: list[Article] = []
        for start, end in WINDOWS:
            found = get({
                "news-sources": ",".join(INDIA_SOURCES), "categories": categories, "language": "en",
                "earliest-publish-date": f"{day} {start}", "latest-publish-date": f"{day} {end}",
                "sort": "publish-time", "sort-direction": "ASC", "number": 50,
            })
            for r in found["news"]:
                title, body = clean(r["title"]), clean(r["text"])
                if ((r["publish_date"] or "")[:10] != day or not title or len(body) < 400 or not r["url"]
                        or NOT_A_STORY.search(title)
                        or any(same_story(title, a.title) for a in articles + usable)):
                    continue
                outlet = urllib.parse.urlparse(r["url"]).netloc.removeprefix("www.")
                usable.append(Article(str(r["id"]), title, topic, outlet, r["url"], day, body[:MAX_BODY_CHARS]))
            time.sleep(pause)  # the free plan allows one call per second
        # Indian outlets also carry a lot of foreign celebrity and sports news. Keep Indian stories first.
        local = [a for a in usable if ABOUT_INDIA.search(a.title + " " + a.body[:600])]
        rest = [a for a in usable if a not in local]
        chosen = spread(local, PER_TOPIC)
        articles.extend(chosen + spread(rest, PER_TOPIC - len(chosen)))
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
        raise SystemExit("Set WORLD_NEWS_API_KEY or GUARDIAN_API_KEY first")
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
    source, fetcher = ("india", fetch_india) if os.environ.get("WORLD_NEWS_API_KEY") else ("guardian", fetch)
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


TOPIC_SCHEMA = {
    "type": "object", "required": ["stories"],
    "properties": {"stories": {"type": "array", "items": {
        "type": "object", "required": ["number", "topic"],
        "properties": {"number": {"type": "integer"}, "topic": {"type": "string", "enum": list(SECTIONS)}}}}},
}


def sort_topics(llm, articles: list[Article]) -> list[Article]:
    """The same articles, each under the topic it is really about."""
    listing = "\n".join(f"[{i}] {a.title} | {a.body[:300]}" for i, a in enumerate(articles))
    reply = llm("sort", f"""Sort each news story into the newspaper section it belongs in, by what it is mainly about:
- sports: cricket, football and other sports, their matches, players and teams
- entertainment: films, television, music and celebrities
- current_affairs: politics, government, business and technology
- other: everything else, such as crime, accidents, weather, health, travel and lifestyle

{listing}""", TOPIC_SCHEMA)
    topics = {s["number"]: s["topic"] for s in reply["stories"]}
    missing = [i for i in range(len(articles)) if topics.get(i) not in SECTIONS]
    if missing:
        raise RuntimeError(f"Stories were not sorted into a topic: {missing}")
    return [replace(a, topic=topics[i]) for i, a in enumerate(articles)]


def load_sorted(llm, day: str, cache: Path = CACHE, **kwargs) -> list[Article]:
    """load(), with topics sorted by the model the first time and read from the cache after that."""
    articles = load(day, cache, **kwargs)
    path = cache / f"topics-{day}.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if set(saved) != {a.id for a in articles}:
        saved = {a.id: a.topic for a in sort_topics(llm, articles)}
        path.write_text(json.dumps(saved, indent=1), encoding="utf-8")
    return [replace(a, topic=saved[a.id]) for a in articles]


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
