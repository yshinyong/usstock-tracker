from datetime import datetime

import yfinance as yf

from .news import fetch_index_news


def fetch_index_data(index_cfg: dict, tz) -> dict:
    ticker = index_cfg.get("ticker", "^GSPC")
    result = {
        "ticker": ticker,
        "label": index_cfg.get("label", ticker),
        "current": "N/A", "date": "N/A",
        "comparisons": [], "ytd_history": [], "news": [],
    }
    try:
        tk = yf.Ticker(ticker)
        now = datetime.now(tz)

        hist = tk.history(period="1y")
        if hist.empty:
            return result
        hist.index = hist.index.tz_convert(tz)

        all_close = hist["Close"]
        today_date = now.date()
        today_bars = all_close[all_close.index.date == today_date]
        past = all_close[all_close.index.date < today_date]

        if not today_bars.empty:
            current, current_date = float(today_bars.iloc[-1]), today_date
        elif not past.empty:
            current, current_date = float(past.iloc[-1]), past.index[-1].date()
        else:
            return result

        result["current"] = f"{current:,.2f}"
        result["date"] = current_date.strftime("%-d %b %Y")

        ytd_start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        ytd = all_close[all_close.index >= ytd_start]
        result["ytd_history"] = [(d.strftime("%Y-%m-%d"), float(v)) for d, v in ytd.items()]

        for label, tail in (("previous close", 1), ("last week avg", 5),
                            ("last month avg", 20), ("last 3 months avg", 60)):
            if len(past) < tail:
                continue
            ref = float(past.iloc[-1]) if tail == 1 else float(past.tail(tail).mean())
            if not ref:
                continue
            result["comparisons"].append({"label": label, "pct": (current - ref) / ref * 100, "ref": ref})

        result["news"] = fetch_index_news(index_cfg.get("news_queries", []))
    except Exception as e:
        print(f"Warning: failed to fetch {ticker} data: {e}")
    return result
