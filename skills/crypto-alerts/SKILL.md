---
name: crypto-alerts
description: >-
  Price Alerts for crypto. Rings once when a Binance or MEXC price goes above or below a level, moves a set percent, or a futures funding payment is near; can load the stop and target from the exit plan. Rings with a console bell and an optional phone push through ntfy.sh. Use when the user says "alert lagao", "tell me when BTC hits 70k", "notify me", "set an alarm", "stop pe alert".
argument-hint: "add SYMBOL above|below|move|funding VALUE"
---

# crypto-alerts

```bash
python "${CLAUDE_SKILL_DIR}/alerts.py" add BTCUSDT above 70000
python "${CLAUDE_SKILL_DIR}/alerts.py" add ETHUSDT below 3200
python "${CLAUDE_SKILL_DIR}/alerts.py" add SOLUSDT move 5        # 5% from now, either way
python "${CLAUDE_SKILL_DIR}/alerts.py" add BTCUSDT funding 30    # 30 min before funding (futures)
python "${CLAUDE_SKILL_DIR}/alerts.py" from-plan                 # stop + target from trader/plan.json
python "${CLAUDE_SKILL_DIR}/alerts.py" list | remove 2 | reset | check
python "${CLAUDE_SKILL_DIR}/alerts.py" watch [--every 30]
```

- Rules live in `trader/alerts.json`; each rings once (`reset` clears the rung ones).
- Phone push: the user installs the free ntfy app, subscribes to a hard-to-guess topic
  name, and puts it in config as `"ntfy_topic"`. Only then does anything leave the computer.
- `watch` runs in the foreground until every alert has rung; suggest the user runs it in its
  own terminal window (the `run.bat` menu has it).

## How to answer
Confirm each alert in one line. If a price alert would ring immediately (price already past
it), say so.

## Before you run anything

- The scripts are plain Python 3.8+ (standard library only, nothing to install) and read
  **public** Binance / MEXC market data. No API keys, no account access, no orders.
- Run them **on the user's own computer** (Claude desktop / Claude Code), from the user's work
  folder (default `Documents\CryptoTraderSkills`) so they share the `trader\` folder. Exchange
  APIs are usually blocked inside cloud sandboxes. On Windows the command is `python`
  (or `py`), on Mac/Linux `python3`.
- `${CLAUDE_SKILL_DIR}` is this skill's folder. Settings live in `trader\config.json`
  (exchange `binance`|`mexc`, market `futures`|`spot`, account size, limits). Any command takes
  `--exchange` and `--market` to override.
- Times are shown in Pakistan time (PKT, UTC+5) and UTC. Crypto's daily candle opens at
  00:00 UTC = 05:00 PKT.
- Talk to the user in their language (Roman Urdu is fine), keep it short and plain.
- Never promise profit. Every number here comes from past candles.
