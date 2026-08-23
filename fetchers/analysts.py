"""Analyst consensus and rating changes.

Yahoo Finance aggregates sell-side coverage (target prices, buy/hold/sell
counts, upgrade and downgrade actions) and yfinance reads it through Yahoo's
JSON endpoints. This is the US equivalent of the i3investor price-target table
in the Malaysia tracker, without scraping a page.
"""
from datetime import datetime, timedelta, timezone

_CONSENSUS_ORDER = [
    ("strongBuy", "Strong Buy"),
    ("buy", "Buy"),
    ("hold", "Hold"),
    ("sell", "Sell"),
    ("strongSell", "Strong Sell"),
]


def fetch_price_targets(tk, current) -> dict:
    """Consensus target prices with upside vs the current price."""
    result = {}
    try:
        raw = tk.analyst_price_targets or {}
    except Exception:
        return result
    if not isinstance(raw, dict):
        return result

    for key in ("low", "mean", "median", "high"):
        val = raw.get(key)
        if val is None:
            continue
        entry = {"value": float(val), "upside": None}
        try:
            cur = float(current)
            if cur:
                entry["upside"] = (float(val) - cur) / cur * 100
        except (TypeError, ValueError):
            pass
        result[key] = entry

    try:
        if raw.get("current") is not None:
            result["current"] = {"value": float(raw["current"]), "upside": None}
    except (TypeError, ValueError):
        pass
    return result


def fetch_recommendation_summary(tk) -> dict:
    """Latest analyst buy/hold/sell counts, plus the mean rating if available."""
    summary = {"counts": [], "total": 0, "mean_key": "", "mean_label": ""}
    try:
        df = tk.recommendations
    except Exception:
        return summary
    if df is None or getattr(df, "empty", True):
        return summary

    try:
        # Row "0m" (or the first row) is the current period.
        row = df.iloc[0]
        for key, label in _CONSENSUS_ORDER:
            if key not in row:
                continue
            try:
                count = int(row[key])
            except (TypeError, ValueError):
                continue
            summary["counts"].append({"label": label, "count": count})
            summary["total"] += count
    except Exception:
        return summary

    try:
        info = tk.info or {}
        key = info.get("recommendationKey", "")
        if key:
            summary["mean_key"] = key
            summary["mean_label"] = key.replace("_", " ").title()
    except Exception:
        pass
    return summary


def fetch_rating_changes(tk, limit: int = 6, max_age_days: int = 180) -> list:
    """Recent upgrades, downgrades, initiations and reiterations."""
    try:
        df = tk.upgrades_downgrades
    except Exception:
        return []
    if df is None or getattr(df, "empty", True):
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    results = []
    try:
        for grade_date, row in df.sort_index(ascending=False).iterrows():
            dt = _to_utc(grade_date)
            if dt is None or dt < cutoff:
                continue
            action = str(row.get("Action", "") or "")
            results.append({
                "date": dt.strftime("%-d %b %Y"),
                "firm": str(row.get("Firm", "") or "N/A"),
                "from_grade": str(row.get("FromGrade", "") or ""),
                "to_grade": str(row.get("ToGrade", "") or ""),
                "action": _action_label(action),
            })
            if len(results) >= limit:
                break
    except Exception:
        return results
    return results


def fetch_next_earnings(tk) -> str:
    """Next scheduled earnings date, or '' when Yahoo has none."""
    try:
        cal = tk.calendar or {}
    except Exception:
        return ""
    dates = cal.get("Earnings Date") if isinstance(cal, dict) else None
    if not dates:
        return ""
    if not isinstance(dates, (list, tuple)):
        dates = [dates]
    for d in dates:
        try:
            return d.strftime("%-d %b %Y")
        except AttributeError:
            continue
    return ""


def _action_label(action: str) -> str:
    return {
        "up": "Upgrade",
        "down": "Downgrade",
        "main": "Maintained",
        "init": "Initiated",
        "reit": "Reiterated",
    }.get(action.lower(), action.title() or "Update")


def _to_utc(value):
    try:
        dt = value.to_pydatetime()
    except AttributeError:
        dt = value
    if not isinstance(dt, datetime):
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
