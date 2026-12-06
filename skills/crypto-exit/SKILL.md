---
name: crypto-exit
description: >-
  Exit Planner for crypto. Sets the stop-loss and take-profit before entering: stop by ATR, percent, swing low/high, the entry range or a price; target by reward:risk multiple, percent or price. Counts fees, estimates the futures liquidation price at the chosen leverage and refuses a plan where liquidation comes before the stop. Use when the user says "stop loss kahan", "where should my stop be", "set target", "exit plan", "TP SL batao".
argument-hint: "SYMBOL --entry X --stop atr:1.5 --target r:2 [--leverage 3]"
---

# crypto-exit

```bash
python "${CLAUDE_SKILL_DIR}/exit.py" plan [SYMBOL] [--side long|short] [--entry 68500]
              [--stop atr:1.5|pct:2|price:67200|swing|range] [--target r:2|pct:4|price:71000]
              [--target2 r:3] [--leverage 3] [--interval 15m]
python "${CLAUDE_SKILL_DIR}/exit.py" show
```

- With no SYMBOL/entry it uses `trader/entry.json` (the trigger price) from crypto-entry,
  or the live price.
- Leverage defaults to `default_leverage`; above `max_leverage` is refused.
- Prices are rounded to the exchange tick size. Output: `trader/plan.json`.

## How to answer
Show entry, stop (%), target (%), reward:risk after fees and the break-even win rate. For
futures show the liquidation estimate and how much closer the stop is. Repeat any warning.
Default to `atr:1.5` / `r:2` unless the user says otherwise. A stop is a plan, not a
guarantee: wicks and fast markets can fill past it. Next: `/crypto-timemachine`, then
`/crypto-budget`.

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
