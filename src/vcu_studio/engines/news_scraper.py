"""Hot-news hunter for Vietnamese RSS feeds, tuned to village-satire themes."""

from __future__ import annotations

import re
from typing import Protocol
from urllib.parse import urlparse

import feedparser  # type: ignore[import-untyped]
import httpx
from pydantic import BaseModel

# Official / mainstream Vietnamese outlets only (RSS checked 2026-11-28). The channel builds satire on real news.
DEFAULT_FEEDS = {
    "vnexpress": "https://vnexpress.net/rss/tin-moi-nhat.rss",
    "tuoitre": "https://tuoitre.vn/rss/tin-moi-nhat.rss",
    "thanhnien": "https://thanhnien.vn/rss/home.rss",
    "vietnamplus": "https://www.vietnamplus.vn/rss/home.rss",
    "nhandan": "https://nhandan.vn/rss/home.rss",
    "vtv": "https://vtv.vn/rss/trong-nuoc.rss",
}
# Article links accepted as a source (RSS feeds above + outlets without a usable feed, pasted by hand).
OFFICIAL_DOMAINS = (
    "vnexpress.net",
    "tuoitre.vn",
    "thanhnien.vn",
    "vietnamplus.vn",
    "nhandan.vn",
    "vtv.vn",
    "baochinhphu.vn",
    "baoquangnam.vn",
    "qdnd.vn",
    "dantri.com.vn",
    "laodong.vn",
)
THEME_KEYWORDS = {
    "vàng": 3,
    "đất": 3,
    "bất động sản": 3,
    "livestream": 3,
    "xăng": 2,
    "giá": 2,
    "ai": 2,
    "shipper": 2,
    "giao hàng": 2,
    "lương": 2,
    "kpi": 2,
    "sale": 2,
    "nông sản": 2,
    "nông thôn": 2,
    "chữa lành": 2,
    "khởi nghiệp": 2,
    "trà sữa": 1,
    "điện": 1,
}
SENSITIVE_KEYWORDS = (
    "tự tử",
    "giết",
    "khủng bố",
    "tôn giáo",
    "biểu tình",
    "ma túy",
    "chiến tranh",
    "ung thư",
    "đảng viên",
    "thủ tướng",
    "chủ tịch nước",
    "tổng bí thư",
    "hiếp dâm",
)


class FeedError(Exception):
    pass


class NewsItem(BaseModel):
    title: str
    summary: str
    source: str
    url: str
    published: str | None = None
    score: float = 0.0


class NewsResult(BaseModel):
    items: list[NewsItem]
    errors: list[str]


class FeedFetcher(Protocol):
    def fetch(self, url: str) -> str: ...


class HttpxFeedFetcher:
    def __init__(self, transport: httpx.BaseTransport | None = None, timeout: float = 15.0) -> None:
        self._client = httpx.Client(transport=transport, timeout=timeout, follow_redirects=True)

    def fetch(self, url: str) -> str:
        try:
            response = self._client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise FeedError(str(exc)) from exc
        return response.text


def default_fetcher() -> FeedFetcher:
    return HttpxFeedFetcher()


def is_official(url: str) -> bool:
    host = urlparse(url).hostname or ""
    return any(host == d or host.endswith("." + d) for d in OFFICIAL_DOMAINS)


def is_sensitive(text: str) -> bool:
    lowered = text.lower()
    return any(k in lowered for k in SENSITIVE_KEYWORDS)


def score_item(item: NewsItem) -> float:
    text = f"{item.title} {item.summary}".lower()
    return float(sum(w for k, w in THEME_KEYWORDS.items() if re.search(rf"\b{re.escape(k)}\b", text)))


def manual_item(topic: str) -> NewsItem:
    return NewsItem(title=topic, summary="", source="manual", url="", score=10.0)


def fetch_news(fetcher: FeedFetcher, feeds: dict[str, str] | None = None, limit: int = 10) -> NewsResult:
    items: list[NewsItem] = []
    errors: list[str] = []
    seen: set[str] = set()
    for name, url in (feeds or DEFAULT_FEEDS).items():
        try:
            text = fetcher.fetch(url)
        except FeedError as exc:
            errors.append(f"{name}: {exc}")
            continue
        for entry in feedparser.parse(text).entries:
            item = NewsItem(
                title=entry.get("title", "").strip(),
                summary=entry.get("summary", "").strip(),
                source=name,
                url=entry.get("link", ""),
                published=entry.get("published"),
            )
            key = item.title.lower()
            if key in seen or is_sensitive(f"{item.title} {item.summary}"):
                continue
            seen.add(key)
            items.append(item.model_copy(update={"score": score_item(item)}))
    items.sort(key=lambda i: -i.score)
    return NewsResult(items=items[:limit], errors=errors)
