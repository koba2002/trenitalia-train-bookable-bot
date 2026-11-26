# trenitalia-train-bookable-bot

A Telegram bot that watches a specific Trenitalia train and messages everyone subscribed the moment its tickets go on sale.

I built it for a trip with **ESN Perugia**: a group of us needed seats on one particular train, tickets had not been released yet, and nobody wanted to refresh the Trenitalia website all day. Anyone who messaged the bot got added to the alert list, and when sales opened everyone got pinged at the same time.

## Features

- Checks the train's status every 5 minutes (configurable)
- Broadcasts an alert to all subscribers when the train becomes `SALEABLE`, capped at `MAX_ALERTS` repeats so it doesn't spam
- Re-arms itself if sales close and reopen
- Commands:
  - `/start` (or any message) subscribes you
  - `/check` replies with the latest known status
  - `/stop` unsubscribes you
- Uses Telegram long polling, so it replies instantly without hammering the API
- Subscribers persist in a small JSON file, so restarts don't lose anyone

## How it works

```
        every CHECK_INTERVAL                  long polling
lefrecce.it  ◀──────────────  bot.py  ──────────────▶  Telegram
  search API   status of train N  │    /start /check /stop
                                  ▼
                          subscribers.json
                                  │ status == SALEABLE
                                  ▼
                        broadcast to every subscriber
```

The bot uses the same JSON endpoint the lefrecce.it website calls when you search for a solution. It searches the route for the configured departure time and looks for the solution whose first train matches `TRAIN_NUMBER`, then reads its `status` field.

## Setup

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
2. Find the station IDs: open lefrecce.it with your browser's dev tools on the Network tab, search the route, and read `departureLocationId` and `arrivalLocationId` from the `solutions` request body.
3. Configure and run:

```bash
git clone https://github.com/koba2002/trenitalia-train-bookable-bot.git
cd trenitalia-train-bookable-bot
pip install -r requirements.txt
cp .env.example .env        # fill in token, train number, stations, time
set -a; source .env; set +a
python3 bot.py
```

For an unattended run, a `systemd` service or `tmux` session on any small server works fine.

## Configuration

| Variable | Required | Description |
|---|---|---|
| `TELEGRAM_TOKEN` | yes | Bot token from BotFather |
| `TRAIN_NUMBER` | yes | Train number as shown on the ticket, e.g. `1234` |
| `DEPARTURE_STATION_ID` | yes | lefrecce.it location ID of the departure station |
| `ARRIVAL_STATION_ID` | yes | lefrecce.it location ID of the arrival station |
| `DEPARTURE_TIME` | yes | Search time, ISO format, e.g. `2026-05-21T22:00:00.000` |
| `CHECK_INTERVAL` | no | Seconds between checks (default `300`) |
| `MAX_ALERTS` | no | How many times to repeat the on-sale alert (default `5`) |
| `INTERCITY_ONLY` | no | Restrict the search to Intercity trains (default `false`) |
| `SUBSCRIBERS_FILE` | no | Where subscriber chat IDs are stored (default `subscribers.json`) |

## Caveats

- lefrecce.it's API is **unofficial and undocumented**. It can change without notice, so the bot logs `not found` or `error` instead of crashing when the response looks unexpected.
- Anyone who finds the bot can subscribe. That was fine for a group trip; for anything wider you would want an allow-list.
- Keep the check interval polite. Five minutes was plenty to beat everyone refreshing by hand.
