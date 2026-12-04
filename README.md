# usstock-tracker

Daily US stock summary, emailed to you after the closing bell.

Tracks **AAPL** (Apple Inc., NASDAQ), **BABA** (Alibaba Group Holding Limited,
NYSE) and **GRAB** (Grab Holdings Limited, NASDAQ), plus the **S&P 500** as a
benchmark.

Sibling of [`mystock-tracker`](https://github.com/yshinyong/mystock-tracker), which
covers Bursa Malaysia. Same layout and email design; the data sources are entirely
different because US equities are served by real APIs — see
**[DATA_SOURCES.md](DATA_SOURCES.md)**. No module in this repo scrapes a web page.

---

## What lands in your inbox

**Executive summary** — counters that are up (or down) across every comparison
window, so you can read the day in one glance.

**Per stock:**

| Section | Contents |
|---|---|
| Price | Current price, and % vs previous close, last week, last month, last 3 months |
| Valuation | 52-week high/low with distance from each, market cap, trailing & forward P/E, EPS |
| Earnings | Next scheduled earnings date |
| Analyst price targets | Low / mean / median / high, each with upside vs the current price, plus the analyst count by rating and the consensus call |
| Recent rating changes | Dated upgrades, downgrades, initiations and reiterations by firm |
| SEC filings | Official filings from the past 30 days, linked to the document on EDGAR |
| News | Headlines with Positive / Negative / Neutral sentiment tags |

**S&P 500** — current level, % vs previous close and rolling averages, key market
news linked to the day's direction, and a year-to-date chart embedded as an inline
image.

---

## Setup

```bash
git clone https://github.com/yshinyong/usstock-tracker.git
cd usstock-tracker

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cp .env.example .env   # then fill it in
```

`.env` needs four values:

```
GMAIL_SENDER=your_gmail@gmail.com
GMAIL_RECIPIENT=your_gmail@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
SEC_USER_AGENT=usstock-tracker your_gmail@gmail.com
```

`GMAIL_APP_PASSWORD` is a Google [App Password](https://myaccount.google.com/apppasswords),
not your account password — 2-Step Verification must be on to create one. This is
the same credential `mystock-tracker` uses, so if that one is already running you
can reuse it here.

`SEC_USER_AGENT` identifies you to SEC EDGAR, which
[requires](https://www.sec.gov/os/webmaster-faq#developers) automated clients to
send a contact address. It falls back to `GMAIL_SENDER` if unset.

### Check it works before scheduling anything

```bash
.venv/bin/python3 stock_summary.py --dry-run
```

This fetches everything for real and writes `preview.html` (plus the chart PNG)
without sending mail. Open it in a browser. If a section is empty, the console
log names the source that failed.

Then send one for real:

```bash
.venv/bin/python3 stock_summary.py
```

---

## Scheduling

US markets close at 16:00 ET. The schedule sends at **17:10 ET on weekdays**,
which leaves time for closing prices to settle.

### Option A — GitHub Actions (recommended)

`.github/workflows/daily_summary.yml` is already set up. It needs nothing running
on your laptop.

1. Go to **Settings → Secrets and variables → Actions → New repository secret**
   and add:

   | Secret | Value |
   |---|---|
   | `GMAIL_SENDER` | your Gmail address |
   | `GMAIL_RECIPIENT` | the address to receive the summary |
   | `GMAIL_APP_PASSWORD` | the App Password |
   | `SEC_USER_AGENT` | `usstock-tracker your_gmail@gmail.com` |

2. Open the **Actions** tab, pick **Daily US Stock Summary**, and hit
   **Run workflow** to send a test email immediately.

GitHub's cron runs in UTC and ignores US daylight saving, so the workflow is
scheduled at both 21:10 and 22:10 UTC and the job checks the actual New York hour,
skipping the run that is not 17:00 ET. That keeps delivery at 17:10 ET all year.

Note that GitHub delays scheduled runs under load — a few minutes' drift is normal.

### Option B — cron on your own machine

```bash
crontab -e
```

```
10 17 * * 1-5 /Users/shin/stock/usstock-tracker/run_stock_summary.sh
```

`run_stock_summary.sh` logs each run to `logs/run.log`. Set `REPO_DIR` inside it
if your checkout is somewhere other than `~/stock/usstock-tracker`.

Your Mac must be awake at 17:10 ET for this to fire, which is why Actions is the
better option unless you specifically want it running locally.

---

## Configuration

Everything tunable is in `params.yaml` — no code changes needed to:

- **Add a counter**: append to `stocks` with `ticker`, `label`, `name`, `aliases`
  and, ideally, the 10-digit SEC `cik` (find it in
  [EDGAR company search](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany)).
  Leave `cik` out and it is resolved from SEC's ticker map at runtime.
  If the company's name is also an ordinary word (like Grab), set
  `match_case: true` so only the capitalised spelling counts as a mention.
- **Change the benchmark**: edit `index` (e.g. `^IXIC` for the Nasdaq Composite,
  `^DJI` for the Dow).
- **Add or drop a news feed**: edit `news_feeds`.
- **Tune volume**: `max_news_per_stock`, `max_news_age_days`,
  `max_filing_age_days`, `max_rating_changes`.

---

## Tests

```bash
.venv/bin/python3 -m unittest discover -s tests -v
```

33 tests, no network access required — every source is replaced with a recorded
fixture. They cover news relevance filtering, both of Yahoo's article shapes, SEC
filing parsing and URL construction, analyst data parsing, HTML rendering, and a
full pipeline run. One test asserts that a complete, sendable email is still
produced when every upstream source is down.

CI runs them on every push (`.github/workflows/tests.yml`).

---

## Layout

```
stock_summary.py        entrypoint; loads config, fetches, sends (--dry-run to preview)
params.yaml             stocks, benchmark, news feeds, thresholds
email_renderer.py       builds the HTML email and the YTD chart PNG
email_template.html     outer email shell
fetchers/
  stock.py              per-stock orchestration
  price.py              price history and comparison windows
  analysts.py           price targets, consensus, rating changes, earnings date
  sec_edgar.py          official filings from SEC EDGAR
  news.py               news collection and relevance filtering
  index.py              benchmark index
  sentiment.py          VADER headline sentiment
  formatting.py         shared number and date formatting
prompts/                LLM prompts for deeper manual analysis
tests/                  offline test suite
```
