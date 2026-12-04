"""End-to-end pipeline test with every network dependency faked.

Exercises the real wiring — params.yaml -> fetchers -> renderer — so a
mismatch between a fetcher's output keys and the template shows up here
instead of in an empty section of a delivered email.
"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import pytz
import yaml

from email_renderer import build_html_email
from fetchers import fetch_index_data, fetch_stock_data

_TZ = pytz.timezone("America/New_York")


def _fake_history(days=120, start=180.0):
    idx = pd.date_range(end=pd.Timestamp.now("UTC").floor("D"), periods=days, freq="B", tz="UTC")
    closes = [start + i * 0.2 for i in range(len(idx))]
    return pd.DataFrame({"Close": closes}, index=idx)


# Headlines the fake Yahoo endpoint returns, keyed by ticker, so the
# relevance filter is exercised with genuinely on-topic copy per counter.
_HEADLINES = {
    "AAPL": "Apple beats quarterly revenue estimates",
    "BABA": "Alibaba Group lifts cloud revenue outlook",
    "GRAB": "Grab posts record quarterly revenue on delivery growth",
}


class FakeTicker:
    """Stand-in for yfinance.Ticker covering every attribute the code reads."""

    def __init__(self, ticker):
        self.ticker = ticker
        self.info = {
            "currentPrice": 205.0, "fiftyTwoWeekHigh": 260.0, "fiftyTwoWeekLow": 164.0,
            "marketCap": 3.2e12, "trailingPE": 31.4, "forwardPE": 28.0,
            "trailingEps": 6.4, "longName": "Apple Inc.", "recommendationKey": "buy",
        }
        self.analyst_price_targets = {"current": 205.0, "low": 180.0, "mean": 240.0,
                                      "median": 235.0, "high": 300.0}
        self.recommendations = pd.DataFrame([
            {"period": "0m", "strongBuy": 12, "buy": 20, "hold": 8, "sell": 1, "strongSell": 0},
        ])
        now = datetime.now(timezone.utc)
        self.upgrades_downgrades = pd.DataFrame(
            [{"Firm": "Morgan Stanley", "ToGrade": "Overweight",
              "FromGrade": "Equal-Weight", "Action": "up"}],
            index=pd.to_datetime([now - timedelta(days=10)]).tz_localize(None),
        )
        self.calendar = {"Earnings Date": [(now + timedelta(days=30)).date()]}
        self.news = [{
            "content": {
                "title": _HEADLINES.get(ticker, "Apple beats quarterly revenue estimates"),
                "pubDate": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
                "provider": {"displayName": "Reuters"},
                "canonicalUrl": {"url": "https://example.com/aapl"},
            }
        }]

    def history(self, period="1y"):
        return _fake_history()


class _FakeFeed:
    entries = []


def _fake_sec_response(*args, **kwargs):
    today = datetime.now(timezone.utc).date()
    response = mock.Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {
        "filings": {"recent": {
            "form": ["8-K"],
            "filingDate": [(today - timedelta(days=3)).isoformat()],
            "accessionNumber": ["0000320193-26-000001"],
            "primaryDocument": ["aapl-8k.htm"],
            "primaryDocDescription": ["Current report"],
        }}
    }
    return response


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.config = yaml.safe_load(Path(__file__).resolve().parents[1].joinpath("params.yaml").read_text())
        patches = [
            mock.patch("fetchers.stock.yf.Ticker", FakeTicker),
            mock.patch("fetchers.index.yf.Ticker", FakeTicker),
            mock.patch("fetchers.news.feedparser.parse", return_value=_FakeFeed()),
            mock.patch("fetchers.sec_edgar.requests.get", side_effect=_fake_sec_response),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_params_yaml_declares_all_counters(self):
        tickers = [s["ticker"] for s in self.config["stocks"]]
        self.assertEqual(tickers, ["AAPL", "BABA", "GRAB"])
        for stock in self.config["stocks"]:
            self.assertTrue(stock["cik"].isdigit() and len(stock["cik"]) == 10, stock["ticker"])

    def test_full_run_produces_populated_email(self):
        settings = self.config["settings"]
        stocks = [
            fetch_stock_data(s, settings, self.config["news_feeds"], _TZ)
            for s in self.config["stocks"]
        ]
        index_data = fetch_index_data(self.config["index"], _TZ)

        for s in stocks:
            self.assertEqual(s["current_price"], "205.00")
            self.assertEqual(s["market_cap"], "$3.20T")
            self.assertTrue(s["price_comparisons"], "price history did not resolve")
            self.assertEqual(s["price_targets"]["mean"]["value"], 240.0)
            self.assertEqual(len(s["rating_changes"]), 1)
            self.assertEqual(len(s["filings"]), 1)
            self.assertTrue(s["news"], "news list is empty")
            self.assertTrue(s["next_earnings"])

        self.assertNotEqual(index_data["current"], "N/A")
        self.assertTrue(index_data["ytd_history"])

        html, png = build_html_email(
            stocks, "22 Aug 2026", "17:10",
            index_data=index_data,
            filing_days=settings["max_filing_age_days"],
        )
        for fragment in ["AAPL", "BABA", "USD 205.00", "$3.20T", "Morgan Stanley", "8-K",
                         _HEADLINES["AAPL"], _HEADLINES["BABA"], "GRAB", _HEADLINES["GRAB"], "S&P 500"]:
            self.assertIn(fragment, html, fragment)
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_run_survives_total_source_failure(self):
        """Every upstream down must still produce a sendable email."""
        with mock.patch("fetchers.stock.yf.Ticker", side_effect=OSError("network down")), \
             mock.patch("fetchers.index.yf.Ticker", side_effect=OSError("network down")):
            stocks = [
                fetch_stock_data(s, self.config["settings"], [], _TZ)
                for s in self.config["stocks"]
            ]
            index_data = fetch_index_data(self.config["index"], _TZ)

        html, _ = build_html_email(stocks, "22 Aug 2026", "17:10", index_data=index_data)
        self.assertIn("USD N/A", html)
        self.assertIn("No news available.", html)
        self.assertNotIn("{cards}", html)


if __name__ == "__main__":
    unittest.main()
