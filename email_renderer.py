import io
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

_SENTIMENT_COLOR = {
    "Positive": "#2e7d32",
    "Negative": "#c62828",
    "Neutral":  "#757575",
}

_ACTION_COLOR = {
    "Upgrade": "#2e7d32",
    "Downgrade": "#c62828",
    "Initiated": "#0d47a1",
    "Maintained": "#757575",
    "Reiterated": "#757575",
}

_H3 = ('margin:16px 0 8px;font-size:13px;color:#424242;'
       'text-transform:uppercase;letter-spacing:.5px;')

_TEMPLATE = Path(__file__).with_name("email_template.html").read_text()


def _news_item(n: dict) -> str:
    color = _SENTIMENT_COLOR.get(n["sentiment"], "#757575")
    return f"""
    <li style="margin-bottom:12px;">
      <span style="display:inline-block;padding:2px 7px;border-radius:4px;
                   background:{color};color:#fff;font-size:11px;font-weight:600;
                   margin-right:8px;">{n["sentiment"]}</span>
      <a href="{n["link"]}" style="color:#1565c0;text-decoration:none;">{n["title"]}</a>
      <div style="margin-top:3px;font-size:11px;color:#9e9e9e;">
        {n["source"]} &nbsp;·&nbsp; {n["date"]}
      </div>
    </li>"""


def _price_targets_html(s: dict) -> str:
    targets = s.get("price_targets", {})
    rows_order = [("low", "Low"), ("mean", "Mean"), ("median", "Median"), ("high", "High")]
    available = [(k, lbl) for k, lbl in rows_order if k in targets]

    if not available:
        return ('<p style="margin:0 0 8px;font-size:12px;color:#9e9e9e;">'
                'No analyst target data available.</p>')

    cells = ""
    for i, (key, label) in enumerate(available):
        entry = targets[key]
        upside = entry.get("upside")
        if upside is None:
            upside_html = '<span style="color:#9e9e9e;">&mdash;</span>'
        else:
            color = "#2e7d32" if upside >= 0 else "#c62828"
            sign = "+" if upside >= 0 else ""
            upside_html = f'<span style="color:{color};">{sign}{upside:.1f}%</span>'
        bg = ' style="background:#f5f5f5;"' if i % 2 == 0 else ""
        cells += (
            f'<tr{bg}>'
            f'<td style="padding:6px 12px;font-size:13px;color:#616161;">{label} target</td>'
            f'<td style="padding:6px 12px;font-size:13px;font-weight:600;color:#212121;">'
            f'USD {entry["value"]:,.2f}</td>'
            f'<td style="padding:6px 12px;font-size:13px;">{upside_html}</td>'
            f'</tr>'
        )

    rec = s.get("recommendation", {}) or {}
    rec_html = ""
    if rec.get("counts") and rec.get("total"):
        parts = [f'{c["label"]} {c["count"]}' for c in rec["counts"] if c["count"]]
        consensus = f' &mdash; consensus <strong>{rec["mean_label"]}</strong>' if rec.get("mean_label") else ""
        rec_html = (
            f'<p style="margin:6px 0 0;font-size:12px;color:#616161;">'
            f'{rec["total"]} analysts: {", ".join(parts)}{consensus}</p>'
        )

    return (
        f'<table style="border-collapse:collapse;width:100%;max-width:460px;">{cells}</table>'
        f'{rec_html}'
        f'<p style="margin:4px 0 0;font-size:11px;color:#9e9e9e;">Source: Yahoo Finance analyst coverage</p>'
    )


