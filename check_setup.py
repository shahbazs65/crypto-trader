#!/usr/bin/env python3
"""Checks that this computer can reach every data source the skills use."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "skills", "crypto-scanner"))
import cryptocore as cc  # noqa: E402

os.chdir(HERE)
print("Python %s on %s" % (sys.version.split()[0], sys.platform))
if sys.version_info < (3, 8):
    print("Python 3.8 or newer is needed.")
    sys.exit(2)
cfg = cc.load_config(create=True)
print("Settings: trader/config.json -> %s %s, account %s\n" % (cfg["exchange"], cfg["market"], cc.fmt_usd(cfg["account_usdt"])))
ok = 0
checks = [("Binance spot", lambda: cc.last_price("binance", "spot", "BTCUSDT")),
          ("Binance futures", lambda: cc.last_price("binance", "futures", "BTCUSDT")),
          ("Binance futures funding", lambda: cc.funding("binance", "BTCUSDT")["rate"]),
          ("Binance 15m candles", lambda: len(cc.klines("binance", "futures", "BTCUSDT", "15m", 50))),
          ("MEXC spot", lambda: cc.last_price("mexc", "spot", "BTCUSDT")),
          ("MEXC futures", lambda: cc.last_price("mexc", "futures", "BTCUSDT")),
          ("MEXC futures funding", lambda: cc.funding("mexc", "BTCUSDT")["rate"]),
          ("MEXC futures 15m candles", lambda: len(cc.klines("mexc", "futures", "BTCUSDT", "15m", 50))),
          ("MEXC spot 15m candles", lambda: len(cc.klines("mexc", "spot", "BTCUSDT", "15m", 50))),
          ("CoinGecko", lambda: cc.http_json("https://api.coingecko.com/api/v3/ping").get("gecko_says", "ok")),
          ("News feed (Cointelegraph)", lambda: "%d bytes" % len(cc.get_text("https://cointelegraph.com/rss")))]
for name, fn in checks:
    try:
        v = fn()
        print("  OK    %-27s %s" % (name, cc.fmt_price(v) if isinstance(v, float) else v))
        ok += 1
    except Exception as e:
        print("  FAIL  %-27s %s" % (name, str(e)[:110]))
print("\n%d of %d sources reachable." % (ok, len(checks)))
if ok < len(checks):
    print("A FAIL usually means that site is blocked on this network. The rest still works.")
