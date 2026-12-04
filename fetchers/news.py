"""Headline collection and relevance filtering.

Every source here is a feed or a JSON endpoint, never a scraped page:

  * Yahoo Finance news    - via yfinance's JSON endpoint
  * Google News RSS       - the search feed, queried per company
  * Publisher RSS feeds   - listed in params.yaml, so they can be changed
                            without touching code
"""
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import feedparser

from .formatting import _make_news_item, _parse_rss_datetime

# Multi-stock roundups mention a ticker in passing but say nothing about the
# company. They crowd out real coverage, so they are dropped.
_MARKET_ROUNDUP_PHRASES = (
    "stocks to watch",
    "stocks making the biggest moves",
    "movers:",
    "premarket movers",
    "midday movers",
    "after-hours movers",
    "market wrap",
    "market roundup",
    "market snapshot",
    "top gainers",
    "top losers",
    "top decliners",
    "biggest gainers",
    "biggest losers",
    "trending tickers",
    "stocks that defined the week",
    "week in review",
    "here's what wall street",
    "3 stocks",
    "5 stocks",
    "7 stocks",
    "10 stocks",
    "best stocks to buy",
    "stocks to buy now",
)

# Headlines about options premiums, dividend-capture screens and other
# algorithmically generated filler.
_FILLER_PHRASES = (
    "implied volatility",
    "unusual options activity",
    "options traders are betting",
    "here is how to trade",
    "should you buy",
    "is it too late to buy",
    "vs.",
    # Quote and chart pages indexed as news.
    "stock price, news, quote",
    "interactive stock chart",
)

# Imperative "Grab this stock..." — the verb, not the company. Only checked
# for stocks with match_case set, i.e. names that are also ordinary words.
_IMPERATIVE_FOLLOWERS = re.compile(
    r"\s+(this|these|that|those|a|an|the|some|your|my|them|it)\b", re.IGNORECASE
)

_ANALYST_KEYWORDS = (
    "price target", "target price", " pt ", "pt to", "raises target",
    "buy", "sell", "hold", "overweight", "underweight", "outperform",
    "underperform", "neutral", "upgrade", "downgrade", "initiate",
    "reiterate", "maintain", "analyst",
)

_EXCLUDED_SOURCES = {"ad hoc news", "simply wall st.", "insider monkey"}


def _mentions(text: str, label: str, name: str, aliases: list,
              match_case: bool = False) -> bool:
    """True when text names the company as a whole word.

    Whole-word matching stops "grab" matching "grabbing". match_case is for
    companies whose name is also an ordinary word (Grab): then only the
    capitalised spelling counts, so "investors grab bargains" is ignored.
    """
    names = [n for n in ([label, name] + list(aliases or [])) if n]
    flags = 0 if match_case else re.IGNORECASE
    for n in names:
        for m in re.finditer(r"\b" + re.escape(n) + r"\b", text, flags):
            if match_case and m.start() == 0 and _IMPERATIVE_FOLLOWERS.match(text, m.end()):
                continue
            return True
    return False


def _is_about_stock(title: str, label: str, name: str, aliases: list,
                    match_case: bool = False) -> bool:
    """True when the headline is genuinely about this company."""
    if not title:
        return False
    title_lower = title.lower()

    if not _mentions(title, label, name, aliases, match_case):
        return False

    if any(p in title_lower for p in _MARKET_ROUNDUP_PHRASES):
        return False
    if any(p in title_lower for p in _FILLER_PHRASES):
        return False

    # "Nvidia, Apple, Tesla, Amazon: what moved" style list headlines.
    if ":" in title:
        after_colon = title.split(":", 1)[1]
        if after_colon.count(",") >= 2:
            return False
    if title.count(",") >= 3:
        return False

    return True


def _is_recent(dt, max_age_days: int) -> bool:
    if dt is None:
        return False
    if max_age_days <= 0:
        return True
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt >= datetime.now(timezone.utc) - timedelta(days=max_age_days)


def _google_news_feed(query: str):
    url = f"https://news.google.com/rss/search?q={quote(query)}&hl=en-US&gl=US&ceid=US:en"
    return feedparser.parse(url)


def _fetch_google_news(label: str, name: str, aliases: list) -> list:
    queries = [f'"{name or label}" stock']
    queries.append(f'"{label}" shares NASDAQ OR NYSE')
    for alias in (aliases or [])[:2]:
        queries.append(f'"{alias}" earnings OR stock')

    seen, news = set(), []
    for query in queries:
        try:
            feed = _google_news_feed(query)
        except Exception:
            continue
        for entry in feed.entries:
            title = entry.get("title", "")
            key = " ".join(title.lower().split())
            if not title or key in seen:
                continue
            seen.add(key)
            news.append(_make_news_item(
                title,
                entry.get("link", "#"),
                (entry.get("source") or {}).get("title", "Google News"),
                _parse_rss_datetime(entry),
            ))
    return news