def _rating_changes_html(s: dict) -> str:
    changes = s.get("rating_changes", [])
    if not changes:
        return ('<p style="margin:0;font-size:12px;color:#9e9e9e;">'
                'No rating changes in the past 6 months.</p>')

    header = (
        '<tr style="border-bottom:1px solid #e0e0e0;">'
        '<th style="padding:5px 10px;font-size:11px;color:#9e9e9e;font-weight:600;text-align:left;">Date</th>'
        '<th style="padding:5px 10px;font-size:11px;color:#9e9e9e;font-weight:600;text-align:left;">Firm</th>'
        '<th style="padding:5px 10px;font-size:11px;color:#9e9e9e;font-weight:600;text-align:left;">Action</th>'
        '<th style="padding:5px 10px;font-size:11px;color:#9e9e9e;font-weight:600;text-align:left;">Rating</th>'
        '</tr>'
    )
    rows = ""
    for i, c in enumerate(changes):
        color = _ACTION_COLOR.get(c["action"], "#757575")
        bg = ' style="background:#f5f5f5;"' if i % 2 == 0 else ""
        grade = c["to_grade"] or "&mdash;"
        if c["from_grade"] and c["from_grade"] != c["to_grade"]:
            grade = f'{c["from_grade"]} &rarr; {c["to_grade"]}'
        rows += (
            f'<tr{bg}>'
            f'<td style="padding:5px 10px;font-size:12px;color:#616161;">{c["date"]}</td>'
            f'<td style="padding:5px 10px;font-size:12px;color:#212121;">{c["firm"]}</td>'
            f'<td style="padding:5px 10px;font-size:12px;font-weight:600;color:{color};">{c["action"]}</td>'
            f'<td style="padding:5px 10px;font-size:12px;color:#616161;">{grade}</td>'
            f'</tr>'
        )
    return f'<table style="border-collapse:collapse;width:100%;max-width:540px;">{header}{rows}</table>'


def _filing_item(f: dict) -> str:
    return f"""
    <li style="margin-bottom:10px;">
      <a href="{f["url"]}" style="color:#1565c0;text-decoration:none;">{f["title"]}</a>
      <div style="margin-top:3px;font-size:11px;color:#9e9e9e;">Filed {f["date"]}</div>
    </li>"""


def _stock_card(s: dict, filing_days: int) -> str:
    news_html = "".join(_news_item(n) for n in s["news"]) if s["news"] \
        else "<li style='color:#757575;'>No news available.</li>"
    price_context_html = (
        f'<p style="margin:0 0 10px;font-size:13px;color:#424242;">{s["price_context"]}</p>'
        if s["price_context"] else ""
    )
    filings = s.get("filings", [])
    filings_html = "".join(_filing_item(f) for f in filings) if filings \
        else f"<li style='color:#757575;'>No filings in the past {filing_days} days.</li>"

    earnings_row = ""
    if s.get("next_earnings"):
        earnings_row = (
            '<tr><td style="padding:7px 14px;font-size:13px;color:#616161;">Next Earnings</td>'
            f'<td style="padding:7px 14px;font-size:13px;color:#212121;">{s["next_earnings"]}</td></tr>'
        )

    subtitle = s.get("name") or ""
    exchange = f' &middot; {s["exchange"]}' if s.get("exchange") else ""

    return f"""
    <div style="background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:20px 24px;margin-bottom:24px;">
      <h2 style="margin:0 0 2px;font-size:18px;color:#0d47a1;">
        {s["label"]} <span style="font-size:13px;color:#757575;font-weight:normal;">({s["ticker"]}{exchange})</span>
      </h2>
      <p style="margin:0 0 14px;font-size:12px;color:#9e9e9e;">{subtitle}</p>

      <h3 style="margin:0 0 8px;font-size:13px;color:#424242;text-transform:uppercase;letter-spacing:.5px;">Price</h3>
      {price_context_html}
      <table style="border-collapse:collapse;margin-bottom:16px;width:100%;max-width:460px;">
        <tr style="background:#f5f5f5;">
          <td style="padding:7px 14px;font-size:13px;color:#616161;">Current Price</td>
          <td style="padding:7px 14px;font-size:13px;font-weight:600;color:#212121;">USD {s["current_price"]}</td>
        </tr>
        <tr>
          <td style="padding:7px 14px;font-size:13px;color:#616161;">52-Week High</td>
          <td style="padding:7px 14px;font-size:13px;color:#212121;">
            USD {s["week52_high"]} <span style="font-size:12px;color:#757575;">({s["price_vs_high"]})</span>
          </td>
        </tr>
        <tr style="background:#f5f5f5;">
          <td style="padding:7px 14px;font-size:13px;color:#616161;">52-Week Low</td>
          <td style="padding:7px 14px;font-size:13px;color:#212121;">
            USD {s["week52_low"]} <span style="font-size:12px;color:#757575;">({s["price_vs_low"]})</span>
          </td>
        </tr>
        <tr>
          <td style="padding:7px 14px;font-size:13px;color:#616161;">Market Cap</td>
          <td style="padding:7px 14px;font-size:13px;color:#212121;">{s["market_cap"]}</td>
        </tr>
        <tr style="background:#f5f5f5;">
          <td style="padding:7px 14px;font-size:13px;color:#616161;">P/E (trailing / forward)</td>
          <td style="padding:7px 14px;font-size:13px;color:#212121;">{s["pe_ratio"]} / {s["forward_pe"]}</td>
        </tr>
        <tr>
          <td style="padding:7px 14px;font-size:13px;color:#616161;">EPS (trailing)</td>
          <td style="padding:7px 14px;font-size:13px;color:#212121;">USD {s["eps"]}</td>
        </tr>
        {earnings_row}
      </table>

      <h3 style="{_H3}margin-top:0;">Analyst Price Targets</h3>
      {_price_targets_html(s)}

      <h3 style="{_H3}">Recent Rating Changes</h3>
      {_rating_changes_html(s)}

      <h3 style="{_H3}">SEC Filings (Past {filing_days} Days)</h3>
      <ul style="margin:0;padding-left:0;list-style:none;">{filings_html}</ul>
      <p style="margin:4px 0 0;font-size:11px;color:#9e9e9e;">
        Source: <a href="{s["filings_url"]}" style="color:#9e9e9e;">SEC EDGAR</a>
      </p>

      <h3 style="{_H3}">News</h3>
      <ul style="margin:0;padding-left:0;list-style:none;">{news_html}</ul>
    </div>"""


