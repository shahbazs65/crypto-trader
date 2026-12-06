#!/usr/bin/env python3
"""crypto-alerts: ring when a price, a stop, a target or a funding time hits.

  python alerts.py add BTCUSDT above 70000
  python alerts.py add ETHUSDT below 3200
  python alerts.py add SOLUSDT move 5          (5% move from the price right now, either way)
  python alerts.py add BTCUSDT funding 30      (30 minutes before the next funding payment, futures)
  python alerts.py from-plan                   (stop + target from trader/plan.json)
  python alerts.py list | remove 2 | reset
  python alerts.py check                       (one pass)
  python alerts.py watch [--every 30]          (keeps checking; Ctrl+C to stop)

Each alert rings once. Ringing = console bell + a line on screen, and a phone
push if you put an ntfy.sh topic in trader/config.json ("ntfy_topic").
Rules live in trader/alerts.json.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

PATH = "trader/alerts.json"
KINDS = ("above", "below", "move", "funding")


def load():
    d = cc.read_json(PATH, default={"alerts": []})
    d.setdefault("alerts", [])
    return d


def evaluate(alerts, prices, fundings, now_ms):
    """Return the alerts that ring now (and mark them)."""
    rang = []
    for al in alerts:
        if al.get("rang"):
            continue
        px = prices.get(al["symbol"])
        hit = False
        if al["kind"] == "above" and px is not None and px >= al["value"]:
            hit = True
        elif al["kind"] == "below" and px is not None and px <= al["value"]:
            hit = True
        elif al["kind"] == "move" and px is not None and al.get("ref"):
            if abs(px / al["ref"] - 1) * 100 >= al["value"]:
                hit = True
        elif al["kind"] == "funding":
            f = fundings.get(al["symbol"])
            if f and f.get("next_ms") and 0 <= f["next_ms"] - now_ms <= al["value"] * 60000:
                hit = True
                al["funding_rate"] = f["rate"]
        if hit:
            al["rang"] = cc.iso(cc.dt_of(now_ms))
            al["rang_price"] = px
            rang.append(al)
    return rang


def text_of(al):
    if al["kind"] == "funding":
        return "%s funding in < %d min (rate %.4f%%)" % (al["symbol"], al["value"], (al.get("funding_rate") or 0) * 100)
    if al["kind"] == "move":
        return "%s moved %.1f%%+ from %s (now %s)" % (al["symbol"], al["value"], cc.fmt_price(al["ref"]),
                                                      cc.fmt_price(al.get("rang_price")))
    lab = al.get("label") or al["kind"]
    return "%s %s %s (now %s)" % (al["symbol"], lab, cc.fmt_price(al["value"]), cc.fmt_price(al.get("rang_price")))


def one_pass(cfg, d, ex, mk, now=None):
    now = now or cc.utc_now()
    live = [x for x in d["alerts"] if not x.get("rang")]
    prices, fundings = {}, {}
    for s in sorted({x["symbol"] for x in live}):
        al_ex = next(x.get("exchange", ex) for x in live if x["symbol"] == s)
        al_mk = next(x.get("market", mk) for x in live if x["symbol"] == s)
        try:
            prices[s] = cc.last_price(al_ex, al_mk, s)
        except cc.CoreError as e:
            print("  (no price for %s: %s)" % (s, e))
        if any(x["kind"] == "funding" and x["symbol"] == s for x in live):
            try:
                fundings[s] = cc.funding(al_ex, s)
            except cc.CoreError:
                pass
    rang = evaluate(d["alerts"], prices, fundings, cc.ms_of(now))
    for al in rang:
        msg = text_of(al)
        print("*** ALERT [%s] %s" % (cc.fmt_time(now, cfg["tz_offset_hours"], False), msg))
        cc.notify(cfg, "Crypto alert", msg)
    if rang:
        cc.write_json(PATH, d)
    return rang, prices


def cmd_add(a, cfg, ex, mk):
    d = load()
    sym = cc.norm_symbol(a.symbol)
    al = {"symbol": sym, "kind": a.kind, "value": float(a.value), "exchange": ex, "market": mk, "created": cc.iso()}
    if a.kind == "move":
        al["ref"] = cc.last_price(ex, mk, sym)
    if a.kind == "funding" and mk != "futures":
        raise cc.CoreError("funding alerts are for futures")
    d["alerts"].append(al)
    cc.write_json(PATH, d)
    print("Added alert %d: %s %s %s" % (len(d["alerts"]), sym, a.kind, a.value))
    return 0


def cmd_from_plan(a, cfg, ex, mk):
    p = cc.read_json("trader/plan.json", what="trader/plan.json (run /crypto-exit first)")
    d = load()
    long = p["side"] == "long"
    common = {"symbol": p["symbol"], "exchange": p["exchange"], "market": p["market"], "created": cc.iso()}
    d["alerts"].append(dict(common, kind="below" if long else "above", value=p["stop"], label="STOP-LOSS"))
    d["alerts"].append(dict(common, kind="above" if long else "below", value=p["target"], label="TAKE-PROFIT"))
    cc.write_json(PATH, d)
    print("Added stop (%s) and target (%s) alerts for %s." % (cc.fmt_price(p["stop"]), cc.fmt_price(p["target"]), p["symbol"]))
    return 0


def cmd_list(a, cfg, ex, mk):
    d = load()
    if not d["alerts"]:
        print("No alerts. Add one: python alerts.py add BTCUSDT above 70000")
    for i, al in enumerate(d["alerts"], 1):
        print("%2d. %-12s %-8s %-12s %s" % (i, al["symbol"], al.get("label") or al["kind"],
              cc.fmt_price(al["value"]) if al["kind"] in ("above", "below") else al["value"],
              "RANG " + al["rang"] if al.get("rang") else "waiting"))
    return 0


def cmd_remove(a, cfg, ex, mk):
    d = load()
    if not 1 <= a.index <= len(d["alerts"]):
        raise cc.CoreError("no alert %d" % a.index)
    al = d["alerts"].pop(a.index - 1)
    cc.write_json(PATH, d)
    print("Removed %s %s" % (al["symbol"], al["kind"]))
    return 0


def cmd_reset(a, cfg, ex, mk):
    d = load()
    d["alerts"] = [x for x in d["alerts"] if not x.get("rang")]
    cc.write_json(PATH, d)
    print("Cleared alerts that already rang; %d still waiting." % len(d["alerts"]))
    return 0


def cmd_check(a, cfg, ex, mk):
    d = load()
    rang, prices = one_pass(cfg, d, ex, mk, cc.parse_now(a.now) if a.now else None)
    waiting = [x for x in d["alerts"] if not x.get("rang")]
    if not rang:
        print("Nothing rang. %d alert(s) waiting." % len(waiting))
    for s, px in sorted(prices.items()):
        print("  %-12s %s" % (s, cc.fmt_price(px)))
    return 0


def cmd_watch(a, cfg, ex, mk):
    print("Watching alerts every %ds. Ctrl+C to stop." % a.every)
    while True:
        d = load()
        if not [x for x in d["alerts"] if not x.get("rang")]:
            print("All alerts have rung. Done.")
            return 0
        try:
            one_pass(cfg, d, ex, mk)
        except cc.CoreError as e:
            print("  (check failed: %s)" % e)
        time.sleep(a.every)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    cmds = {n: sub.add_parser(n) for n in ("add", "from-plan", "list", "remove", "reset", "check", "watch")}
    for q in cmds.values():
        cc.add_market_args(q)
        q.add_argument("--now")
    cmds["add"].add_argument("symbol")
    cmds["add"].add_argument("kind", choices=KINDS)
    cmds["add"].add_argument("value", type=float)
    cmds["remove"].add_argument("index", type=int)
    cmds["watch"].add_argument("--every", type=int, default=30)
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    ex, mk = cc.pick_market(a, cfg)
    fn = {"add": cmd_add, "from-plan": cmd_from_plan, "list": cmd_list, "remove": cmd_remove, "reset": cmd_reset,
          "check": cmd_check, "watch": cmd_watch}[a.cmd]
    return fn(a, cfg, ex, mk)


if __name__ == "__main__":
    sys.exit(cc.run(main))
