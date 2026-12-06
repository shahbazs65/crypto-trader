---
name: crypto-news
description: >-
  Crypto News Monitor. Pulls breaking headlines from CoinDesk, Cointelegraph, Decrypt and The Block, keeps the ones about the user's coins, flags market-moving words (hack, exploit, delisting, listing, ETF, SEC, unlock, liquidation, outage) and lists watched coins moving over 5% in 24h on Binance or MEXC. Use when the user asks "any news", "kya news hai", "why is BTC dumping", "what moved SOL", or before entering a trade.
argument-hint: "[--coins BTC,ETH] [--hours 24]"
---

# crypto-news

```bash
python "${CLAUDE_SKILL_DIR}/news.py" [--coins BTC,ETH,SOL] [--hours 24] [--all] [--move-pct 5]
```

- Coins default to `trader/watchlist.json`, then `watchlist` in config, plus open positions.
- Shows only headlines not seen before; `--all` shows everything in the window.
- Feeds and extra coin names are editable in config (`news_feeds`, `coin_names`).
- Output: `trader/news.json`.

## How to answer
Lead with movers and any [!] flagged headline (hack, exploit, delisting, ETF...). One line
each, with the link. If a flagged headline hits a coin the user holds or plans to trade, say
so plainly and suggest widening the stop or waiting. A headline is not a trade.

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
