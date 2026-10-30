#!/usr/bin/env python3
"""Check SGD buy rate from MB Bank and alert via Telegram if it hits the threshold."""
import urllib.request
import urllib.parse
import json
import os
import sys
from datetime import date, timedelta

# ── Config (từ env vars) ──────────────────────────────────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID   = os.environ.get("CHAT_ID",   "")
THRESHOLD = int(os.environ.get("THRESHOLD", 0))  # alert if SGD buy_bank_transfer >= this value
# ─────────────────────────────────────────────────────────────────────────────

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)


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
        # map sang tên field cũ để phần xử lý bên dưới không phải đổi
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


def get_sgd_rate(target_date=None):
    explicit_date = target_date is not None
    target_date = target_date or date.today().strftime("%Y-%m-%d")

    data = call_api(target_date)
    # không truyền ngày mà hôm nay chưa có tỷ giá → lấy hôm qua
    if not explicit_date and "SGD" not in data:
        target_date = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        data = call_api(target_date)

    return data.get("SGD"), target_date


def send_telegram(message, bot_token=None, chat_id=None):
    bot_token = bot_token or BOT_TOKEN
    chat_id = chat_id or CHAT_ID
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML",
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def main():
    import argparse
    parser = argparse.ArgumentParser(description="SGD rate alert via Telegram")
    parser.add_argument("--bot-token",  default=BOT_TOKEN, required=not BOT_TOKEN, help="Telegram bot token (hoặc env BOT_TOKEN)")
    parser.add_argument("--chat-id",    default=CHAT_ID,   required=not CHAT_ID,   help="Telegram chat ID (hoặc env CHAT_ID)")
    parser.add_argument("--threshold",  default=THRESHOLD, required=not THRESHOLD, type=int, help="Ngưỡng cảnh báo VND (hoặc env THRESHOLD)")
    parser.add_argument("--date",       default=None,      help="Ngày YYYY-MM-DD (mặc định: hôm nay)")
    args = parser.parse_args()

    bot_token = args.bot_token
    chat_id   = args.chat_id
    threshold = args.threshold

    try:
        sgd, target_date = get_sgd_rate(args.date)
    except Exception as e:
        print(f"Lỗi khi lấy tỷ giá: {e}", file=sys.stderr)
        sys.exit(1)

    if sgd is None:
        print("Không tìm thấy dữ liệu SGD.", file=sys.stderr)
        sys.exit(1)

    buy_rate = sgd.get("buy_bank_transfer")
    if buy_rate is None:
        print("Không có giá mua chuyển khoản SGD.", file=sys.stderr)
        sys.exit(1)

    buy_rate = float(buy_rate)
    print(f"SGD mua CK hôm nay ({target_date}): {buy_rate:,.0f} VND (ngưỡng: {threshold:,})")

    if buy_rate >= threshold:
        message = (
            f"🔔 <b>Cảnh báo tỷ giá SGD</b>\n\n"
            f"Giá mua SGD hôm nay là: <b>{buy_rate:,.0f} VND</b>\n"
            f"Ngưỡng cảnh báo: {threshold:,} VND\n"
            f"Ngày: {target_date}"
        )
        try:
            send_telegram(message, bot_token, chat_id)
            print(f"✅ Đã gửi Telegram alert (giá {buy_rate:,.0f} >= ngưỡng {threshold:,})")
        except Exception as e:
            print(f"Lỗi gửi Telegram: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        print(f"⏸️  Chưa đạt ngưỡng, không gửi alert ({buy_rate:,.0f} < {threshold:,})")


if __name__ == "__main__":
    main()
