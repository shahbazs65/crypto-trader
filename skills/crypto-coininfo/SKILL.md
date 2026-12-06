---
name: crypto-coininfo
description: >-
  Coin fundamentals check. Reads CoinGecko's free data for a coin: market cap and rank, fully diluted value, circulating vs total supply, FDV to market cap (dilution from future unlocks), volume to market cap (liquidity), distance from the all-time high, 7d and 30d change, and flags heavy dilution, thin trading or tiny caps in plain words. Use when the user asks "ye coin kaisa hai", "is this coin safe", "tokenomics", "market cap kya hai", "compare SOL and SUI".
argument-hint: "COIN | compare A B C"
---

# crypto-coininfo

```bash
python "${CLAUDE_SKILL_DIR}/coininfo.py" SOL
python "${CLAUDE_SKILL_DIR}/coininfo.py" compare SOL AVAX SUI
```

- Common coins map to CoinGecko ids built in; others are searched by symbol (highest rank
  wins). Wrong coin? Set `"coin_ids": {"XYZ": "coingecko-id"}` in config.
- CoinGecko's free API is rate-limited; a few coins at a time is fine.
- Output: `trader/coininfo.json`.

## How to answer
Size, supply and the flags, briefly. Heavy dilution and thin liquidity matter most for
trading: say what they mean (unlock sell pressure, slippage, wicks). Facts, not a price call.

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