def _yahoo_article_fields(item: dict) -> tuple:
    """Normalise a Yahoo news item.

    Yahoo returned flat dicts (title/link/publisher/providerPublishTime) until
    2025 and nested ones under "content" after; both shapes are handled so a
    yfinance upgrade cannot silently empty the news section.
    """
    content = item.get("content") if isinstance(item.get("content"), dict) else None
    if content:
        title = content.get("title", "")
        provider = (content.get("provider") or {}).get("displayName", "Yahoo Finance")
        link = (
            (content.get("canonicalUrl") or {}).get("url")
            or (content.get("clickThroughUrl") or {}).get("url")
            or "#"
        )
        raw_date = content.get("pubDate") or content.get("displayTime") or ""
        dt = None
        if raw_date:
            try:
                dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            except ValueError:
                dt = None
        return title, link, provider, dt

    title = item.get("title", "")
    pub_ts = item.get("providerPublishTime")
    try:
        dt = datetime.fromtimestamp(pub_ts, tz=timezone.utc) if pub_ts else None
    except Exception:
        dt = None
    return title, item.get("link", "#"), item.get("publisher", "Yahoo Finance"), dt


def _fetch_yfinance_news(tk) -> list:
    try:
        raw = getattr(tk, "news", None) or []
        if isinstance(raw, dict):
            raw = list(raw.values())[0] if raw else []
        news = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            title, link, provider, dt = _yahoo_article_fields(item)
            if not title:
                continue
            news.append(_make_news_item(title, link, provider, dt))
        return news
    except Exception:
        return []


def _fetch_rss_filtered(url: str, source_name: str, label: str, name: str, aliases: list,
                        match_case: bool = False) -> list:
    try:
        feed = feedparser.parse(url)
    except Exception:
        return []
    news = []
    for entry in feed.entries:
        title = entry.get("title", "")
        if not title:
            continue
        blob = title + " " + entry.get("summary", "")
        if not _mentions(blob, label, name, aliases, match_case):
            continue
        src = (entry.get("source") or {}).get("title", source_name)
        news.append(_make_news_item(title, entry.get("link", "#"), src, _parse_rss_datetime(entry)))
    return news


def _fetch_press_releases(url: str, source_name: str) -> list:
    """First-party newsroom feed: every item is about the company by definition."""
    if not url:
        return []
    try:
        feed = feedparser.parse(url)
    except Exception:
        return []
    return [
        _make_news_item(e.get("title", ""), e.get("link", "#"), source_name, _parse_rss_datetime(e))
        for e in feed.entries
        if e.get("title")
    ]


def _title_key(item: dict) -> str:
    """Normalised title, minus Google News' trailing " - Publisher" suffix,
    so one story syndicated to several regional editions is kept once."""
    title = item["title"]
    source = item.get("source", "")
    if source and title.endswith(" - " + source):
        title = title[: -len(" - " + source)]
    return " ".join(title.lower().split())


def _deduplicate(news: list) -> list:
    seen, result = set(), []
    for item in news:
        key = _title_key(item)
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


def _is_analyst_story(title: str) -> bool:
    t = title.lower()
    return any(kw in t for kw in _ANALYST_KEYWORDS)


def fetch_all_news(tk, label: str, name: str, aliases: list, max_news: int,
                   max_age_days: int, feeds: list = None, press_rss: str = "",
                   match_case: bool = False) -> tuple:
    """Return (news_items, analyst_story_items)."""
    collected = []
    collected.extend(_fetch_yfinance_news(tk))
    collected.extend(_fetch_google_news(label, name, aliases))
    for feed in (feeds or []):
        collected.extend(_fetch_rss_filtered(
            feed.get("url", ""), feed.get("name", "RSS"), label, name, aliases, match_case,
        ))

    filtered = [
        n for n in collected
        if _is_about_stock(n["title"], label, name, aliases, match_case)
        and _is_recent(n["_dt"], max_age_days)
        and n.get("source", "").lower() not in _EXCLUDED_SOURCES
    ]

    # Press releases bypass the relevance filter but not the age filter.
    press_name = f"{name or label} Newsroom"
    filtered.extend([
        n for n in _fetch_press_releases(press_rss, press_name)
        if _is_recent(n["_dt"], max_age_days)
    ])

    filtered = _deduplicate(filtered)
    filtered.sort(key=lambda n: n["_dt"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    analyst_sources = []
    for n in filtered:
        if _is_analyst_story(n["title"]):
            item = dict(n)
            item.pop("_dt", None)
            analyst_sources.append(item)
        if len(analyst_sources) >= 5:
            break

    news = []
    for n in filtered[:max_news]:
        n.pop("_dt", None)
        news.append(n)

    return news, analyst_sources


def fetch_index_news(queries: list, max_age_days: int = 7, limit: int = 3) -> list:
    seen, news = set(), []
    for query in (queries or []):
        try:
            feed = _google_news_feed(query)
        except Exception:
            continue
        for entry in feed.entries:
            title = entry.get("title", "")
            key = " ".join(title.lower().split())
            if not title or key in seen:
                continue
            dt = _parse_rss_datetime(entry)
            if not _is_recent(dt, max_age_days):
                continue
            seen.add(key)
            news.append(_make_news_item(
                title,
                entry.get("link", "#"),
                (entry.get("source") or {}).get("title", "Google News"),
                dt,
            ))

    news.sort(key=lambda n: n["_dt"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    result = []
    for n in news[:limit]:
        n.pop("_dt", None)
        result.append(n)
    return result
