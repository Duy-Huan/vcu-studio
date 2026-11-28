from pathlib import Path

import httpx
import pytest

from vcu_studio.engines.news_scraper import (
    FeedError,
    HttpxFeedFetcher,
    NewsItem,
    fetch_news,
    is_sensitive,
    manual_item,
    score_item,
)

RSS = (Path(__file__).parents[1] / "fixtures" / "sample_rss.xml").read_text(encoding="utf-8")


class FakeFetcher:
    def __init__(self, mapping: dict[str, str | Exception]) -> None:
        self.mapping = mapping

    def fetch(self, url: str) -> str:
        v = self.mapping[url]
        if isinstance(v, Exception):
            raise v
        return v


def test_is_sensitive() -> None:
    assert is_sensitive("Nam thanh niên Tự Tử vì nợ")
    assert not is_sensitive("Giá vàng tăng")


def test_score_item_prefers_village_themes() -> None:
    gold = NewsItem(title="Giá vàng kỷ lục", summary="", source="s", url="u")
    weather = NewsItem(title="Thời tiết nắng", summary="", source="s", url="u")
    assert score_item(gold) > score_item(weather) >= 0


def test_fetch_filters_dedupes_and_sorts() -> None:
    res = fetch_news(FakeFetcher({"f1": RSS}), feeds={"demo": "f1"})
    titles = [i.title for i in res.items]
    assert "Nam thanh niên tự tử vì nợ nần" not in titles
    assert titles.count("Giá vàng trong nước vượt mốc kỷ lục") == 1
    assert titles[0] in {"Giá vàng trong nước vượt mốc kỷ lục", "AI thay thế nhân viên chăm sóc khách hàng"}
    assert res.items[0].source == "demo" and res.items[0].url.startswith("https://ex.vn")
    assert res.errors == []


def test_fetch_limit_and_errors() -> None:
    res = fetch_news(FakeFetcher({"f1": RSS, "f2": FeedError("boom")}), feeds={"a": "f1", "b": "f2"}, limit=2)
    assert len(res.items) == 2
    assert res.errors == ["b: boom"]


def test_fetch_missing_published_is_none() -> None:
    res = fetch_news(FakeFetcher({"f1": RSS}), feeds={"a": "f1"})
    weather = next(i for i in res.items if "Thời tiết" in i.title)
    gold = next(i for i in res.items if "vàng" in i.title)
    assert weather.published is None and gold.published is not None


def test_manual_item() -> None:
    i = manual_item("giá vàng")
    assert i.title == "giá vàng" and i.source == "manual"


def test_httpx_fetcher() -> None:
    f = HttpxFeedFetcher(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<rss/>")))
    assert f.fetch("http://x") == "<rss/>"
    bad = HttpxFeedFetcher(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(FeedError):
        bad.fetch("http://x")

    def boom(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(FeedError, match="down"):
        HttpxFeedFetcher(transport=httpx.MockTransport(boom)).fetch("http://x")


def test_default_fetcher() -> None:
    from vcu_studio.engines.news_scraper import default_fetcher

    assert isinstance(default_fetcher(), HttpxFeedFetcher)
