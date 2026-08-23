import argparse
import os
import smtplib
import sys
from datetime import datetime
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

import pytz
import yaml
from dotenv import load_dotenv

from email_renderer import build_html_email
from fetchers import fetch_index_data, fetch_stock_data


def load_config(require_email: bool = True) -> dict:
    with open(Path(__file__).with_name("params.yaml"), "r") as f:
        config = yaml.safe_load(f)

    load_dotenv()
    if require_email:
        for key in ("GMAIL_SENDER", "GMAIL_RECIPIENT", "GMAIL_APP_PASSWORD"):
            if not os.environ.get(key):
                raise RuntimeError(f"Missing env variable: {key}")
    config["sender"] = os.environ.get("GMAIL_SENDER", "")
    config["recipient"] = os.environ.get("GMAIL_RECIPIENT", "")
    config["password"] = os.environ.get("GMAIL_APP_PASSWORD", "")
    return config


def send_email(html_body: str, chart_png: bytes, config: dict, date_str: str):
    # multipart/related lets the HTML reference the chart through cid:
    related = MIMEMultipart("related")
    related["Subject"] = config["email"]["subject"].format(date=date_str)
    related["From"] = config["sender"]
    related["To"] = config["recipient"]
    related.attach(MIMEText(html_body, "html"))

    if chart_png:
        img_part = MIMEImage(chart_png, "png")
        img_part.add_header("Content-ID", "<index_chart>")
        img_part.add_header("Content-Disposition", "inline", filename="index_chart.png")
        related.attach(img_part)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(config["sender"], config["password"])
            server.sendmail(config["sender"], config["recipient"], related.as_string())
    except smtplib.SMTPAuthenticationError:
        raise RuntimeError("Gmail authentication failed. Check GMAIL_APP_PASSWORD.")
    except Exception as e:
        raise RuntimeError(f"Failed to send email: {e}")


def main():
    parser = argparse.ArgumentParser(description="Email a daily US stock summary.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Fetch data and write the email to a file instead of sending it.")
    parser.add_argument("--out", default="preview.html",
                        help="Output path for --dry-run (default: preview.html)")
    args = parser.parse_args()

    config = load_config(require_email=not args.dry_run)
    settings = config["settings"]
    tz = pytz.timezone(settings["timezone"])
    now = datetime.now(tz)
    date_str = now.strftime("%d %b %Y")
    timestamp_str = now.strftime("%H:%M")
    feeds = config.get("news_feeds", [])

    print(f"Fetching data for {len(config['stocks'])} stock(s)...")
    stock_data_list = []
    for stock in config["stocks"]:
        print(f"  → {stock.get('label', stock['ticker'])} ({stock['ticker']})")
        stock_data_list.append(fetch_stock_data(stock, settings, feeds, tz))

    index_cfg = config.get("index", {})
    print(f"Fetching {index_cfg.get('label', 'index')} data...")
    index_data = fetch_index_data(index_cfg, tz) if index_cfg else None

    print("Building email...")
    html, chart_png = build_html_email(
        stock_data_list, date_str, timestamp_str,
        index_data=index_data,
        filing_days=settings.get("max_filing_age_days", 30),
    )

    if args.dry_run:
        Path(args.out).write_text(html)
        if chart_png:
            Path(args.out).with_suffix(".chart.png").write_bytes(chart_png)
        print(f"Dry run: wrote {args.out} ({len(html):,} bytes). No email sent.")
        return

    print("Sending email...")
    send_email(html, chart_png, config, date_str)
    print(f"Done. Email sent to {config['recipient']} at {timestamp_str} ET.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
