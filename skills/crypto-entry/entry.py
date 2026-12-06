#!/usr/bin/env python3
"""crypto-entry: watch one setup candle by candle and say the moment to get in.

  python entry.py check SYMBOL --setup breakout|orb|pullback|level [--side long|short]
                               [--level 68500] [--interval 5m] [--lookback 20]
  python entry.py watch SYMBOL ... [--every 30] [--until "2026-12-06 18:00"]
  python entry.py watchlist [--setup breakout] [--interval 15m]

Setups (judged on CLOSED candles only, never on a candle still forming):
  breakout  a close beyond the high (long) / low (short) of the last N candles, on volume
  orb       a close beyond the first-hour range after the 00:00 UTC daily open
  pullback  trend up (EMA20 > EMA50), a candle dips to EMA20 and closes back above it
            (mirror for short)
  level     a close beyond the price you give with --level

Answers: TRIGGERED (with the candle and price), WAITING (how far away), or
TOO LATE (price already ran more than --chase % past the level: do not chase).
Writes trader/entry.json, which crypto-exit reads.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

SETUPS = ("breakout", "orb", "pullback", "level")


def evaluate(bars, setup, side="long", level=None, lookback=20, vol_mult=1.3, or_minutes=60,
             chase_pct=1.5, interval="5m", max_age=3, live_price=None):
    """bars: closed candles, oldest first."""
    if len(bars) < max(lookback + 2, 52 if setup == "pullback" else 0):
        return {"status": "no-data", "why": "not enough candles yet"}
    long = side == "long"
    res = {"setup": setup, "side": side, "interval": interval, "last_close": bars[-1]["c"],
           "last_bar": bars[-1]["t"]}
    trig_i = None
    lvl = None
    if setup in ("breakout", "level"):
        if setup == "level":
            if level is None:
                raise cc.CoreError("--level is required for the level setup.")
            lvl = float(level)
            start = len(bars) - max_age - 1
        else:
            base = bars[-lookback - max_age - 1:-max_age - 1] if level is None else None
            lvl = float(level) if level is not None else (max(b["h"] for b in base) if long else min(b["l"] for b in base))
            start = len(bars) - max_age - 1
        avg_v = sum(b["qv"] for b in bars[-lookback - max_age - 1:-max_age - 1]) / float(lookback)
        for i in range(max(start, 1), len(bars)):
            b, pb = bars[i], bars[i - 1]
            crossed = (b["c"] > lvl >= pb["c"]) if long else (b["c"] < lvl <= pb["c"])
            vol_ok = setup == "level" or (avg_v and b["qv"] >= vol_mult * avg_v)
            if crossed and vol_ok:
                trig_i = i
        res["level"] = lvl
        res["needs"] = "a %s close %s %s%s" % (interval, "above" if long else "below", cc.fmt_price(lvl),
                                              "" if setup == "level" else " on %.1fx average volume" % vol_mult)
    elif setup == "orb":
        last = bars[-1]
        d0 = cc.day_open_ms(last["t"])
        end = d0 + or_minutes * 60000
        rng = [b for b in bars if d0 <= b["t"] < end]
        if not rng or last["t"] < end:
            res.update({"status": "forming", "why": "the opening range (first %d min after 00:00 UTC) is still forming" % or_minutes})
            return res
        lvl = max(b["h"] for b in rng) if long else min(b["l"] for b in rng)
        after = [i for i, b in enumerate(bars) if b["t"] >= end]
        for i in after:
            b = bars[i]
            if (b["c"] > lvl) if long else (b["c"] < lvl):
                trig_i = i
                break
        res.update({"level": lvl, "range_high": max(b["h"] for b in rng), "range_low": min(b["l"] for b in rng),
                    "needs": "a close %s the opening-range %s %s" % ("above" if long else "below",
                                                                    "high" if long else "low", cc.fmt_price(lvl))})
    elif setup == "pullback":
        closes = [b["c"] for b in bars]
        e20, e50 = cc.ema(closes, 20), cc.ema(closes, 50)
        trend = (e20[-1] > e50[-1]) if long else (e20[-1] < e50[-1])
        res.update({"ema20": e20[-1], "ema50": e50[-1], "level": e20[-1]})
        if not trend:
            res.update({"status": "no-setup", "why": "no %s trend: EMA20 %s EMA50" % ("up" if long else "down",
                                                                                     "below" if long else "above")})
            return res
        for i in range(len(bars) - max_age, len(bars)):
            b = bars[i]
            if long and b["l"] <= e20[i] and b["c"] > e20[i] and b["c"] > b["o"]:
                trig_i = i
            if not long and b["h"] >= e20[i] and b["c"] < e20[i] and b["c"] < b["o"]:
                trig_i = i
        res["needs"] = "a candle that dips to EMA20 (%s) and closes back %s it" % (cc.fmt_price(e20[-1]),
                                                                                "above" if long else "below")
        lvl = e20[-1]
    else:
        raise cc.CoreError("setup must be one of %s" % ", ".join(SETUPS))

    now_px = live_price if live_price else bars[-1]["c"]
    if trig_i is not None and trig_i >= len(bars) - max_age:
        b = bars[trig_i]
        ran = (now_px / b["c"] - 1) * 100 * (1 if long else -1)
        res.update({"trigger_bar": b["t"], "trigger_price": b["c"], "ran_pct": round(ran, 2),
                    "bar_low": b["l"], "bar_high": b["h"]})
        if ran > chase_pct:
            res.update({"status": "too-late", "why": "triggered but price already ran %.1f%% past it (limit %.1f%%). Do not chase."
                        % (ran, chase_pct)})
        else:
            res.update({"status": "triggered", "why": "%s candle closed at %s, %s the level %s"
                        % (interval, cc.fmt_price(b["c"]), "above" if long else "below", cc.fmt_price(lvl))})
    else:
        dist = (lvl / now_px - 1) * 100 if lvl else None
        res.update({"status": "waiting", "distance_pct": round(dist, 2) if dist is not None else None,
                    "why": "waiting for %s" % res.get("needs", "the trigger")})
    return res


LABEL = {"triggered": "TRIGGERED", "waiting": "WAITING", "too-late": "TOO LATE", "forming": "RANGE FORMING",
         "no-setup": "NO SETUP", "no-data": "NO DATA"}


def describe(sym, r, tz):
    lines = ["%s %s %s (%s): %s" % (sym, r.get("side", ""), r.get("setup", ""), r.get("interval", ""),
                                    LABEL.get(r["status"], r["status"]))]
    lines.append("  " + r["why"])
    if r.get("level") is not None:
        lines.append("  level %s | last close %s" % (cc.fmt_price(r["level"]), cc.fmt_price(r.get("last_close"))))
    if r["status"] == "waiting" and r.get("distance_pct") is not None:
        lines.append("  price is %.2f%% away from the level" % abs(r["distance_pct"]))
    if r.get("trigger_bar"):
        lines.append("  trigger candle opened %s" % cc.fmt_time(r["trigger_bar"], tz))
    if r["status"] == "triggered":
        lines.append("  Next: /crypto-exit to set the stop and target BEFORE you enter.")
    return "\n".join(lines)


def check_one(a, cfg, ex, mk, sym, now=None):
    bars = cc.klines(ex, mk, sym, a.interval, limit=300)
    bars = cc.closed_bars(bars, a.interval, now)
    live = None
    try:
        live = cc.last_price(ex, mk, sym) if not a.offline else None
    except cc.CoreError:
        pass
    r = evaluate(bars, a.setup, a.side, a.level, a.lookback, a.vol_mult, a.or_minutes, a.chase,
                 a.interval, a.max_age, live)
    r.update({"symbol": cc.norm_symbol(sym), "exchange": ex, "market": mk, "checked": cc.iso(now)})
    return r


def save(r):
    cc.write_json("trader/entry.json", r)


def cmd_check(a, cfg, ex, mk):
    r = check_one(a, cfg, ex, mk, a.symbol, cc.parse_now(a.now) if a.now else None)
    save(r)
    print(describe(r["symbol"], r, cfg["tz_offset_hours"]))
    return 0


def cmd_watch(a, cfg, ex, mk):
    until = cc.parse_now(a.until) if a.until else None
    print("Watching %s %s %s on %s candles. Ctrl+C to stop." % (cc.norm_symbol(a.symbol), a.side, a.setup, a.interval))
    last_status = None
    while True:
        try:
            r = check_one(a, cfg, ex, mk, a.symbol)
            save(r)
            if r["status"] != last_status:
                print("\n[%s] %s" % (cc.fmt_time(cc.utc_now(), cfg["tz_offset_hours"], False),
                                     describe(r["symbol"], r, cfg["tz_offset_hours"])))
                last_status = r["status"]
            else:
                sys.stdout.write(".")
                sys.stdout.flush()
            if r["status"] in ("triggered", "too-late"):
                cc.notify(cfg, "%s %s" % (r["symbol"], LABEL[r["status"]]), r["why"])
                return 0
        except cc.CoreError as e:
            print("\n  (could not check: %s; trying again)" % e)
        if until and cc.utc_now() >= until:
            print("\nStopped at --until without a trigger.")
            return 0
        if a.once:
            return 0
        time.sleep(a.every)


def cmd_watchlist(a, cfg, ex, mk):
    wl = cc.read_json("trader/watchlist.json", default={"symbols": cfg.get("watchlist", [])})
    syms = wl.get("symbols") or cfg.get("watchlist", [])
    now = cc.parse_now(a.now) if a.now else None
    rows = []
    for s in syms:
        try:
            r = check_one(a, cfg, ex, mk, s, now)
        except cc.CoreError as e:
            r = {"symbol": s, "status": "no-data", "why": str(e)}
        rows.append(r)
        print(describe(r.get("symbol", s), r, cfg["tz_offset_hours"]) + "\n")
    cc.write_json("trader/state/entry-watchlist.json", {"checked": cc.iso(now), "rows": rows})
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    w = sub.add_parser("watch")
    l = sub.add_parser("watchlist")
    for q in (c, w):
        q.add_argument("symbol")
    for q in (c, w, l):
        cc.add_market_args(q)
        q.add_argument("--setup", choices=SETUPS, default="breakout")
        q.add_argument("--side", choices=("long", "short"), default="long")
        q.add_argument("--level", type=float)
        q.add_argument("--interval", default="5m")
        q.add_argument("--lookback", type=int, default=20)
        q.add_argument("--vol-mult", type=float, default=1.3)
        q.add_argument("--or-minutes", type=int, default=60)
        q.add_argument("--chase", type=float, default=1.5, help="max %% past the level you may still enter")
        q.add_argument("--max-age", type=int, default=3, help="a trigger older than N candles is stale")
        q.add_argument("--now", help="pin the clock (UTC)")
    w.add_argument("--every", type=int, default=30, help="seconds between checks")
    w.add_argument("--until")
    w.add_argument("--once", action="store_true")
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    ex, mk = cc.pick_market(a, cfg)
    if mk == "spot" and a.side == "short":
        raise cc.CoreError("Spot cannot go short. Use --market futures.")
    return {"check": cmd_check, "watch": cmd_watch, "watchlist": cmd_watchlist}[a.cmd](a, cfg, ex, mk)


if __name__ == "__main__":
    sys.exit(cc.run(main))
