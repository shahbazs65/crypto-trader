---
name: crypto-scanner
description: >-
  Chart Scanner for crypto. Scans the most traded Binance or MEXC USDT pairs (spot or USDT-M futures) for setups on closed candles: breakouts and breakdowns on volume, bull flags, oversold bounces and overbought fades, and opening-range breaks after the 00:00 UTC daily open. Use when the user says "scan", "find setups", "which coins are breaking out", "koi coin batao", "scanner chalao", "top movers", or wants a watchlist.
argument-hint: "[--interval 15m] [--setups breakout,flag]"
---

# crypto-scanner

Finds charts that match a rule. A hit is a chart to look at, not a coin to buy.

```bash
python "${CLAUDE_SKILL_DIR}/scan.py" universe [--top 60] [--min-volume 5000000]
python "${CLAUDE_SKILL_DIR}/scan.py" scan [--interval 15m] [--setups breakout,breakdown,flag,bounce,fade,orb]
                                          [--symbols BTC,ETH,SOL] [--side long|short|both] [--watch 5]
```

- `universe` saves the most traded USDT pairs (stablecoin pairs and leveraged tokens
  excluded) to `trader/universe.json`; `scan` reuses it (`--fresh` rebuilds).
- Setups use CLOSED candles only. `breakdown` and `fade` are short setups: futures only.
- `--watch N` adds the best N hits to `trader/watchlist.json` (used by entry, news, alerts).
- Output: `trader/scan.json`.

## How to answer
1. Run `scan` (default 15m; 5m for fast scalps, 1h/4h for swings).
2. Show the table, best volume first. Say in one line what each setup means.
3. Suggest the next step for the 1-3 best: `/crypto-funding` (crowded?), `/crypto-entry`
   (time it), `/crypto-timemachine` (odds). No hits is a normal answer.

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
