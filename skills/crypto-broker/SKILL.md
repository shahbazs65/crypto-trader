---
name: crypto-broker
description: >-
  Order desk for crypto, paper trading by default. Shows each order as a plain ticket with step-by-step instructions to place it yourself in the Binance or MEXC app, records the user's explicit yes, opens paper trades with real prices, tracks open positions and live P/L, auto-closes paper trades at the stop or target, records real fills and closes, and keeps the trade log the risk manager uses. It never connects to an exchange account and never places a real order. Use when the user says "place the order", "buy it", "paper trade", "positions dikhao", "close my trade", "trade log", "P/L kya hai".
argument-hint: "show | approve | paper | placed | positions | close | log"
---

# crypto-broker

This skill cannot place a real order: it has no API keys and never asks for them. Real
orders are placed by the user in the exchange app, using the ticket.

```bash
python "${CLAUDE_SKILL_DIR}/ticket.py" show
python "${CLAUDE_SKILL_DIR}/ticket.py" approve --index 1 --reply "<the user's exact words>"
python "${CLAUDE_SKILL_DIR}/ticket.py" paper --index 1 [--price 68510]
python "${CLAUDE_SKILL_DIR}/ticket.py" placed --index 1 --price 68510 [--qty 0.003]
python "${CLAUDE_SKILL_DIR}/ticket.py" positions
python "${CLAUDE_SKILL_DIR}/ticket.py" close --symbol BTCUSDT [--price 69900] [--reason target]
python "${CLAUDE_SKILL_DIR}/ticket.py" log
```

## Gates (every order, every time)
1. crypto-risk PASSED this exact order today (`show` says READY).
2. The user typed a clear yes for THIS order in chat. Pass their exact words to `approve`
   (`yes`, `haan`, `ji`, `g`, `ok`). A reply with doubt (`but`, `wait`, `nahi`, `?`) or another
   coin's name is refused. Never write the yes yourself; never approve on their behalf.
3. Paper (`paper`) is the default (`"paper": true` in config). For real money the user
   places the order in the app, then you record it with `placed` and the fill price.

`positions` checks paper trades against 1-minute candles since opening and closes them at
the stop or target. `close` records a manual close, paper or real; the P/L feeds the daily
limit in crypto-risk.

## Never
- Ask for, read, store or repeat API keys, passwords or 2FA codes.
- Suggest an order bigger than the ticket, or skipping the stop-loss.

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
