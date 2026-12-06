---
name: crypto-funding
description: >-
  Futures crowding check for crypto. For Binance or MEXC USDT-M perpetuals reads the funding rate and its 7-day average, open interest change over 24h, the share of accounts long vs short and the 24h price change, then says in plain words whether longs or shorts are crowded, paying, or getting squeezed; can scan the most traded futures for extreme funding. Use when the user asks "funding kya hai", "is it overcrowded", "long ya short", "squeeze aayega", "open interest", or before a futures trade.
argument-hint: "SYMBOL [SYMBOL ...] | scan"
---

# crypto-funding

```bash
python "${CLAUDE_SKILL_DIR}/funding.py" BTCUSDT ETHUSDT
python "${CLAUDE_SKILL_DIR}/funding.py" scan [--top 40] [--show 15]
```

- Funding: positive = longs pay shorts. 0.01% per 8h is the usual base; 0.05%+ is hot.
- Open interest history and long/short accounts come from Binance; MEXC gives funding and
  the current open interest only.
- Output: `trader/funding.json`.

## How to answer
Funding now (and per year), the crowd, open interest change, then the reads. Crowding is
context for risk and timing, not a trade signal by itself: a crowded long can keep rising
before it flushes.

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
