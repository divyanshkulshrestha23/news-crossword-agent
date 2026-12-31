import pytest

from crossword import news

DAY = "2026-12-22"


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
        return {"results": [result(params["section"])]}

    first = news.load(DAY, cache=tmp_path, get=get, pause=0)
    assert len(calls) == len(news.SECTIONS) == len(first)
    assert news.load(DAY, cache=tmp_path, get=get, pause=0) == first
    assert len(calls) == len(news.SECTIONS)
    assert "secret-key" not in (tmp_path / f"news-{DAY}.json").read_text()


def test_unfinished_day_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="not over yet"):
        news.load("2999-01-01", cache=tmp_path)


def test_spread_covers_the_whole_day():
    assert news.spread(list(range(10)), 5) == [0, 2, 4, 6, 8]
    assert news.spread([1, 2], 5) == [1, 2]
