---
name: crypto-timemachine
description: >-
  Time Machine for crypto trades. Before risking money, replays the planned trade 10,000 times on paths built from the coin's own recent Binance or MEXC candles, plus every past candle entered the same way, and reports how often the target vs the stop hits first, the average result in R after fees and a verdict (EDGE, SLIGHT EDGE, COIN FLIP, NEGATIVE). Use when the user asks "chances kya hain", "what are the odds", "is this trade worth it", "backtest this", "simulate".
argument-hint: "[--symbol X --entry --stop --target] [--horizon 48]"
---

# crypto-timemachine

```bash
python "${CLAUDE_SKILL_DIR}/timemachine.py" run                    # uses trader/plan.json
python "${CLAUDE_SKILL_DIR}/timemachine.py" run --symbol SOLUSDT --side long --entry 180 --stop 176
                       --target 188 [--interval 15m] [--horizon 48] [--replays 10000] [--bars 1000]
```

- Simulation: block bootstrap (6-candle blocks, order kept) from the last `--bars` closed
  candles. A candle touching both stop and target counts as the stop (conservative).
- History: every past candle entered at its close with the same % stop/target.
- Verdict compares the win rate of decided paths to the break-even rate from reward:risk
  after fees. Output: `trader/timemachine.json`.

## How to answer
Give the three percentages, the average R and the verdict in plain words. If NEGATIVE or
COIN FLIP, say so directly and suggest changing the stop/target or skipping. Always add: these
odds come from past candles; news can break them.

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
