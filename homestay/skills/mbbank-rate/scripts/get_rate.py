#!/usr/bin/env python3
"""Get USD and SGD exchange rates from MB Bank (public API, no API key needed)."""
import urllib.request
import urllib.parse
import json
import sys
import argparse
from datetime import date, timedelta

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)

CURRENCIES = {"USD", "SGD"}


API_URL = "https://www.mbbank.com.vn/mb-website/v1/exchange-rates/rates"


def call_api(target_date):
    """Return {code: rate} for one date, keeping only currencies that have data."""
    qs = urllib.parse.urlencode({"type": "fx", "languageCode": "vi", "date": target_date})
    req = urllib.request.Request(
        f"{API_URL}?{qs}",
        headers={
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
            "Referer": "https://www.mbbank.com.vn/ExchangeRate",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())

    base = data.get("base") or {}
    if base.get("code") not in (0, None):
        raise RuntimeError(f"MB Bank API: {base.get('messageCode')} {base.get('message')}")

    result = {}
    for item in (data.get("content") or {}).get("fx") or []:
        # map sang tên field cũ để output (kể cả --json) giữ nguyên format
        rate = {
            "code": item.get("currencyCode"),
            "buy_cash": item.get("buyCash"),
            "buy_bank_transfer": item.get("buyBankTransfer"),
            "sell_cash": item.get("sellCash"),
            "sell_bank_transfer": item.get("sellBankTransfer"),
        }
        if any(v is not None for k, v in rate.items() if k != "code"):
            result[rate["code"]] = rate
    return result


def get_rates(target_date=None, currencies=None):
    if currencies is None:
        currencies = CURRENCIES
    explicit_date = target_date is not None
    target_date = target_date or date.today().strftime("%Y-%m-%d")

    data = call_api(target_date)
    # không truyền ngày mà hôm nay chưa có tỷ giá → lấy hôm qua
    if not explicit_date and not any(c in data for c in currencies):
        target_date = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        data = call_api(target_date)

    return {c: data[c] for c in currencies if c in data}, target_date


def fmt(val):
    if val is None:
        return "—"
    return f"{float(val):,.0f}"


def print_rates(rates, target_date, output_format="text"):
    if output_format == "json":
        print(json.dumps({"date": target_date, "rates": rates}, ensure_ascii=False, indent=2))
        return

    if output_format == "tg":
        lines = [f"*Tỷ giá MB Bank — {target_date}*"]
        for code, r in rates.items():
            lines.append(
                f"  {code}: mua CK `{fmt(r.get('buy_bank_transfer'))}` | "
                f"bán `{fmt(r.get('sell_bank_transfer'))}` VND"
            )
        print("\n".join(lines))
        return

    # default plain text
    print(f"Tỷ giá MB Bank — {target_date}")
    for code, r in rates.items():
        print(
            f"  {code}: "
            f"mua CK={fmt(r.get('buy_bank_transfer'))} | "
            f"bán={fmt(r.get('sell_bank_transfer'))} VND"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Get MB Bank exchange rates for USD and SGD")
    parser.add_argument("date", nargs="?", help="Date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--currencies", nargs="+", default=list(CURRENCIES), help="Currency codes (default: USD SGD)")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--tg", action="store_true", help="Telegram-friendly Markdown output")
    args = parser.parse_args()

    fmt_mode = "json" if args.json else ("tg" if args.tg else "text")

    try:
        rates, d = get_rates(args.date, set(args.currencies))
        print_rates(rates, d, fmt_mode)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
