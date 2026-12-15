#!/usr/bin/env python3
"""Telegram bot: reply to /price, /sgd and /date <ngày> with MB Bank exchange rates (USD, SGD, EUR)."""
import urllib.request
import urllib.parse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta

# ── Config ────────────────────────────────────────────────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
THRESHOLD = int(os.environ.get("THRESHOLD", 20600))
PRICE_CODES = ("USD", "SGD", "EUR")  # các đồng hiện trong /price và /date
# ─────────────────────────────────────────────────────────────────────────────

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)


# ── MB Bank ───────────────────────────────────────────────────────────────────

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
        # map sang tên field cũ để phần hiển thị không phải đổi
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


def fetch_rates(currencies=("USD", "SGD")):
    target_date = date.today().strftime("%Y-%m-%d")
    data = call_api(target_date)
    # fallback về hôm qua nếu MB Bank chưa cập nhật tỷ giá hôm nay
    if not any(c in data for c in currencies):
        target_date = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        data = call_api(target_date)

    return {c: data[c] for c in currencies if c in data}, target_date


def fmt(val):
    if val is None:
        return "—"
    return f"{float(val):,.0f}"


# ── Telegram API ──────────────────────────────────────────────────────────────

def tg(method, **params):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    payload = json.dumps(params).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def send(chat_id, text):
    tg("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML")


def get_updates(offset=None, timeout=30):
    params = {"timeout": timeout, "allowed_updates": ["message"]}
    if offset is not None:
        params["offset"] = offset
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout + 5) as r:
        return json.loads(r.read())


# ── Command handlers ──────────────────────────────────────────────────────────

def format_price(rates, d):
    lines = [f"💱 <b>Tỷ giá MB Bank — {d}</b>\n"]
    for code in PRICE_CODES:
        r = rates.get(code)
        if r:
            lines.append(
                f"<b>{code}</b>: mua CK <b>{fmt(r.get('buy_bank_transfer'))}</b> | "
                f"bán <b>{fmt(r.get('sell_bank_transfer'))}</b> VND"
            )
    return "\n".join(lines)


def parse_date(s):
    """Nhận 29/10/2026, 29/10 (năm nay), 29-10-2026 hoặc 2026-10-29."""
    for f in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    try:
        return datetime.strptime(f"{s}/{date.today().year}", "%d/%m/%Y").date()
    except ValueError:
        return None


def handle_price(chat_id, args):
    try:
        rates, d = fetch_rates(PRICE_CODES)
    except Exception as e:
        send(chat_id, f"❌ Lỗi khi lấy tỷ giá: {e}")
        return
    send(chat_id, format_price(rates, d))


def handle_date(chat_id, args):
    usage = "Dùng: <code>/date 29/10/2026</code> hoặc <code>/date 29/10</code>"
    d = parse_date(args[0]) if args else None
    if not d:
        send(chat_id, f"❌ Ngày không hợp lệ. {usage}")
        return
    if d > date.today():
        send(chat_id, "❌ Không lấy được tỷ giá của ngày trong tương lai.")
        return

    d_str = d.strftime("%Y-%m-%d")
    try:
        data = call_api(d_str)
    except Exception as e:
        send(chat_id, f"❌ Lỗi khi lấy tỷ giá: {e}")
        return

    rates = {c: data[c] for c in PRICE_CODES if c in data}
    if not rates:
        send(chat_id, f"❌ MB Bank không có tỷ giá ngày {d_str}.")
        return
    send(chat_id, format_price(rates, d_str))


def handle_sgd(chat_id, args):
    try:
        rates, d = fetch_rates(("SGD",))
    except Exception as e:
        send(chat_id, f"❌ Lỗi khi lấy tỷ giá: {e}")
        return

    r = rates.get("SGD")
    if not r:
        send(chat_id, "❌ Không tìm thấy dữ liệu SGD.")
        return

    buy = float(r.get("buy_bank_transfer") or 0)
    sell = float(r.get("sell_bank_transfer") or 0)
    status = "🟢 ĐÃ QUA ngưỡng!" if buy >= THRESHOLD else f"🔴 Chưa đạt ngưỡng {THRESHOLD:,}"

    msg = (
        f"🇸🇬 <b>SGD — {d}</b>\n\n"
        f"Mua CK: <b>{fmt(buy)}</b> VND\n"
        f"Bán:    <b>{fmt(sell)}</b> VND\n\n"
        f"Ngưỡng: {THRESHOLD:,} VND\n"
        f"{status}"
    )
    send(chat_id, msg)


# ── Main loop ─────────────────────────────────────────────────────────────────

COMMANDS = {
    "/price": handle_price,
    "/sgd":   handle_sgd,
    "/date":  handle_date,
}

# menu gợi ý khi gõ "/" trên Telegram
MENU = [
    {"command": "price", "description": "Tỷ giá USD, SGD, EUR hôm nay"},
    {"command": "sgd",   "description": "Tỷ giá SGD và ngưỡng cảnh báo"},
    {"command": "date",  "description": "Tỷ giá theo ngày, vd: /date 29/10/2026"},
]


def main():
    if not BOT_TOKEN:
        print("BOT_TOKEN chưa được set. Dùng: BOT_TOKEN=xxx python3 bot.py", file=sys.stderr)
        sys.exit(1)

    try:
        tg("setMyCommands", commands=MENU)
    except Exception as e:
        print(f"Không set được menu lệnh: {e}", file=sys.stderr)

    print(f"🤖 Bot đang chạy... (ngưỡng SGD: {THRESHOLD:,} VND)")
    offset = None

    while True:
        try:
            resp = get_updates(offset=offset)
            for update in resp.get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                text = msg.get("text", "").strip()
                chat_id = msg.get("chat", {}).get("id")

                if not chat_id or not text:
                    continue

                # match /command or /command@botname, các phần sau là tham số
                parts = text.split()
                cmd = parts[0].split("@")[0].lower()
                handler = COMMANDS.get(cmd)
                if handler:
                    print(f"[{chat_id}] {text}")
                    handler(chat_id, parts[1:])

        except KeyboardInterrupt:
            print("\nBot đã dừng.")
            break
        except Exception as e:
            print(f"Lỗi polling: {e}", file=sys.stderr)
            time.sleep(5)


if __name__ == "__main__":
    main()
