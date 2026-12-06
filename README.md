# Crypto Trader Skills (Binance + MEXC)

11 Claude skills for crypto day trading on **Binance** and **MEXC**, spot and USDT-M futures.
Built from the idea of the open-source `day-trader-skill` (US stocks), rewritten for crypto:
24/7 markets, funding, leverage, liquidation, lot sizes and contracts.

- Plain Python 3.8+, standard library only. Nothing to `pip install`.
- Only **public** market data. **No API keys. Nothing here can place a real order.**
- Paper trading is the default. Real orders you place yourself in the app, from the ticket.

## Folder

```
CryptoTraderSkills\
  Start Dashboard.bat  <- double-click: the website-style dashboard (browser)
  run.bat              <- double-click: text menu for everything
  check_setup.py       <- tests internet + every exchange
  trader\config.json   <- YOUR settings (exchange, account, limits)
  trader\...           <- every skill saves its results here
  skills\crypto-*\     <- the 11 skills (SKILL.md + script)
  skill-files\*.skill  <- the same skills zipped, to add in Claude
```

## One button: Run Everything

Desktop icon **Crypto Trader** opens the dashboard. Press **Run Everything**: it checks your
positions, scans the market, and for the best setups runs entry, exit plan, the Time Machine,
funding, sizing and the risk check, plus news and alerts. The best idea that passes everything
becomes ticket 1. Type `yes` and press **Approve + Paper trade** (or place it yourself in the
app). Without the dashboard: `python autopilot.py`. Tick **Auto every 15 min** to repeat it while
the page is open.

## On your phone

Settings > Phone access = true > Save > close and restart the dashboard. Settings shows a QR
code: scan it with the phone (same WiFi), then Chrome menu > **Add to Home screen** (iPhone:
Safari > Share > Add to Home Screen). The QR holds a secret key; without it the page is locked.
The computer must be on with the dashboard running. Settings can only be changed on the computer.

## iPhone / any phone: free cloud version (no laptop needed)

GitHub runs the autopilot every 15 minutes (`.github/workflows/paper.yml`) with Auto Paper,
and publishes the results to **https://shahbazs65.github.io/crypto-trader/**. Open it in
Safari > Share > **Add to Home Screen**. Paper trades only. GitHub's computers are in the USA,
where Binance blocks access, so the cloud uses MEXC data when Binance does not answer.
Run it by hand: repo > Actions > Auto Paper > Run workflow.

## Run it on an Android phone (no laptop needed)

The phone itself becomes the server: it scans, paper-trades and updates itself from this repo.

1. Install **Termux** from F-Droid (https://f-droid.org/packages/com.termux/) - not the Play Store
   version. Optional: **Termux:Boot** (start after a phone restart) and **Termux:API**.
2. Open Termux and paste:
   ```
   curl -sL https://raw.githubusercontent.com/shahbazs65/crypto-trader/main/termux/install.sh | sh
   ```
3. Open Chrome on the phone at **http://127.0.0.1:8765** > menu > **Add to Home screen**.
4. Phone Settings > Apps > Termux > Battery > **Unrestricted**, so Android does not stop it.

Next time just open Termux and type `ct`. New versions pushed to this repo download by
themselves (on start and every 3 hours). Your trades and settings stay on the phone.

## Settings (trader\config.json)

| key | meaning | default |
| --- | --- | --- |
| exchange | `binance` or `mexc` | binance |
| market | `futures` or `spot` | futures |
| account_usdt | money you trade with | 100 |
| risk_per_trade_pct | max loss per trade, % of account | 1 |
| daily_loss_limit_pct | stop for the day after losing this % | 3 |
| max_leverage / default_leverage | futures leverage | 5 / 3 |
| max_open_positions | at the same time | 3 |
| max_margin_pct | max margin per trade, % of account | 30 |
| min_reward_risk | minimum reward:risk after fees | 1.5 |
| max_losses_in_a_row | cooldown for the day after this many losers | 3 |
| paper | paper trading | true |
| ntfy_topic | phone alerts via the free ntfy app (optional) | "" |
| watchlist | coins for news / alerts | BTC, ETH, SOL |

Every command also takes `--exchange mexc` / `--market spot` to override once.

## The eleven

| skill | job |
| --- | --- |
| crypto-scanner | scans the most traded USDT pairs: breakout, breakdown, flag, bounce, fade, opening-range |
| crypto-news | CoinDesk / Cointelegraph / Decrypt / The Block headlines for your coins + who is moving |
| crypto-entry | TRIGGERED / WAITING / TOO LATE on one setup, candle by candle |
| crypto-exit | stop-loss and take-profit, fees counted, liquidation checked |
| crypto-timemachine | 10,000 simulated replays + history: odds and a verdict |
| crypto-risk | blocks any order over your limits |
| crypto-budget | position size from your max loss, lot step and contracts |
| crypto-broker | tickets, your yes, paper trades, positions, log (never places real orders) |
| crypto-alerts | price / move / funding alerts, phone push optional |
| crypto-coininfo | market cap, supply, dilution, liquidity (CoinGecko) |
| crypto-funding | funding, open interest, long/short: is it crowded? |

## One trade, start to finish

```
python skills\crypto-scanner\scan.py scan --watch 5
python skills\crypto-funding\funding.py BTCUSDT
python skills\crypto-entry\entry.py check BTCUSDT --setup breakout --interval 15m
python skills\crypto-exit\exit.py plan BTCUSDT --stop atr:1.5 --target r:2 --leverage 3
python skills\crypto-timemachine\timemachine.py run
python skills\crypto-budget\size.py plan
python skills\crypto-risk\check.py
python skills\crypto-broker\ticket.py show
python skills\crypto-broker\ticket.py approve --index 1 --reply "yes"
python skills\crypto-broker\ticket.py paper --index 1
python skills\crypto-broker\ticket.py positions
```

Run commands from this folder so every skill shares `trader\`.

## Using it with Claude

The scripts must run **on this computer**: exchange APIs are blocked inside Claude's cloud
sandbox. Ways that work:

- **Claude desktop app** with this folder connected, or **Claude Code** opened in this folder:
  copy `skills\crypto-*` into `%USERPROFILE%\.claude\skills\` for Claude Code, or add the
  `skill-files\*.skill` files in Claude's Settings > Skills. Then ask "scanner chalao", "BTC ka
  exit plan banao", etc.
- Without Claude: double-click `Start Dashboard.bat` (opens http://127.0.0.1:8765, only on this
  computer) or `run.bat` for the text menu.

## Honest limits

- Past candles are not a promise. The Time Machine's odds can be wrong, especially on news.
- A stop is a plan, not a guarantee: wicks and fast markets can fill past it.
- Liquidation is an estimate (isolated margin). The exchange's own number wins.
- Test with paper trades first. Never trade money you cannot lose.

MIT license. Inspired by github.com/Jakeschincariol/day-trader-skill (MIT).
