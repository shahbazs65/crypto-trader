#!/usr/bin/env python3
"""crypto-funding: is a futures trade crowded? Funding, open interest, long/short.

  python funding.py BTCUSDT [ETHUSDT ...]     detail for each coin
  python funding.py scan [--top 40]           most extreme funding among the most traded futures

What it reads (public, futures only):
  funding rate now and its 7-day average (positive = longs pay shorts)
  open interest change over 24h (Binance; MEXC shows the current figure only)
  share of accounts long vs short (Binance)
  price change over 24h

How it reads them (signals, not orders):
  high positive funding + longs crowded  -> late longs; a flush down is easier
  negative funding + price rising + OI up -> shorts are paying and squeezed; fuel up
  OI falling while price moves           -> positions closing; the move may be tired
Writes trader/funding.json.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

HIGH = 0.0005      # 0.05% per 8h is hot
WARM = 0.0002


def annualize(rate, hours=8):
    return rate * (24.0 / hours) * 365 * 100


def read_coin(ex, sym):
    f = cc.funding(ex, sym)
    out = {"symbol": cc.norm_symbol(sym), "exchange": ex, "funding_rate": f["rate"], "next_funding_ms": f["next_ms"],
           "interval_hours": f["interval_hours"], "mark": f.get("mark"), "index": f.get("index")}
    try:
        hist = cc.funding_history(ex, sym, 21)
        if hist:
            out["funding_7d_avg"] = sum(h["rate"] for h in hist) / len(hist)
    except cc.CoreError:
        pass
    try:
        t = cc.ticker(ex, "futures", sym)
        out["change_24h_pct"] = t["change_pct"]
        out["last"] = t["last"]
        if t.get("open_interest") is not None:
            out["open_interest_contracts"] = t["open_interest"]
    except cc.CoreError:
        pass
    if ex == "binance":
        try:
            oi = cc.open_interest_hist(sym, "1h", 25)
            if len(oi) >= 2 and oi[0]["oi"]:
                out["oi_usdt"] = oi[-1]["oi"]
                out["oi_change_24h_pct"] = (oi[-1]["oi"] / oi[0]["oi"] - 1) * 100
        except cc.CoreError:
            pass
        try:
            ls = cc.long_short_ratio(sym, "1h", 25)
            if ls:
                out["long_pct"] = ls[-1]["long"] * 100
                out["long_short_ratio"] = ls[-1]["ratio"]
        except cc.CoreError:
            pass
    out["reads"] = interpret(out)
    return out


def interpret(d):
    r = []
    fr = d.get("funding_rate") or 0
    chg = d.get("change_24h_pct")
    oi = d.get("oi_change_24h_pct")
    lp = d.get("long_pct")
    if fr >= HIGH:
        r.append("funding is HOT (+%.3f%% per %dh): longs pay a lot to stay in; crowded long" % (fr * 100, d["interval_hours"]))
    elif fr >= WARM:
        r.append("funding is warm: longs are paying; mild long crowding")
    elif fr <= -HIGH:
        r.append("funding is very NEGATIVE: shorts pay a lot; crowded short (squeeze risk up)")
    elif fr < 0:
        r.append("funding is negative: shorts are paying")
    else:
        r.append("funding is normal")
    if lp is not None:
        if lp >= 70:
            r.append("%.0f%% of accounts are long: the crowd is one-sided" % lp)
        elif lp <= 35:
            r.append("only %.0f%% of accounts are long: the crowd leans short" % lp)
    if oi is not None and chg is not None:
        if oi > 5 and chg > 2:
            r.append("price up with open interest up %.0f%%: new money is pushing it" % oi)
        elif oi > 5 and chg < -2:
            r.append("price down with open interest up %.0f%%: new shorts piling in" % oi)
        elif oi < -5 and abs(chg) > 2:
            r.append("open interest down %.0f%% while price moves: positions closing; move may be tired" % abs(oi))
        if fr < 0 and chg > 3 and oi > 0:
            r.append("SQUEEZE setup: shorts paying while price rises")
    if fr >= HIGH and (lp or 0) >= 65:
        r.append("CAUTION for longs: late, crowded and expensive to hold")
    return r


def describe(d, tz):
    L = ["%s (%s futures)%s" % (d["symbol"], d["exchange"], "  price %s" % cc.fmt_price(d["last"]) if d.get("last") else "")]
    L.append("  funding now %+.4f%% per %dh  (= %+.1f%% a year)%s" % (d["funding_rate"] * 100, d["interval_hours"],
             annualize(d["funding_rate"], d["interval_hours"]),
             "; 7-day avg %+.4f%%" % (d["funding_7d_avg"] * 100) if d.get("funding_7d_avg") is not None else ""))
    if d.get("next_funding_ms"):
        L.append("  next funding %s" % cc.fmt_time(d["next_funding_ms"], tz))
    if d.get("change_24h_pct") is not None:
        L.append("  price 24h %+.2f%%" % d["change_24h_pct"])
    if d.get("oi_change_24h_pct") is not None:
        L.append("  open interest %s, 24h %+.1f%%" % (cc.fmt_usd(d.get("oi_usdt")), d["oi_change_24h_pct"]))
    if d.get("long_pct") is not None:
        L.append("  accounts long %.0f%% / short %.0f%% (ratio %.2f)" % (d["long_pct"], 100 - d["long_pct"], d["long_short_ratio"]))
    for x in d["reads"]:
        L.append("  -> " + x)
    return "\n".join(L)


def cmd_coins(a, cfg, ex):
    rows = []
    for s in a.symbols:
        try:
            d = read_coin(ex, s)
        except cc.CoreError as e:
            print("%s: %s" % (s, e))
            continue
        rows.append(d)
        print(describe(d, cfg["tz_offset_hours"]) + "\n")
    cc.write_json("trader/funding.json", {"created": cc.iso(), "exchange": ex, "coins": rows})
    print("Funding and crowding are context, not a signal to trade on by themselves.")
    return 0


def cmd_scan(a, cfg, ex):
    rows = cc.universe(ex, "futures", a.top, a.min_volume)
    syms = [r["symbol"] for r in rows]
    found = []
    tk = {r["symbol"]: r for r in rows}
    for s in syms:
        try:
            if ex == "mexc" and tk[s].get("funding_rate") is not None:
                fr, nxt = tk[s]["funding_rate"], None
            else:
                f = cc.funding(ex, s)
                fr, nxt = f["rate"], f["next_ms"]
        except cc.CoreError:
            continue
        found.append({"symbol": s, "funding_rate": fr, "change_24h_pct": tk[s]["change_pct"],
                      "quote_volume": tk[s]["quote_volume"]})
    found.sort(key=lambda r: -abs(r["funding_rate"]))
    cc.write_json("trader/funding.json", {"created": cc.iso(), "exchange": ex, "scan": found})
    print("Most extreme funding among the top %d %s futures:\n" % (len(syms), ex))
    print("%-13s %10s %9s  %s" % ("SYMBOL", "FUNDING", "24h", "READ"))
    for r in found[:a.show]:
        fr = r["funding_rate"]
        read = "crowded long" if fr >= HIGH else "crowded short" if fr <= -HIGH else "warm long" if fr >= WARM else \
            "shorts paying" if fr < 0 else ""
        print("%-13s %+9.4f%% %+8.2f%%  %s" % (r["symbol"], fr * 100, r["change_24h_pct"] or 0, read))
    print("\nDetail on one: python funding.py SYMBOL")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cc.add_market_args(p)
    if argv[:1] == ["scan"]:
        argv = argv[1:]
        p.add_argument("--top", type=int, default=40)
        p.add_argument("--show", type=int, default=15)
        p.add_argument("--min-volume", type=float, default=20_000_000)
        a = p.parse_args(argv)
        a.cmd = "scan"
    else:
        p.add_argument("symbols", nargs="+")
        a = p.parse_args(argv)
        a.cmd = "coins"
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    ex = (a.exchange or cfg["exchange"]).lower()
    cc.check_market(ex, "futures")
    return cmd_scan(a, cfg, ex) if a.cmd == "scan" else cmd_coins(a, cfg, ex)


if __name__ == "__main__":
    sys.exit(cc.run(main))
