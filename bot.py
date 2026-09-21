"""Telegram bot that alerts subscribers when a specific Trenitalia train goes on sale.

Polls the (unofficial) lefrecce.it search API every few minutes and broadcasts
a message to every subscriber when the target train's status becomes SALEABLE.
Configuration comes from environment variables, see .env.example.
"""
import json
import logging
import os
import time
from pathlib import Path

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("train-alert")

TOKEN = os.environ["TELEGRAM_TOKEN"]
TRAIN_NUMBER = os.environ["TRAIN_NUMBER"]
DEPARTURE_ID = int(os.environ["DEPARTURE_STATION_ID"])
ARRIVAL_ID = int(os.environ["ARRIVAL_STATION_ID"])
DEPARTURE_TIME = os.environ["DEPARTURE_TIME"]          # e.g. 2026-05-21T22:00:00.000
CHECK_INTERVAL = int(os.environ.get("CHECK_INTERVAL", "300"))
MAX_ALERTS = int(os.environ.get("MAX_ALERTS", "5"))
INTERCITY_ONLY = os.environ.get("INTERCITY_ONLY", "false").lower() in ("1", "true", "yes")
SUBSCRIBERS_FILE = Path(os.environ.get("SUBSCRIBERS_FILE", "subscribers.json"))

TG_API = f"https://api.telegram.org/bot{TOKEN}"
SEARCH_URL = "https://www.lefrecce.it/Channels.Website.BFF.WEB/website/ticket/solutions"
LONG_POLL_SECONDS = 25

MSG_WELCOME = ("Subscribed! I'll message you when train {train} goes on sale.\n"
               "/check shows the latest status, /stop unsubscribes.")
MSG_ON_SALE = "🚨 Tickets for train {train} are on sale, go buy yours now!"


# ---------------------------------------------------------------- subscribers

def load_subscribers():
    if SUBSCRIBERS_FILE.exists():
        return set(json.loads(SUBSCRIBERS_FILE.read_text()))
    return set()


def save_subscribers(subs):
    SUBSCRIBERS_FILE.write_text(json.dumps(sorted(subs)))


# ------------------------------------------------------------------- telegram

def send(chat_id, text):
    try:
        requests.post(f"{TG_API}/sendMessage",
                      json={"chat_id": chat_id, "text": text}, timeout=10)
    except requests.RequestException as exc:
        log.warning("Could not message %s: %s", chat_id, exc)


def get_updates(offset):
    """Long-poll Telegram: returns (updates, next_offset). Blocks up to LONG_POLL_SECONDS."""
    try:
        r = requests.get(f"{TG_API}/getUpdates",
                         params={"offset": offset, "timeout": LONG_POLL_SECONDS},
                         timeout=LONG_POLL_SECONDS + 5)
        updates = r.json().get("result", [])
    except (requests.RequestException, ValueError) as exc:
        log.warning("getUpdates failed: %s", exc)
        time.sleep(5)
        return [], offset
    if updates:
        offset = updates[-1]["update_id"] + 1
    return updates, offset


# ------------------------------------------------------------------ trenitalia

def check_train_status():
    """Return the target train's status string, 'not found', or 'error'."""
    payload = {
        "departureLocationId": DEPARTURE_ID,
        "arrivalLocationId": ARRIVAL_ID,
        "departureTime": DEPARTURE_TIME,
        "adults": 1,
        "children": 0,
        "criteria": {
            "frecceOnly": False, "regionalOnly": False, "intercityOnly": INTERCITY_ONLY,
            "tourismOnly": False, "noChanges": False,
            "order": "DEPARTURE_DATE", "offset": 0, "limit": 20,
        },
        "advancedSearchRequest": {"bestFare": False, "bikeFilter": False,
                                  "forwardDiscountCodes": []},
    }
    headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
               "Accept": "application/json"}
    try:
        r = requests.post(SEARCH_URL, headers=headers, json=payload, timeout=20)
        r.raise_for_status()
        for item in r.json().get("solutions", []):
            solution = item.get("solution", {})
            trains = solution.get("trains", [])
            if trains and trains[0].get("name") == TRAIN_NUMBER:
                return solution.get("status", "unknown")
        return "not found"
    except (requests.RequestException, ValueError) as exc:
        log.warning("Trenitalia check failed: %s", exc)
        return "error"


# ----------------------------------------------------------------------- main

def handle_message(message, subs, status):
    chat_id = message.get("chat", {}).get("id")
    text = (message.get("text") or "").strip().split("@")[0]
    if chat_id is None:
        return

    if text == "/stop":
        subs.discard(chat_id)
        save_subscribers(subs)
        send(chat_id, "Unsubscribed. Send /start to subscribe again.")
        return

    if chat_id not in subs:
        subs.add(chat_id)
        save_subscribers(subs)
        log.info("New subscriber (%d total)", len(subs))
        send(chat_id, MSG_WELCOME.format(train=TRAIN_NUMBER))

    if text == "/check":
        if status == "SALEABLE":
            send(chat_id, MSG_ON_SALE.format(train=TRAIN_NUMBER))
        else:
            send(chat_id, f"Train {TRAIN_NUMBER} status: {status} "
                          f"(checked at most {CHECK_INTERVAL // 60} min ago).")


def main():
    subs = load_subscribers()
    offset = 0
    alerts_sent = 0
    status = None
    next_check = 0.0

    log.info("Monitoring train %s, %d subscribers", TRAIN_NUMBER, len(subs))
    while True:
        if time.monotonic() >= next_check:
            status = check_train_status()
            log.info("Train %s status: %s", TRAIN_NUMBER, status)
            if status == "SALEABLE":
                if alerts_sent < MAX_ALERTS:
                    for chat_id in subs:
                        send(chat_id, MSG_ON_SALE.format(train=TRAIN_NUMBER))
                    alerts_sent += 1
                    log.info("Alert %d/%d sent to %d users", alerts_sent, MAX_ALERTS, len(subs))
            elif status not in ("error", "not found"):
                alerts_sent = 0   # sales closed again: re-arm the alerts
            next_check = time.monotonic() + CHECK_INTERVAL

        updates, offset = get_updates(offset)
        for update in updates:
            if "message" in update:
                handle_message(update["message"], subs, status)


if __name__ == "__main__":
    main()
