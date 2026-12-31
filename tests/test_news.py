import pytest

from crossword import news

DAY = "2026-12-22"


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    monkeypatch.delenv("NEWSAPI_AI_KEY", raising=False)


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


def indian(uri, title="India win", when=f"{DAY}T08:00:00Z", event=None, body="word " * 200):
    return {"uri": uri, "title": title, "dateTime": when, "dateTimePub": when, "eventUri": event, "body": body,
            "url": f"https://example.com/{uri}", "source": {"title": "The Hindu", "uri": "thehindu.com"}}


def test_indian_source_keeps_one_story_per_event_from_that_day_in_india(tmp_path, monkeypatch):
    monkeypatch.setenv("NEWSAPI_AI_KEY", "secret-key")
    bodies = []

    def post(body):
        bodies.append(body)
        return {"results": [
            indian("a", event="e1"), indian("b", event="e1"),  # the same story twice
            indian("c", when=f"{DAY}T19:00:00Z"),  # already the 23rd in India
            indian("d", title="Horoscope today"), indian("e", body="short"), indian("f"),
        ]}

    got = news.load(DAY, cache=tmp_path, post=post)
    assert [a.id for a in got] == ["a", "f"]  # and nothing repeated under the other topics
    assert got[0].topic == "sports" and got[0].section == "The Hindu"
    assert len(bodies) == 3 and bodies[0]["dateStart"] == bodies[0]["dateEnd"] == DAY
    assert "secret-key" not in (tmp_path / f"india-{DAY}.json").read_text()
