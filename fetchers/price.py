from datetime import datetime


def _compute_price_comparisons(tk, current_str: str, tz) -> list:
    """Return list of {label, pct, ref_price} for each available time window."""
    if current_str == "N/A":
        return []
    try:
        current = float(current_str.replace(",", ""))
        hist = tk.history(period="70d")
        if hist.empty:
            return []
        hist.index = hist.index.tz_convert(tz)
        past = hist[hist.index.date < datetime.now(tz).date()]["Close"]
        if past.empty:
            return []

        windows = [
            ("previous close", 1, 1),
            ("last week avg", 5, 5),
            ("last month avg", 20, 20),
            ("last 3 months avg", 60, 60),
        ]
        comparisons = []
        for label, min_bars, tail in windows:
            if len(past) < min_bars:
                continue
            ref = float(past.iloc[-1]) if tail == 1 else float(past.tail(tail).mean())
            if not ref:
                continue
            comparisons.append({"label": label, "pct": (current - ref) / ref * 100, "ref_price": ref})
        return comparisons
    except Exception:
        return []


def _price_context_html(current_str: str, comparisons: list) -> str:
    if not comparisons:
        return ""

    def _fmt_line(pct, ref_price, label):
        up = pct >= 0
        arrow = "↑" if up else "↓"
        color = "#2e7d32" if up else "#c62828"
        return f'<span style="color:{color}">{arrow} {abs(pct):.1f}% vs {label} (USD {ref_price:,.2f})</span>'

    parts = [_fmt_line(c["pct"], c["ref_price"], c["label"]) for c in comparisons]
    return f"At USD {current_str}:<br>" + "<br>".join(parts)