def _executive_summary(stock_data_list: list) -> str:
    all_green, all_red = [], []
    for s in stock_data_list:
        comps = s.get("price_comparisons", [])
        if not comps:
            continue
        pcts = [c["pct"] for c in comps]
        if all(p > 0 for p in pcts):
            all_green.append(s)
        elif all(p < 0 for p in pcts):
            all_red.append(s)

    if not all_green and not all_red:
        return ""

    def _comp_line(s):
        parts = [
            f'{c["label"]}: {"+" if c["pct"] >= 0 else ""}{c["pct"]:.1f}%'
            for c in s["price_comparisons"]
        ]
        return f'<strong>{s["label"]}</strong> &mdash; ' + ", ".join(parts)

    def _block(items, title, color, margin):
        rows = "".join(
            f'<li style="margin-bottom:6px;font-size:13px;color:#212121;">{_comp_line(s)}</li>'
            for s in items
        )
        return f"""
        <div style="margin-bottom:{margin};">
          <div style="font-weight:700;font-size:13px;color:{color};margin-bottom:6px;
                      text-transform:uppercase;letter-spacing:.5px;">{title}</div>
          <ul style="margin:0;padding-left:0;list-style:none;">{rows}</ul>
        </div>"""

    sections = []
    if all_green:
        sections.append(_block(all_green, "All Positive", "#2e7d32", "12px"))
    if all_red:
        sections.append(_block(all_red, "All Negative", "#c62828", "0"))

    return f"""
    <div style="background:#fff;border:1px solid #e0e0e0;border-radius:8px;
                padding:20px 24px;margin-top:16px;margin-bottom:8px;">
      <h2 style="margin:0 0 14px;font-size:15px;color:#0d47a1;text-transform:uppercase;
                 letter-spacing:.5px;">Executive Summary</h2>
      {"".join(sections)}
    </div>"""


