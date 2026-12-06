---
name: crypto-risk
description: >-
  Risk Manager for crypto. Checks every proposed order against the user's limits and blocks anything over them: max loss per trade, daily loss limit, cooldown after losing streaks, max open positions, one position per coin, max leverage, liquidation beyond the stop, margin cap, minimum reward:risk and a stale-price check. Use when the user says "check my risk", "kya ye theek hai", "am I over my limit", "risk check", or before any order.
argument-hint: "[limits]"
---

# crypto-risk

```bash
python "${CLAUDE_SKILL_DIR}/check.py"            # checks trader/orders.json
python "${CLAUDE_SKILL_DIR}/check.py" --no-live  # skip the live price check
python "${CLAUDE_SKILL_DIR}/check.py" limits     # the limits and today's status
```

- Limits come from `trader/config.json`: `account_usdt`, `risk_per_trade_pct`,
  `daily_loss_limit_pct`, `max_losses_in_a_row`, `max_open_positions`, `max_leverage`,
  `max_margin_pct`, `min_reward_risk`.
- Today's losses and open positions come from `trader/state/broker.json` (crypto-broker).
  The day resets at 00:00 UTC (05:00 PKT).
- Verdicts are saved in `trader/state/risk.json`; crypto-broker shows READY only for a PASS
  from today that matches the order exactly. Exit code 1 = at least one FAIL.

## How to answer
PASS or FAIL per order with every reason, in plain words. Never suggest raising a limit
to make a trade pass. If the user wants to change a limit, they edit config themselves and
you mention what changes.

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
