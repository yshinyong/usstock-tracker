"""Offline tests: every network call is replaced with a fixture.

These cover the parts that break silently in production — relevance
filtering, response-shape parsing, and HTML assembly — so a bad run shows up
here rather than in an empty email.

Run with:  python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from email_renderer import build_html_email
from fetchers import analysts, news, sec_edgar
from fetchers.formatting import _fmt_large, _fmt_price, _pct_diff


class RelevanceFilterTest(unittest.TestCase):
    AAPL = dict(label="AAPL", name="Apple Inc.", aliases=["Apple"])
    BABA = dict(label="BABA", name="Alibaba Group Holding Limited",
                aliases=["Alibaba", "Alibaba Group"])

    def _keep(self, title, stock):
        return news._is_about_stock(title, stock["label"], stock["name"], stock["aliases"])

    def test_keeps_company_specific_headlines(self):
        for title in [
            "Apple reports fourth quarter results",
            "Apple Inc. unveils new iPhone lineup",
            "Alibaba Group beats revenue estimates in December quarter",
            "BABA shares climb after cloud unit update",
        ]:
            self.assertTrue(self._keep(title, self.AAPL) or self._keep(title, self.BABA), title)

    def test_drops_market_roundups(self):
        for title in [
            "Stocks making the biggest moves midday: Apple, Tesla and more",
            "Premarket movers: Apple, Nvidia, Alibaba",
            "10 stocks to buy now including Apple",
            "Top gainers today: Apple leads",
        ]:
            self.assertFalse(self._keep(title, self.AAPL), title)

    def test_drops_headline_without_company_name(self):
        self.assertFalse(self._keep("Nasdaq closes higher on tech rally", self.AAPL))

    def test_drops_list_headline_after_colon(self):
        self.assertFalse(self._keep("Earnings watch: Apple, Amazon, Meta, Alphabet", self.AAPL))

    def test_drops_options_filler(self):
        self.assertFalse(self._keep("Apple implied volatility ahead of earnings", self.AAPL))

    GRAB = dict(label="GRAB", name="Grab Holdings Limited",
                aliases=["Grab Holdings", "Grab"])

    def _keep_grab(self, title):
        g = self.GRAB
        return news._is_about_stock(title, g["label"], g["name"], g["aliases"], match_case=True)

    def test_keeps_grab_headlines(self):
        for title in [
            "Grab posts quarterly profit as ride-hailing demand grows",
            "Grab Holdings beats revenue estimates",
            "GRAB shares rise after guidance raise",
            "Grab's fintech arm expands lending",
        ]:
            self.assertTrue(self._keep_grab(title), title)

    def test_drops_ordinary_word_grab(self):
        for title in [
            "Investors grab bargains as tech sells off",
            "Bulls grabbing gains in late trade",
            "Grabbing a slice of the AI boom",
            "Grab This Cheap Energy Stock Even Lower Than Director Did",
            "Grab These 3 Dividend Payers Before the Fed Meets",
        ]:
            self.assertFalse(self._keep_grab(title), title)

    def test_drops_quote_pages(self):
        self.assertFalse(self._keep_grab(
            "Grab Holdings Limited (GRAB) stock price, news, quote and history"))

    def test_dedup_ignores_publisher_suffix(self):
        items = [
            dict(title="Why Is Grab Down? - Yahoo Finance", source="Yahoo Finance"),
            dict(title="Why Is Grab Down? - Yahoo Finance Singapore",
                 source="Yahoo Finance Singapore"),
            dict(title="Why Is Grab Down? Analysts weigh in", source="Reuters"),
        ]
        self.assertEqual(len(news._deduplicate(items)), 2)

    def test_whole_word_match_for_existing_stocks(self):
        self.assertTrue(self._keep("Apple's services revenue hits record", self.AAPL))
        self.assertFalse(self._keep("Pineapple prices surge on supply shortage", self.AAPL))


class YahooNewsShapeTest(unittest.TestCase):
    def test_parses_legacy_flat_article(self):
        item = {
            "title": "Apple lifts guidance",
            "link": "https://example.com/a",
            "publisher": "Reuters",
            "providerPublishTime": 1735689600,
        }
        title, link, provider, dt = news._yahoo_article_fields(item)
        self.assertEqual(title, "Apple lifts guidance")
        self.assertEqual(link, "https://example.com/a")
        self.assertEqual(provider, "Reuters")
        self.assertEqual(dt.year, 2025)

    def test_parses_nested_content_article(self):
        item = {
            "id": "1",
            "content": {
                "title": "Alibaba cloud revenue rises",
                "pubDate": "2026-02-20T13:45:00Z",
                "provider": {"displayName": "Bloomberg"},
                "canonicalUrl": {"url": "https://example.com/b"},
            },
        }
        title, link, provider, dt = news._yahoo_article_fields(item)
        self.assertEqual(title, "Alibaba cloud revenue rises")
        self.assertEqual(link, "https://example.com/b")
        self.assertEqual(provider, "Bloomberg")
        self.assertEqual(dt.date().isoformat(), "2026-02-20")

    def test_ignores_article_without_title(self):
        tk = mock.Mock()
        tk.news = [{"content": {"provider": {"displayName": "X"}}}]
        self.assertEqual(news._fetch_yfinance_news(tk), [])


class SecEdgarTest(unittest.TestCase):
    def _submissions(self):
        today = datetime.now(timezone.utc).date()
        recent = lambda d: (today - timedelta(days=d)).isoformat()
        return {
            "filings": {
                "recent": {
                    "form":               ["8-K", "4", "10-Q", "8-K"],
                    "filingDate":         [recent(2), recent(3), recent(10), recent(400)],
                    "accessionNumber":    ["0000320193-26-000001", "0000320193-26-000002",
                                           "0000320193-26-000003", "0000320193-25-000009"],
                    "primaryDocument":    ["aapl-8k.htm", "form4.xml", "aapl-10q.htm", "old-8k.htm"],
                    "primaryDocDescription": ["Current report", "", "Quarterly report", "Current report"],
                }
            }
        }

    def _patched_get(self, payload):
        response = mock.Mock()
        response.json.return_value = payload
        response.raise_for_status.return_value = None
        return mock.patch.object(sec_edgar.requests, "get", return_value=response)

    def test_filters_noise_and_stale_filings(self):
        with self._patched_get(self._submissions()):
            filings = sec_edgar.fetch_sec_filings("0000320193", days=30)
        forms = [f["form"] for f in filings]
        self.assertEqual(forms, ["8-K", "10-Q"])  # Form 4 dropped, 400-day-old 8-K dropped

    def test_builds_archive_url(self):
        with self._patched_get(self._submissions()):
            filings = sec_edgar.fetch_sec_filings("0000320193", days=30)
        self.assertEqual(
            filings[0]["url"],
            "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/aapl-8k.htm",
        )

    def test_returns_empty_on_network_failure(self):
        with mock.patch.object(sec_edgar.requests, "get", side_effect=OSError("boom")):
            self.assertEqual(sec_edgar.fetch_sec_filings("0000320193"), [])

    def test_no_cik_returns_empty(self):
        self.assertEqual(sec_edgar.fetch_sec_filings(""), [])

    def test_user_agent_includes_contact(self):
        with mock.patch.dict("os.environ", {"SEC_USER_AGENT": "usstock-tracker me@example.com"}):
            self.assertIn("me@example.com", sec_edgar._headers()["User-Agent"])


class AnalystsTest(unittest.TestCase):
    def test_price_targets_compute_upside(self):
        tk = mock.Mock()
        tk.analyst_price_targets = {"current": 200.0, "low": 180.0, "mean": 240.0,
                                    "median": 235.0, "high": 300.0}
        targets = analysts.fetch_price_targets(tk, 200.0)
        self.assertAlmostEqual(targets["mean"]["upside"], 20.0)
        self.assertAlmostEqual(targets["low"]["upside"], -10.0)

    def test_price_targets_survive_missing_current(self):
        tk = mock.Mock()
        tk.analyst_price_targets = {"mean": 240.0}
        targets = analysts.fetch_price_targets(tk, None)
        self.assertIsNone(targets["mean"]["upside"])

    def test_price_targets_empty_on_error(self):
        tk = mock.Mock()
        type(tk).analyst_price_targets = mock.PropertyMock(side_effect=RuntimeError)
        self.assertEqual(analysts.fetch_price_targets(tk, 100), {})

    def test_rating_changes_map_actions_and_respect_age(self):
        now = datetime.now(timezone.utc)
        tk = mock.Mock()
        tk.upgrades_downgrades = pd.DataFrame(
            [
                {"Firm": "Morgan Stanley", "ToGrade": "Overweight", "FromGrade": "Equal-Weight", "Action": "up"},
                {"Firm": "Old Shop", "ToGrade": "Buy", "FromGrade": "Hold", "Action": "up"},
            ],
            index=pd.to_datetime([now - timedelta(days=5), now - timedelta(days=500)]).tz_localize(None),
        )
        changes = analysts.fetch_rating_changes(tk, limit=6, max_age_days=180)
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["action"], "Upgrade")
        self.assertEqual(changes[0]["firm"], "Morgan Stanley")

    def test_recommendation_summary_totals(self):
        tk = mock.Mock()
        tk.recommendations = pd.DataFrame([
            {"period": "0m", "strongBuy": 12, "buy": 20, "hold": 8, "sell": 1, "strongSell": 0},
        ])
        tk.info = {"recommendationKey": "strong_buy"}
        summary = analysts.fetch_recommendation_summary(tk)
        self.assertEqual(summary["total"], 41)
        self.assertEqual(summary["mean_label"], "Strong Buy")

    def test_recommendation_summary_empty_frame(self):
        tk = mock.Mock()
        tk.recommendations = pd.DataFrame()
        self.assertEqual(analysts.fetch_recommendation_summary(tk)["total"], 0)


class FormattingTest(unittest.TestCase):
    def test_price_and_large_numbers(self):
        self.assertEqual(_fmt_price(1234.5), "1,234.50")
        self.assertEqual(_fmt_price(None), "N/A")
        self.assertEqual(_fmt_large(3.2e12), "$3.20T")
        self.assertEqual(_fmt_large(4.56e9), "$4.56B")
        self.assertEqual(_fmt_large("nope"), "N/A")

    def test_pct_diff_handles_zero_reference(self):
        self.assertEqual(_pct_diff(10, 0, "52W High"), "N/A")


def _sample_stock(label, ticker, name, pcts):
    return {
        "label": label, "ticker": ticker, "name": name, "exchange": "NASDAQ",
        "current_price": "200.00", "price_context": "At USD 200.00:",
        "price_comparisons": [{"label": "previous close", "pct": p, "ref_price": 199.0} for p in pcts],
        "week52_high": "260.00", "week52_low": "164.00",
        "price_vs_high": "-23.1% vs 52W High", "price_vs_low": "+22.0% vs 52W Low",
        "market_cap": "$3.20T", "pe_ratio": "31.4", "forward_pe": "28.0", "eps": "6.40",
        "next_earnings": "30 Oct 2026",
        "price_targets": {"low": {"value": 180.0, "upside": -10.0},
                          "mean": {"value": 240.0, "upside": 20.0},
                          "high": {"value": 300.0, "upside": 50.0}},
        "recommendation": {"counts": [{"label": "Buy", "count": 20}], "total": 20,
                           "mean_key": "buy", "mean_label": "Buy"},
        "rating_changes": [{"date": "1 Aug 2026", "firm": "Morgan Stanley",
                            "from_grade": "Equal-Weight", "to_grade": "Overweight",
                            "action": "Upgrade"}],
        "analyst_sources": [],
        "news": [{"title": f"{name} posts results", "sentiment": "Positive",
                  "link": "https://example.com", "source": "Reuters", "date": "20 Aug 2026"}],
        "filings": [{"form": "8-K", "title": "8-K — Current report",
                     "date": "20 Aug 2026", "url": "https://sec.gov/x"}],
        "filings_url": "https://sec.gov/cgi-bin/browse-edgar",
    }


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.stocks = [
            _sample_stock("AAPL", "AAPL", "Apple Inc.", [1.2, 0.8]),
            _sample_stock("BABA", "BABA", "Alibaba Group Holding Limited", [-1.5, -0.4]),
        ]
        self.index = {
            "ticker": "^GSPC", "label": "S&P 500", "current": "5,600.00", "date": "22 Aug 2026",
            "comparisons": [{"label": "previous close", "pct": 0.42, "ref": 5576.0}],
            "ytd_history": [("2026-01-02", 5200.0), ("2026-06-01", 5400.0), ("2026-08-22", 5600.0)],
            "news": [{"title": "Wall Street closes higher", "sentiment": "Positive",
                      "link": "https://example.com", "source": "CNBC", "date": "22 Aug 2026"}],
        }

    def test_email_renders_all_sections(self):
        html, png = build_html_email(self.stocks, "22 Aug 2026", "17:10",
                                     index_data=self.index, filing_days=30)
        for fragment in ["AAPL", "BABA", "Apple Inc.", "S&P 500", "SEC Filings (Past 30 Days)",
                         "Analyst Price Targets", "Recent Rating Changes", "Executive Summary",
                         "Morgan Stanley", "cid:index_chart"]:
            self.assertIn(fragment, html, fragment)
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_no_unreplaced_placeholders(self):
        html, _ = build_html_email(self.stocks, "22 Aug 2026", "17:10", index_data=self.index)
        for placeholder in ["{date_str}", "{cards}", "{index_section}",
                            "{executive_summary}", "{timestamp_str}"]:
            self.assertNotIn(placeholder, html)

    def test_executive_summary_splits_green_and_red(self):
        html, _ = build_html_email(self.stocks, "22 Aug 2026", "17:10", index_data=self.index)
        self.assertIn("All Positive", html)
        self.assertIn("All Negative", html)

    def test_renders_with_empty_data(self):
        empty = _sample_stock("AAPL", "AAPL", "Apple Inc.", [])
        empty.update(news=[], filings=[], rating_changes=[], price_targets={},
                     recommendation={}, price_context="")
        html, _ = build_html_email([empty], "22 Aug 2026", "17:10", index_data=None)
        self.assertIn("No news available.", html)
        self.assertIn("No filings in the past 30 days.", html)
        self.assertIn("No analyst target data available.", html)
        self.assertIn("No rating changes in the past 6 months.", html)


if __name__ == "__main__":
    unittest.main()