def _index_chart_png(ytd_history: list) -> bytes:
    """Render the YTD chart and return raw PNG bytes."""
    if len(ytd_history) < 2:
        return b""

    dates = [datetime.strptime(d, "%Y-%m-%d") for d, _ in ytd_history]
    values = [v for _, v in ytd_history]
    color = "#2e7d32" if values[-1] >= values[0] else "#c62828"

    min_v, max_v = min(values), max(values)
    pad = (max_v - min_v) * 0.1 or 1

    fig, ax = plt.subplots(figsize=(5.6, 1.7), dpi=120)
    ax.plot(dates, values, color=color, linewidth=1.5, zorder=3)
    ax.fill_between(dates, values, min_v, alpha=0.08, color=color, zorder=2)
    ax.set_ylim(min_v - pad, max_v + pad)

    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.tick_params(axis="x", labelsize=8, colors="#9e9e9e", length=0)
    ax.tick_params(axis="y", labelsize=8, colors="#9e9e9e", length=0)
    ax.yaxis.set_major_locator(plt.MaxNLocator(3, integer=True))

    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.grid(axis="y", color="#f0f0f0", linewidth=0.8, zorder=1)
    ax.set_facecolor("white")
    fig.patch.set_facecolor("white")
    fig.tight_layout(pad=0.4)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=120, bbox_inches="tight",
                facecolor="white", edgecolor="none")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def _index_section(index_data: dict) -> str:
    if index_data.get("current") == "N/A":
        return ""

    comp_rows = ""
    for i, c in enumerate(index_data["comparisons"]):
        up = c["pct"] >= 0
        arrow, color, sign = ("↑", "#2e7d32", "+") if up else ("↓", "#c62828", "")
        bg = ' style="background:#f5f5f5;"' if i % 2 == 0 else ""
        comp_rows += (
            f'<tr{bg}>'
            f'<td style="padding:6px 14px;font-size:13px;color:#616161;">vs {c["label"]}</td>'
            f'<td style="padding:6px 14px;font-size:13px;">'
            f'<span style="color:{color}">{arrow} {sign}{c["pct"]:.2f}%</span>'
            f' <span style="color:#9e9e9e;font-size:11px;">({c["ref"]:,.2f})</span>'
            f'</td></tr>'
        )

    news_items = index_data.get("news", [])
    news_section = ""
    if news_items and index_data["comparisons"]:
        last = index_data["comparisons"][0]
        up = last["pct"] >= 0
        color = "#2e7d32" if up else "#c62828"
        word, arrow, sign = ("rose", "↑", "+") if up else ("fell", "↓", "")
        context_line = (
            f'<p style="margin:0 0 10px;font-size:13px;color:#424242;">'
            f'The {index_data["label"]} <span style="color:{color};font-weight:600;">'
            f'{arrow} {word} {sign}{last["pct"]:.2f}%</span> versus the previous close. '
            f'Key developments driving the move:</p>'
        )
        news_html = "".join(_news_item(n) for n in news_items)
        news_section = (
            f'<h3 style="{_H3}">Key News</h3>{context_line}'
            f'<ul style="margin:0;padding-left:0;list-style:none;">{news_html}</ul>'
        )

    chart_tag = ('<img src="cid:index_chart" style="max-width:100%;display:block;" '
                 f'alt="{index_data["label"]} YTD Chart"/>')

    return f"""
    <div style="background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:20px 24px;margin-bottom:24px;">
      <h2 style="margin:0 0 2px;font-size:18px;color:#0d47a1;">
        {index_data["label"]}
        <span style="font-size:13px;color:#757575;font-weight:normal;">({index_data["ticker"]})</span>
      </h2>
      <p style="margin:0 0 12px;font-size:11px;color:#9e9e9e;">As of {index_data["date"]}</p>
      <p style="margin:0 0 10px;font-size:24px;font-weight:700;color:#212121;">{index_data["current"]}</p>
      <table style="border-collapse:collapse;width:100%;max-width:420px;margin-bottom:16px;">
        {comp_rows}
      </table>
      {news_section}
      <h3 style="{_H3}">YTD Performance</h3>
      {chart_tag}
    </div>"""


def build_html_email(stock_data_list: list, date_str: str, timestamp_str: str,
                     index_data: dict = None, filing_days: int = 30) -> tuple:
    """Return (html_str, index_chart_png_bytes)."""
    cards = "".join(_stock_card(s, filing_days) for s in stock_data_list)
    summary = _executive_summary(stock_data_list)
    index_html = _index_section(index_data) if index_data else ""
    chart_png = _index_chart_png(index_data["ytd_history"]) if index_data else b""
    html = (
        _TEMPLATE
        .replace("{date_str}", date_str)
        .replace("{executive_summary}", summary)
        .replace("{cards}", cards)
        .replace("{index_section}", index_html)
        .replace("{timestamp_str}", timestamp_str)
    )
    return html, chart_png
