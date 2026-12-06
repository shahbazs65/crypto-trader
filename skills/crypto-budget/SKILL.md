---
name: crypto-budget
description: >-
  Budget Manager for crypto. Sizes the position from the exit plan so a stop-out costs only the allowed amount: quantity = max loss / (stop distance + fees), rounded down to the Binance or MEXC lot step, with margin, leverage and the exchange minimums checked; MEXC futures also in contracts. Use when the user says "kitni quantity", "how much should I buy", "position size", "size it", "kitne paise lagaun".
argument-hint: "[--risk-usdt 1] [--account 100] [--leverage 3]"
---

# crypto-budget

```bash
python "${CLAUDE_SKILL_DIR}/size.py" plan [--risk-usdt 1.5] [--account 200] [--leverage 3] [--type limit|market]
python "${CLAUDE_SKILL_DIR}/size.py" show
```

- Reads `trader/plan.json` (crypto-exit). Max loss = `account_usdt` x `risk_per_trade_pct`.
- Margin is capped at `max_margin_pct` of the account; spot is capped at the cash.
- If the size rounds below the exchange minimum it refuses and says why: do not force it.
- Output: `trader/orders.json` (crypto-risk checks it next).

## How to answer
One ticket: quantity (and contracts on MEXC futures), value, margin, leverage, the loss if
the stop hits and the gain if the target hits, both in USDT. Next: `/crypto-risk`.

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
