# Data sources

The Malaysia tracker (`mystock-tracker`) gets analyst targets, announcements and
community comments by scraping HTML from i3investor and KLSE Screener. That works
because no free API covers Bursa Malaysia — but it breaks whenever those sites
change their markup.

US equities do not have that problem. Everything this tracker needs is published
through a documented JSON endpoint or a syndication feed, so **no module in this
repo parses a web page**. `beautifulsoup4` is deliberately absent from
`requirements.txt`.

---

## What each source provides

### 1. SEC EDGAR — official filings

The system of record. Every 8-K, 10-Q, 10-K, 6-K and 20-F a US-listed issuer
publishes appears here first, before any news outlet reports it.

| | |
|---|---|
| **Used for** | Company announcements section |
| **Endpoints** | `https://data.sec.gov/submissions/CIK{cik}.json`<br>`https://www.sec.gov/files/company_tickers.json` (ticker → CIK) |
| **Format** | JSON |
| **Auth** | None. A descriptive `User-Agent` containing a contact address is **required** |
| **Rate limit** | 10 requests/second ([SEC developer FAQ](https://www.sec.gov/os/webmaster-faq#developers)) |
| **Cost** | Free, US government public data |
| **Module** | `fetchers/sec_edgar.py` |

Why it is the right source: it is the primary publisher, not an aggregator, so it
cannot be stale or wrong relative to the company. It covers both counters despite
their different filing regimes — Apple is a domestic filer (8-K/10-Q/10-K),
Alibaba is a foreign private issuer and files 6-K/20-F instead.

CIKs are pinned in `params.yaml` (`AAPL` = `0000320193`, `BABA` = `0001577552`)
so a normal run makes one request per company; `resolve_cik()` is the fallback
for tickers added later.

Ownership forms (3, 4, 5, SC 13G/D, 144) are filed by individuals rather than the
company and run to dozens per month, so they are filtered out — they would bury
the reports that actually move the stock.

### 2. Yahoo Finance via `yfinance` — prices, fundamentals, analyst coverage

| | |
|---|---|
| **Used for** | Quote, 52-week range, price history, market cap, P/E, EPS, analyst price targets, buy/hold/sell consensus, upgrades & downgrades, next earnings date, index level and YTD history |
| **Endpoints** | Yahoo's own JSON/XHR APIs, wrapped by `yfinance` |
| **Format** | JSON → pandas |
| **Auth** | None |
| **Cost** | Free |
| **Modules** | `fetchers/stock.py`, `fetchers/price.py`, `fetchers/analysts.py`, `fetchers/index.py` |

This is what replaces i3investor's price-target table. Yahoo aggregates sell-side
coverage directly: `analyst_price_targets` gives low/mean/median/high with upside
against the live price, `recommendations` gives the analyst count by rating, and
`upgrades_downgrades` gives dated rating actions by firm — richer than the
Malaysia equivalent, and no HTML involved.

**Caveat, stated plainly:** Yahoo's endpoints are unofficial and unversioned.
They are the standard free source for US retail tooling and `yfinance` is
actively maintained, but Yahoo can and does change response shapes. Two defences
are built in: `requirements.txt` pins `yfinance>=0.2.60`, and every field is read
through a `try`/`except` that degrades to `N/A` rather than failing the run. The
news parser handles both Yahoo's pre-2025 flat article shape and the current
nested `content` shape, and `tests/test_offline.py` covers both.

If you later want a source with a support contract, the drop-in commercial
options are [Polygon.io](https://polygon.io), [Finnhub](https://finnhub.io),
[Alpha Vantage](https://www.alphavantage.co) and
[Financial Modeling Prep](https://site.financialmodelingprep.com) — all
key-based JSON APIs with free tiers. Nothing in the design blocks swapping
`fetchers/price.py` and `fetchers/analysts.py` over to one.

### 3. Google News RSS — press coverage

| | |
|---|---|
| **Used for** | Per-company news, index news |
| **Endpoint** | `https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en` |
| **Format** | RSS |
| **Auth** | None |
| **Module** | `fetchers/news.py` |

A query feed, not a scraped results page — the URL is a documented RSS interface
and returns structured XML. It indexes every major US financial outlet at once,
which beats maintaining a list of individual publisher feeds.

### 4. Publisher RSS feeds — supplementary coverage

CNBC Top News, CNBC Earnings and MarketWatch Top Stories, filtered for company
mentions. These live in `params.yaml` under `news_feeds`, so feeds can be added
or removed without touching code, and an unreachable feed is skipped rather than
failing the run.

### 5. First-party newsroom feeds — company press releases

Apple publishes an official RSS feed at
`https://www.apple.com/newsroom/rss-feed.rss`. Items from a company's own
newsroom skip the relevance filter, because everything a company publishes about
itself is on-topic by definition.

Alibaba does not maintain an equivalent stable public feed, so `press_rss` is
empty for BABA and its announcements come through EDGAR 6-K filings instead.

---

## Sources deliberately not used

| Source | Why not |
|---|---|
| i3investor, KLSE Screener | Malaysia-only, and HTML scraping |
| StockTwits / Reddit sentiment | The Malaysia tracker's "community comments" section has no reliable free US equivalent; the StockTwits public API has been progressively closed off. Retail-forum sentiment is also low signal for mega-caps |
| Finviz, Zacks, TipRanks, MarketBeat | Analyst data is good, but access means scraping HTML, and their terms prohibit it |
| Seeking Alpha, Motley Fool | Paywalled; feeds are truncated and heavily promotional |
| Yahoo Finance **web pages** | The JSON endpoints carry the same data without HTML parsing |

---

## Reliability posture

Every fetcher returns an empty list or `N/A` on failure and logs a warning, so
one dead source degrades a section rather than losing the day's email.
`tests/test_pipeline_offline.py` includes `test_run_survives_total_source_failure`,
which asserts a complete, sendable email is still produced with every upstream
down.

**Verification status:** this repo was authored in a sandbox whose egress policy
blocks `finance.yahoo.com`, `data.sec.gov`, `news.google.com` and the publisher
feeds, so the endpoints above could not be called live during development. All
parsing, filtering and rendering logic is covered by 28 offline tests against
recorded response shapes, and `yfinance`'s API surface was verified against the
installed package. **Run `python3 stock_summary.py --dry-run` once on your own
machine before enabling the schedule** — it fetches everything for real and
writes `preview.html` without sending mail, which confirms each source end to
end.
