import yfinance as yf

from .analysts import (
    fetch_next_earnings,
    fetch_price_targets,
    fetch_rating_changes,
    fetch_recommendation_summary,
)
from .formatting import _fmt_large, _fmt_price, _fmt_ratio, _pct_diff
from .news import fetch_all_news
from .price import _compute_price_comparisons, _price_context_html
from .sec_edgar import fetch_sec_filings, filings_url, resolve_cik


def fetch_stock_data(stock: dict, settings: dict, feeds: list, tz) -> dict:
    ticker = stock["ticker"]
    label = stock.get("label") or ticker
    name = stock.get("name", "")
    aliases = stock.get("aliases", [])

    result = {
        "label": label, "ticker": ticker, "name": name,
        "exchange": stock.get("exchange", ""),
        "current_price": "N/A", "price_context": "",
        "price_comparisons": [],
        "week52_high": "N/A", "week52_low": "N/A",
        "price_vs_high": "N/A", "price_vs_low": "N/A",
        "market_cap": "N/A", "pe_ratio": "N/A", "forward_pe": "N/A", "eps": "N/A",
        "next_earnings": "",
        "price_targets": {},
        "recommendation": {},
        "rating_changes": [],
        "analyst_sources": [],
        "news": [],
        "filings": [],
        "filings_url": "https://www.sec.gov/edgar/searchedgar/companysearch",
    }

    try:
        tk = yf.Ticker(ticker)

        current = None
        try:
            info = tk.info or {}
            current = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
            high52, low52 = info.get("fiftyTwoWeekHigh"), info.get("fiftyTwoWeekLow")
            result["current_price"] = _fmt_price(current)
            result["week52_high"] = _fmt_price(high52)
            result["week52_low"] = _fmt_price(low52)
            result["market_cap"] = _fmt_large(info.get("marketCap"))
            result["pe_ratio"] = _fmt_ratio(info.get("trailingPE"))
            result["forward_pe"] = _fmt_ratio(info.get("forwardPE"))
            result["eps"] = _fmt_price(info.get("trailingEps"))
            if not result["name"]:
                result["name"] = info.get("longName") or info.get("shortName") or ""
            if current is not None:
                result["price_vs_high"] = _pct_diff(current, high52, "52W High")
                result["price_vs_low"] = _pct_diff(current, low52, "52W Low")
        except Exception as e:
            print(f"    Warning: quote lookup failed for {ticker}: {e}")

        try:
            comparisons = _compute_price_comparisons(tk, result["current_price"], tz)
            result["price_comparisons"] = comparisons
            result["price_context"] = _price_context_html(result["current_price"], comparisons)
        except Exception as e:
            print(f"    Warning: price history failed for {ticker}: {e}")

        result["price_targets"] = fetch_price_targets(tk, current)
        result["recommendation"] = fetch_recommendation_summary(tk)
        result["rating_changes"] = fetch_rating_changes(tk, limit=settings.get("max_rating_changes", 6))
        result["next_earnings"] = fetch_next_earnings(tk)

        result["news"], result["analyst_sources"] = fetch_all_news(
            tk,
            label=label,
            name=result["name"],
            aliases=aliases,
            max_news=settings.get("max_news_per_stock", 6),
            max_age_days=settings.get("max_news_age_days", 60),
            feeds=feeds,
            press_rss=stock.get("press_rss", ""),
            match_case=bool(stock.get("match_case", False)),
        )

        cik = str(stock.get("cik") or "") or resolve_cik(ticker)
        result["filings"] = fetch_sec_filings(cik, days=settings.get("max_filing_age_days", 30))
        result["filings_url"] = filings_url(cik)

    except Exception as e:
        print(f"Warning: failed to fetch data for {ticker}: {e}")

    return result
