#!/usr/bin/env python3
"""crypto-scanner: scan the most traded Binance / MEXC USDT pairs for setups.

  python scan.py universe [--top 60] [--min-volume 5000000]
  python scan.py scan [--interval 15m] [--setups breakout,flag,bounce,orb] [--symbols BTC,ETH]
                      [--top 60] [--side both|long|short] [--watch 5]

Setups (all judged on CLOSED candles only):
  breakout   close above the highest high of the last N candles, on volume
  breakdown  close below the lowest low of the last N candles, on volume (short)
  flag       a sharp move up (the pole) then a tight, quiet pause near the top
  bounce     RSI was oversold (<30) and has turned up; "fade" is the mirror (>70, turning down)
  orb        price breaks the range of the first hour after the 00:00 UTC daily open

A scan is a list of charts that match a rule, not a list of coins to buy.
Writes trader/scan.json; --watch N adds the best N hits to trader/watchlist.json.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

SETUPS = ("breakout", "breakdown", "flag", "bounce", "fade", "orb")
LONG = {"breakout", "flag", "bounce", "orb_up"}
NOTE = "A scan is a list of charts that match a rule, not a list of coins to buy."


def vol_ratio(bars, n=20):
    if len(bars) < n + 1:
        return None
    avg = sum(b["qv"] for b in bars[-n - 1:-1]) / float(n)
    return bars[-1]["qv"] / avg if avg else None


def find_setups(bars, interval, lookback=20, vol_mult=1.5, or_minutes=60, want=SETUPS):
    """bars: CLOSED candles, oldest first. Returns a list of hits for the last candle."""
    hits = []
    if len(bars) < max(lookback + 2, 30):
        return hits
    last = bars[-1]
    prev = bars[-lookback - 1:-1]
    vr = vol_ratio(bars, lookback) or 0.0
    a = cc.atr(bars[-60:], 14) or 0.0
    closes = [b["c"] for b in bars]
    hi = max(b["h"] for b in prev)
    lo = min(b["l"] for b in prev)

    if "breakout" in want and last["c"] > hi and vr >= vol_mult:
        hits.append({"setup": "breakout", "side": "long", "level": hi,
                     "why": "closed above the %d-candle high on %.1fx volume" % (lookback, vr)})
    if "breakdown" in want and last["c"] < lo and vr >= vol_mult:
        hits.append({"setup": "breakdown", "side": "short", "level": lo,
                     "why": "closed below the %d-candle low on %.1fx volume" % (lookback, vr)})

    if "flag" in want and a > 0 and len(bars) >= 20:
        for pause in (4, 5, 6, 8):
            pole = bars[-pause - 10:-pause]
            flag = bars[-pause:]
            if len(pole) < 10:
                continue
            p_lo = min(b["l"] for b in pole)
            p_hi = max(b["h"] for b in pole)
            move = p_hi - p_lo
            pole_up = pole[-1]["c"] > pole[0]["o"] and move >= 3 * a
            f_hi = max(b["h"] for b in flag)
            f_lo = min(b["l"] for b in flag)
            tight = (f_hi - f_lo) <= 0.5 * move
            holds = f_lo >= p_hi - 0.5 * move
            quiet = sum(b["qv"] for b in flag) / len(flag) < sum(b["qv"] for b in pole) / len(pole)
            if pole_up and tight and holds and quiet:
                hits.append({"setup": "flag", "side": "long", "level": f_hi,
                             "why": "pole +%.1f%% then %d quiet candles near the top; trigger above %s"
                                    % (move / p_lo * 100, pause, cc.fmt_price(f_hi))})
                break

    r = cc.rsi_series(closes, 14)
    if r[-1] is not None and r[-2] is not None:
        if "bounce" in want and min(x for x in r[-4:-1] if x is not None) < 30 and r[-1] > r[-2] \
                and last["c"] > bars[-2]["c"]:
            hits.append({"setup": "bounce", "side": "long", "level": last["h"],
                         "why": "RSI was oversold (%.0f) and turned up to %.0f" % (min(x for x in r[-4:-1] if x), r[-1])})
        if "fade" in want and max(x for x in r[-4:-1] if x is not None) > 70 and r[-1] < r[-2] \
                and last["c"] < bars[-2]["c"]:
            hits.append({"setup": "fade", "side": "short", "level": last["l"],
                         "why": "RSI was overbought (%.0f) and turned down to %.0f" % (max(x for x in r[-4:-1] if x), r[-1])})

    if "orb" in want and cc.INTERVAL_SECONDS[interval] <= 3600:
        d0 = cc.day_open_ms(last["t"])
        rng = [b for b in bars if d0 <= b["t"] < d0 + or_minutes * 60000]
        after = [b for b in bars if b["t"] >= d0 + or_minutes * 60000]
        if rng and after and len(rng) * cc.INTERVAL_SECONDS[interval] >= or_minutes * 60:
            oh, ol = max(b["h"] for b in rng), min(b["l"] for b in rng)
            before = after[:-1]
            first_up = last["c"] > oh and all(b["c"] <= oh for b in before)
            first_dn = last["c"] < ol and all(b["c"] >= ol for b in before)
            if first_up:
                hits.append({"setup": "orb", "side": "long", "level": oh,
                             "why": "first close above the opening-hour high %s" % cc.fmt_price(oh)})
            elif first_dn:
                hits.append({"setup": "orb", "side": "short", "level": ol,
                             "why": "first close below the opening-hour low %s" % cc.fmt_price(ol)})
    for h in hits:
        h.update({"price": last["c"], "bar_time": last["t"], "volume_ratio": round(vr, 2),
                  "atr": a, "atr_pct": round(a / last["c"] * 100, 2) if last["c"] else None})
    return hits


def cmd_universe(a, cfg, ex, mk):
    rows = cc.universe(ex, mk, a.top, a.min_volume)
    cc.write_json("trader/universe.json", {"exchange": ex, "market": mk, "created": cc.iso(),
                                           "symbols": [r["symbol"] for r in rows]})
    print("%d liquid USDT pairs on %s %s (24h volume >= %s):" % (len(rows), ex, mk, cc.fmt_usd(a.min_volume)))
    for i, r in enumerate(rows, 1):
        print("%3d. %-14s %12s  %+6.2f%%  vol %s" % (i, r["symbol"], cc.fmt_price(r["last"]),
                                                      r["change_pct"] or 0, cc.fmt_usd(r["quote_volume"])))
    print("Saved trader/universe.json")
    return 0


def pick_symbols(a, ex, mk):
    if a.symbols:
        return [cc.norm_symbol(s) for s in a.symbols.split(",") if s.strip()], {}
    stats = {}
    if os.path.exists("trader/universe.json") and not a.fresh:
        u = cc.read_json("trader/universe.json")
        if u.get("exchange") == ex and u.get("market") == mk:
            return u["symbols"][:a.top], stats
    rows = cc.universe(ex, mk, a.top, a.min_volume)
    return [r["symbol"] for r in rows], {r["symbol"]: r for r in rows}


def cmd_scan(a, cfg, ex, mk):
    want = set(s.strip() for s in a.setups.split(",")) if a.setups else set(SETUPS)
    bad = want - set(SETUPS)
    if bad:
        raise cc.CoreError("unknown setup(s): %s. Use %s" % (", ".join(bad), ", ".join(SETUPS)))
    if mk == "spot":
        want -= {"breakdown", "fade"} if a.side != "short" else set()
    now = cc.parse_now(a.now) if a.now else None
    syms, stats = pick_symbols(a, ex, mk)
    hits, errors = [], []
    print("Scanning %d pairs on %s %s, %s candles ..." % (len(syms), ex, mk, a.interval), file=sys.stderr)
    for s in syms:
        try:
            bars = cc.klines(ex, mk, s, a.interval, limit=200)
            bars = cc.closed_bars(bars, a.interval, now)
            for h in find_setups(bars, a.interval, a.lookback, a.vol_mult, a.or_minutes, want):
                if a.side != "both" and h["side"] != a.side:
                    continue
                h["symbol"] = s
                h["change_24h"] = (stats.get(s) or {}).get("change_pct")
                hits.append(h)
        except cc.CoreError as e:
            errors.append("%s: %s" % (s, e))
    hits.sort(key=lambda h: -(h["volume_ratio"] or 0))
    doc = {"exchange": ex, "market": mk, "interval": a.interval, "created": cc.iso(),
           "scanned": len(syms), "hits": hits, "errors": errors, "note": NOTE}
    cc.write_json("trader/scan.json", doc)
    tz = cfg["tz_offset_hours"]
    if not hits:
        print("No setups right now on %d pairs (%s). That is normal; check again later." % (len(syms), a.interval))
    else:
        print("%d setup(s) on %s %s, %s candles:\n" % (len(hits), ex, mk, a.interval))
        print("%-13s %-9s %-5s %12s %12s %6s  %s" % ("SYMBOL", "SETUP", "SIDE", "PRICE", "LEVEL", "VOL", "WHY"))
        for h in hits:
            print("%-13s %-9s %-5s %12s %12s %5.1fx  %s" % (h["symbol"], h["setup"], h["side"],
                  cc.fmt_price(h["price"]), cc.fmt_price(h["level"]), h["volume_ratio"], h["why"]))
        print("\nCandle closed: %s" % cc.fmt_time(hits[0]["bar_time"] + cc.INTERVAL_SECONDS[a.interval] * 1000, tz))
    if errors:
        print("\n%d pair(s) skipped: %s" % (len(errors), "; ".join(errors[:5])))
    if a.watch and hits:
        wl = cc.read_json("trader/watchlist.json", default={"symbols": list(cfg.get("watchlist") or [])})
        for h in hits[:a.watch]:
            if h["symbol"] not in wl["symbols"]:
                wl["symbols"].append(h["symbol"])
        cc.write_json("trader/watchlist.json", wl)
        print("Added to trader/watchlist.json: %s" % ", ".join(h["symbol"] for h in hits[:a.watch]))
    print("\n" + NOTE)
    print("Next: /crypto-entry to time it, /crypto-funding to check crowding, /crypto-timemachine for the odds.")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("universe", help="list the most traded USDT pairs")
    s = sub.add_parser("scan", help="scan for setups")
    for q in (u, s):
        cc.add_market_args(q)
        q.add_argument("--top", type=int, default=60)
        q.add_argument("--min-volume", type=float, default=5_000_000)
    s.add_argument("--interval", default="15m")
    s.add_argument("--setups", help="comma list: " + ",".join(SETUPS))
    s.add_argument("--symbols", help="comma list, e.g. BTC,ETH,SOL (skips the universe)")
    s.add_argument("--side", choices=("both", "long", "short"), default="both")
    s.add_argument("--lookback", type=int, default=20)
    s.add_argument("--vol-mult", type=float, default=1.5)
    s.add_argument("--or-minutes", type=int, default=60)
    s.add_argument("--watch", type=int, default=0, help="add the best N hits to the watchlist")
    s.add_argument("--fresh", action="store_true", help="rebuild the universe instead of reusing it")
    s.add_argument("--now", help="pin the clock (UTC), for replays/tests")
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    ex, mk = cc.pick_market(a, cfg)
    return cmd_universe(a, cfg, ex, mk) if a.cmd == "universe" else cmd_scan(a, cfg, ex, mk)


if __name__ == "__main__":
    sys.exit(cc.run(main))
