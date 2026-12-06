---
name: crypto-entry
description: >-
  Entry Timer for crypto. Watches one Binance or MEXC setup candle by candle and says TRIGGERED, WAITING or TOO LATE (do not chase): breakout of the recent high/low on volume, opening-range break after 00:00 UTC, pullback to EMA20 in a trend, or a close past a price the user names. Use when the user says "kab enter karun", "when do I get in", "watch BTC for a breakout", "has it triggered", "time my entry".
argument-hint: "SYMBOL --setup breakout|orb|pullback|level"
---

# crypto-entry

```bash
python "${CLAUDE_SKILL_DIR}/entry.py" check SYMBOL --setup breakout|orb|pullback|level
              [--side long|short] [--level 68500] [--interval 5m] [--chase 1.5]
python "${CLAUDE_SKILL_DIR}/entry.py" watch SYMBOL ... [--every 30] [--until "2026-12-06 18:00"]
python "${CLAUDE_SKILL_DIR}/entry.py" watchlist [--setup breakout] [--interval 15m]
```

- Judges closed candles only. A trigger older than `--max-age` candles (3) is stale.
- TOO LATE = price already ran more than `--chase` % past the level: tell the user not to chase.
- `watch` loops until triggered (console bell, and a phone push if `ntfy_topic` is set).
  It runs in the foreground: start it only when the user wants to wait, or suggest they run it
  themselves in a terminal.
- Short setups need `--market futures`. Output: `trader/entry.json` (crypto-exit reads it).

## How to answer
State the status in one line, the level, and the distance. On TRIGGERED, the next step is
always `/crypto-exit` (stop and target BEFORE entering), never "buy now".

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
