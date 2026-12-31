import pytest

from crossword import news

DAY = "2026-12-22"


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    monkeypatch.delenv("WORLD_NEWS_API_KEY", raising=False)


def result(i, **changes):
    return {"id": f"a{i}", "webTitle": f"Title &amp; {i}", "sectionId": "sport", "type": "article",
            "webUrl": f"https://www.theguardian.com/a{i}", "webPublicationDate": f"{DAY}T10:00:00Z",
            "fields": {"bodyText": "word " * 200}, **changes}


def test_parse_keeps_only_full_articles_from_that_day():
    results = [result(1), result(2, webPublicationDate="2026-12-23T00:01:00Z"),
               result(3, type="liveblog"), result(4, fields={"bodyText": "short"})]
    got = news.parse(results, "sports", DAY)
    assert [a.id for a in got] == ["a1"]
    assert got[0].title == "Title & 1" and got[0].published_date == DAY


def test_load_fetches_once_then_uses_the_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("GUARDIAN_API_KEY", "secret-key")
    calls = []

    def get(params):
        calls.append(params)
        return {"results": [result(params.get("section", "india"), sectionId="world")]}

    first = news.load(DAY, cache=tmp_path, get=get, pause=0)
    assert len(calls) == len(news.SECTIONS) + 1 == len(first)
    assert news.load(DAY, cache=tmp_path, get=get, pause=0) == first
    assert len(calls) == len(news.SECTIONS) + 1
    assert "secret-key" not in (tmp_path / f"guardian-{DAY}.json").read_text()


def test_unfinished_day_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="not over yet"):
        news.load("2999-01-01", cache=tmp_path)


def test_spread_covers_the_whole_day():
    assert news.spread(list(range(10)), 5) == [0, 2, 4, 6, 8]
    assert news.spread([1, 2], 5) == [1, 2]


def test_india_and_cricket_come_first_but_do_not_fill_a_topic(monkeypatch):
    monkeypatch.setenv("GUARDIAN_API_KEY", "k")
    cricket = [result(f"cricket{i}") for i in range(30)]

    def get(params):
        if "tag" in params:
            return {"results": cricket}
        return {"results": cricket + [result(f"other{i}") for i in range(30)] if "sport" in params["section"] else []}

    ids = [a.id for a in news.fetch(DAY, get=get, pause=0)]
    assert len(ids) == len(set(ids)) == news.PER_TOPIC
    assert sum("cricket" in i for i in ids) == news.PER_TOPIC // 2 and "cricket" in ids[0]


def indian(number, title, when=f"{DAY} 08:00:00", text="word " * 200):
    return {"id": number, "title": title, "publish_date": when, "text": text,
            "url": f"https://www.thehindu.com/{number}"}


def test_indian_source_keeps_one_real_story_each_from_that_day(tmp_path, monkeypatch):
    monkeypatch.setenv("WORLD_NEWS_API_KEY", "secret-key")
    calls = []

    def get(params):
        calls.append(params)
        return {"news": [
            indian(1, "Smriti Mandhana hits century against Australia"),
            indian(2, "Century for Smriti Mandhana sinks Australia"),  # the same story
            indian(3, "Isro launches weather satellite", when="2026-12-23 00:10:00"),
            indian(4, "Horoscope today: what the stars say"),
            indian(5, "Metro line opens", text="short"),
            indian(6, "New trailer released for spy film"),
        ]}

    got = news.load(DAY, cache=tmp_path, get=get, pause=0)
    assert [a.id for a in got] == ["1", "6"]  # and nothing repeated in later searches
    assert got[0].topic == "sports" and got[0].section == "thehindu.com"
    assert len(calls) == 6 and calls[0]["earliest-publish-date"] == f"{DAY} 00:00:00"
    assert len(news.INDIA_SOURCES) <= 10  # the API's limit
    assert "secret-key" not in (tmp_path / f"india-{DAY}.json").read_text()


def test_indian_stories_are_kept_first(monkeypatch):
    names = "alpha bravo charlie delta echoes foxtrot golfer hotels juliet kilos limas mikes november oscar papas quebec".split()
    found = {"news": [indian(i, f"{n} premiere") for i, n in enumerate(names)]
             + [indian(99, "Mumbai festival opens")]}
    monkeypatch.setattr(news, "same_story", lambda a, b: a == b)
    got = news.fetch_india(DAY, get=lambda params: found, pause=0)
    assert len(got) == news.PER_TOPIC + 2 and got[0].id == "99"


def test_topics_are_sorted_once_and_cached(tmp_path, monkeypatch):
    monkeypatch.setenv("WORLD_NEWS_API_KEY", "k")
    found = {"news": [indian(1, "Former minister joins rival party"), indian(2, "Bowler explains hamstring injury")]}
    calls = []

    def llm(purpose, prompt, schema):
        calls.append(prompt)
        return {"stories": [{"number": 0, "topic": "current_affairs"}, {"number": 1, "topic": "sports"}]}

    for _ in range(2):
        got = news.load_sorted(llm, DAY, cache=tmp_path, get=lambda params: found, pause=0)
        assert [a.topic for a in got] == ["current_affairs", "sports"]
    assert len(calls) == 1
    with pytest.raises(RuntimeError, match="not sorted"):
        news.sort_topics(lambda *a: {"stories": []}, got)
