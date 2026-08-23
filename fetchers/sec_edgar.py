"""Official company filings from SEC EDGAR.

EDGAR is the SEC's own system of record: every 8-K, 10-Q, 10-K, 6-K and 20-F a
US-listed issuer publishes lands here first. It exposes structured JSON, so
nothing in this module parses a web page.

  ticker -> CIK   https://www.sec.gov/files/company_tickers.json
  filings         https://data.sec.gov/submissions/CIK##########.json

The SEC asks every automated client to identify itself with a descriptive
User-Agent that includes a contact address, and to stay under 10 requests per
second. See https://www.sec.gov/os/webmaster-faq#developers.
"""
import os
from datetime import datetime, timedelta, timezone

import requests

_TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
_ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession}/{document}"
_FILINGS_PAGE_URL = (
    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"
    "&type=&dateb=&owner=include&count=40"
)

# Plain-English labels for the forms a tracked issuer actually files.
# Domestic filers (AAPL) use 8-K/10-Q/10-K; foreign private issuers such as
# BABA use 6-K/20-F instead.
_FORM_LABELS = {
    "8-K": "Current report",
    "10-Q": "Quarterly report",
    "10-K": "Annual report",
    "6-K": "Foreign issuer report",
    "20-F": "Annual report (foreign issuer)",
    "S-8": "Employee benefit plan registration",
    "424B2": "Prospectus supplement",
    "DEF 14A": "Proxy statement",
    "SC 13G": "Beneficial ownership report",
    "SC 13D": "Beneficial ownership report",
    "4": "Insider transaction",
    "3": "Insider ownership (initial)",
    "5": "Insider ownership (annual)",
    "11-K": "Employee plan annual report",
    "S-3ASR": "Shelf registration",
    "FWP": "Free writing prospectus",
}

# Ownership forms are filed by individuals, not the company, and there are
# dozens per month. They drown out the reports that actually move a stock.
_NOISE_FORMS = {"3", "4", "5", "SC 13G", "SC 13G/A", "SC 13D/A", "144"}

_TIMEOUT = 20


def _headers() -> dict:
    contact = os.environ.get("SEC_USER_AGENT") or os.environ.get("GMAIL_SENDER", "")
    agent = contact if "@" in contact else f"usstock-tracker {contact}".strip()
    return {"User-Agent": agent or "usstock-tracker", "Accept": "application/json"}


def resolve_cik(ticker: str) -> str:
    """Return the zero-padded 10-digit CIK for a ticker, or '' if unknown."""
    try:
        r = requests.get(_TICKER_MAP_URL, headers=_headers(), timeout=_TIMEOUT)
        r.raise_for_status()
        for row in r.json().values():
            if str(row.get("ticker", "")).upper() == ticker.upper():
                return str(row["cik_str"]).zfill(10)
    except Exception as e:
        print(f"    Warning: SEC CIK lookup failed for {ticker}: {e}")
    return ""


def filings_url(cik: str) -> str:
    return _FILINGS_PAGE_URL.format(cik=cik) if cik else "https://www.sec.gov/edgar/searchedgar/companysearch"


def fetch_sec_filings(cik: str, days: int = 30, limit: int = 8) -> list:
    """Recent company filings, newest first, ownership noise removed."""
    if not cik:
        return []
    cik = str(cik).zfill(10)
    try:
        r = requests.get(_SUBMISSIONS_URL.format(cik=cik), headers=_headers(), timeout=_TIMEOUT)
        r.raise_for_status()
        recent = r.json().get("filings", {}).get("recent", {})
    except Exception as e:
        print(f"    Warning: SEC filings fetch failed for CIK {cik}: {e}")
        return []

    forms = recent.get("form", [])
    dates = recent.get("filingDate", [])
    accessions = recent.get("accessionNumber", [])
    documents = recent.get("primaryDocument", [])
    descriptions = recent.get("primaryDocDescription", [])
    if not forms:
        return []

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    cik_int = int(cik)
    results = []
    for i, form in enumerate(forms):
        if form in _NOISE_FORMS:
            continue
        try:
            filed = datetime.strptime(dates[i], "%Y-%m-%d").date()
        except (ValueError, IndexError):
            continue
        if filed < cutoff:
            # `recent` is sorted newest first, so the first stale entry ends it.
            break

        accession = accessions[i].replace("-", "") if i < len(accessions) else ""
        document = documents[i] if i < len(documents) else ""
        description = (descriptions[i] if i < len(descriptions) else "") or ""
        url = (
            _ARCHIVE_URL.format(cik_int=cik_int, accession=accession, document=document)
            if accession and document
            else filings_url(cik)
        )
        label = _FORM_LABELS.get(form, "Filing")
        results.append({
            "form": form,
            "title": f"{form} — {description.strip() or label}",
            "date": filed.strftime("%-d %b %Y"),
            "url": url,
        })
        if len(results) >= limit:
            break
    return results
