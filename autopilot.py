#!/usr/bin/env python3
"""Autopilot: one command (one button) runs the whole pack and hands you the best trade idea.

  python autopilot.py [--top 40] [--interval 15m] [--ideas 6] [--exchange mexc] [--market spot]

Steps, all automatic:
  1. open positions: paper stops/targets closed, live P/L          (crypto-broker)
  2. scan the most traded USDT pairs for setups                     (crypto-scanner)
  3. for the strongest hits: entry check, do-not-chase rule         (crypto-entry)
  4. stop-loss and take-profit, liquidation check                   (crypto-exit)
  5. 3,000 simulated replays + history -> odds and verdict          (crypto-timemachine)
  6. funding / open interest / long-short crowding                  (crypto-funding)
  7. position size from your max loss                               (crypto-budget)
  8. every limit checked                                            (crypto-risk)
  9. news for your coins and the candidates                         (crypto-news)
 10. price alerts checked                                           (crypto-alerts)
The best idea that passes everything becomes ticket 1 in trader/orders.json, ready
for YOUR yes in crypto-broker. Nothing is ever ordered automatically.
Writes trader/autopilot.json.
"""
import argparse
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SK = os.path.join(ROOT, "skills") if os.path.isdir(os.path.join(ROOT, "skills")) else os.path.dirname(ROOT)
sys.path.insert(0, os.path.join(SK, "crypto-scanner"))
import cryptocore as cc  # noqa: E402

PRIORITY = {"breakout": 0, "breakdown": 0, "flag": 1, "orb": 2, "bounce": 3, "fade": 3}
CHASE = 1.5


def load(skill, script):
    spec = importlib.util.spec_from_file_location(skill.replace("-", "_"), os.path.join(SK, skill, script))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


scan = load("crypto-scanner", "scan.py")
exitp = load("crypto-exit", "exit.py")
tm = load("crypto-timemachine", "timemachine.py")
budget = load("crypto-budget", "size.py")
risk = load("crypto-risk", "check.py")
fund = load("crypto-funding", "funding.py")
broker = load("crypto-broker", "ticket.py")


def sub(skill, script, args):
    p = subprocess.run([sys.executable, os.path.join(SK, skill, script)] + args, cwd=os.getcwd(),
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    return (p.stdout + ("\n" + p.stderr if p.returncode not in (0, 1) else "")).strip()


def say(msg):
    print(msg, flush=True)


def build_idea(h, cfg, ex, mk, interval, state, day, replays):
    sym, side = h["symbol"], h["side"]
    long = side == "long"
    idea = {"symbol": sym, "setup": h["setup"], "side": side, "why": h["why"], "level": h["level"],
            "volume_ratio": h["volume_ratio"], "status": "ok", "notes": []}
    live = cc.last_price(ex, mk, sym)
    idea["price"] = live
    sgn = 1 if long else -1
    ran = (live / h["level"] - 1) * 100 * sgn
    entry = live
    if h["setup"] == "flag" and ran < 0:
        entry = h["level"]
        idea["status"] = "waiting"
        idea["notes"].append("not triggered yet: enter only after a %s close %s %s"
                             % (interval, "above" if long else "below", cc.fmt_price(h["level"])))
    elif ran > CHASE:
        idea["status"] = "too-late"
        idea["notes"].append("price already ran %.1f%% past the level: do not chase" % ran)
        return idea
    bars = cc.closed_bars(cc.klines(ex, mk, sym, interval, limit=1000), interval)
    atr = cc.atr(bars[-60:], 14)
    recent = bars[-10:]
    swing = min(b["l"] for b in recent) if long else max(b["h"] for b in recent)
    lev = cfg["default_leverage"] if mk == "futures" else 1
    fee = cc.fee_pct(cfg, ex, mk)
    try:
        plan = exitp.compute(entry, side, "atr", 1.5, "r", 2, atr, swing, None, fee, lev,
                             cfg["maintenance_margin_pct"], mk)
    except cc.CoreError as e:
        idea.update(status="skip", notes=idea["notes"] + [str(e)])
        return idea
    rules = cc.symbol_rules(ex, mk, sym)
    for k in ("entry", "stop", "target"):
        plan[k] = cc.round_price(plan[k], rules)
    plan.update({"symbol": sym, "exchange": ex, "market": mk, "interval": interval, "stop_rule": "atr:1.5",
                 "target_rule": "r:2", "created": cc.iso(), "warnings": []})
    sim = tm.simulate(tm.moves(bars), plan["entry"], plan["stop"], plan["target"], side, 48, replays)
    hist = tm.history(bars, plan["entry"], plan["stop"], plan["target"], side, 48)
    rr = plan["reward_risk_after_fees"]
    verdict, vwhy = tm.verdict(sim["win"], sim["loss"], rr)
    exp_r = tm.expectancy(sim["win"], sim["loss"], rr)
    idea.update({"plan": plan, "win_pct": round(sim["win"] * 100, 1), "loss_pct": round(sim["loss"] * 100, 1),
                 "neither_pct": round(sim["neither"] * 100, 1),
                 "history_win_pct": round(hist["win"] * 100, 1) if hist else None,
                 "expectancy_R": round(exp_r, 3), "verdict": verdict, "verdict_why": vwhy})
    score = exp_r
    if mk == "futures":
        try:
            f = fund.read_coin(ex, sym)
            idea["funding"] = {"rate_pct": round(f["funding_rate"] * 100, 4), "long_pct": f.get("long_pct"),
                               "oi_change_24h_pct": f.get("oi_change_24h_pct"), "reads": f["reads"]}
            fr = f["funding_rate"]
            if (long and fr >= fund.HIGH) or (not long and fr <= -fund.HIGH):
                score -= 0.1
                idea["notes"].append("crowded on your side (funding): extra risk")
        except cc.CoreError:
            pass
    try:
        order = budget.size_trade(plan, cfg, rules, fee, None, None, lev, "limit")
        if idea["status"] == "waiting":
            order["notes"].append("place only after the trigger close")
        res, _ = risk.check([order], cfg, state, day, {sym: live})
        idea["order"] = order
        idea["risk"] = res[0]
    except cc.CoreError as e:
        idea["risk"] = {"verdict": "FAIL", "fails": [str(e)], "warnings": []}
    idea["score"] = round(score, 3)
    return idea


def label(idea):
    """Plain action for the phone page: TRADE / WAIT / SKIP."""
    v = idea.get("verdict")
    ok_odds = v in ("EDGE", "SLIGHT EDGE")
    rk = (idea.get("risk") or {})
    if idea["status"] == "too-late":
        return "SKIP", "price already ran past the level; do not chase"
    if idea["status"] == "skip":
        return "SKIP", "; ".join(idea.get("notes") or ["not tradable"])
    if not ok_odds:
        return "SKIP", "odds too low (%s, win %s%%)" % (v, idea.get("win_pct"))
    if rk.get("verdict") != "PASS":
        return "SKIP", "risk: " + ((rk.get("fails") or ["failed"])[0])
    if idea["status"] == "waiting":
        p = idea["plan"]
        return "WAIT", "good odds; enter only if price goes %s %s" % ("above" if idea["side"] == "long" else "below",
                                                                     cc.fmt_price(p["entry"]))
    return "TRADE", "passed every check"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cc.add_market_args(p)
    p.add_argument("--top", type=int, default=40)
    p.add_argument("--interval", default="15m")
    p.add_argument("--ideas", type=int, default=6, help="how many scan hits get the full analysis")
    p.add_argument("--replays", type=int, default=3000)
    p.add_argument("--no-news", action="store_true")
    p.add_argument("--auto-paper", action="store_true",
                   help="open the best idea as a PAPER trade automatically (never real money)")
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config, create=True)
    ex, mk = cc.pick_market(a, cfg)
    now = cc.utc_now()
    day = now.strftime("%Y-%m-%d")
    tz = cfg["tz_offset_hours"]
    doc = {"created": cc.iso(now), "exchange": ex, "market": mk, "interval": a.interval, "ideas": [], "best": None}

    say("AUTOPILOT  %s %s  |  %s" % (ex.upper(), mk, cc.fmt_time(now, tz)))
    say("\n[1/6] Open positions")
    doc["positions_report"] = sub("crypto-broker", "ticket.py", ["positions"])
    say("  " + doc["positions_report"].replace("\n", "\n  "))
    state = cc.read_json("trader/state/broker.json", default={"events": [], "positions": []})

    pend = cc.read_json("trader/state/pending.json", default={"orders": []})
    keep = []
    now_ms = cc.ms_of(now)
    for pd in pend.get("orders", []):
        sym, long = pd["symbol"], pd["side"] == "long"
        if now_ms > pd["expires_ms"]:
            say("  pending %s expired (trigger %s never hit)" % (sym, cc.fmt_price(pd["trigger"])))
            continue
        if any(x["symbol"] == sym for x in state.get("positions", [])):
            continue
        try:
            live = cc.last_price(ex, mk, sym)
        except cc.CoreError:
            keep.append(pd)
            continue
        ran = (live / pd["trigger"] - 1) * 100 * (1 if long else -1)
        if ran < 0:
            keep.append(pd)
            continue
        if ran > CHASE:
            say("  pending %s: price jumped %.1f%% past the trigger; dropped (no chasing)" % (sym, ran))
            continue
        if not (a.auto_paper and cfg.get("paper", True)):
            keep.append(pd)
            continue
        shift = live - pd["trigger"]          # filled a little past the trigger: move stop/target with it
        plan = dict(pd["plan"], entry=live, stop=pd["plan"]["stop"] + shift, target=pd["plan"]["target"] + shift)
        if (long and not plan["stop"] < live < plan["target"]) or (not long and not plan["target"] < live < plan["stop"]):
            continue
        try:
            rules = cc.symbol_rules(ex, mk, sym)
            o = budget.size_trade(plan, cfg, rules, cc.fee_pct(cfg, ex, mk), None, None, plan.get("leverage"), "market")
            res, _ = risk.check([o], cfg, state, day, {sym: live})
        except cc.CoreError as e:
            say("  pending %s: %s" % (sym, e))
            continue
        if res[0]["verdict"] != "PASS":
            say("  pending %s triggered but risk said no: %s" % (sym, res[0]["fails"][0]))
            continue
        st = broker.load_state()
        st["events"].append({"time": cc.iso(), "day": day, "kind": "approved", "fp": cc.fingerprint(o),
                             "symbol": sym, "reply": "AUTO PAPER (pending trigger hit)"})
        pos = broker.open_position(st, o, live, o["qty"], "paper", cc.utc_now())
        pos["auto"] = True
        broker.save_state(st)
        state = st
        doc.setdefault("auto_opened_list", []).append(sym)
        say("  -> AUTO PAPER trade opened: %s %s at %s (trigger hit)" % (sym, pd["side"], cc.fmt_price(live)))
        cc.notify(cfg, "Paper trade opened: %s %s" % (sym, pd["side"].upper()),
                  "Entry %s, stop %s, target %s" % (cc.fmt_price(live), cc.fmt_price(plan["stop"]), cc.fmt_price(plan["target"])))
    doc["pending"] = keep

    say("\n[2/6] Scanning the top %d pairs (%s candles)..." % (a.top, a.interval))
    rows = cc.universe(ex, mk, a.top, 5_000_000)
    hits = []
    for r in rows:
        try:
            bars = cc.closed_bars(cc.klines(ex, mk, r["symbol"], a.interval, limit=200), a.interval)
            for h in scan.find_setups(bars, a.interval):
                if mk == "spot" and h["side"] == "short":
                    continue
                if any(x["symbol"] == r["symbol"] for x in state.get("positions", [])):
                    continue
                h["symbol"] = r["symbol"]
                hits.append(h)
        except cc.CoreError:
            pass
    best_per = {}
    for h in hits:
        k = h["symbol"]
        if k not in best_per or PRIORITY[h["setup"]] < PRIORITY[best_per[k]["setup"]]:
            best_per[k] = h
    cands = sorted(best_per.values(), key=lambda h: (PRIORITY[h["setup"]], -(h["volume_ratio"] or 0)))[:a.ideas]
    doc["scanned"] = len(rows)
    doc["hits"] = len(hits)
    say("  %d setups on %d pairs; analysing the best %d." % (len(hits), len(rows), len(cands)))

    say("\n[3/6] Entry, exit, odds, crowding, size and risk for each...")
    for h in cands:
        try:
            idea = build_idea(h, cfg, ex, mk, a.interval, state, day, a.replays)
        except cc.CoreError as e:
            idea = {"symbol": h["symbol"], "setup": h["setup"], "side": h["side"], "status": "skip", "notes": [str(e)]}
        doc["ideas"].append(idea)
        tag = idea.get("verdict") or idea["status"].upper()
        say("  %-12s %-5s %-9s %-12s %s" % (idea["symbol"], idea["side"], idea["setup"], tag,
                                          "win %.0f%%, %+.2fR" % (idea["win_pct"], idea["expectancy_R"]) if "win_pct" in idea else "; ".join(idea["notes"])))

    for i in doc["ideas"]:
        i["action"], i["action_text"] = label(i)
    for i in doc["ideas"]:
        if i["action"] == "WAIT" and not any(p["symbol"] == i["symbol"] for p in keep):
            keep.append({"symbol": i["symbol"], "side": i["side"], "trigger": i["plan"]["entry"], "plan": i["plan"],
                         "verdict": i["verdict"], "win_pct": i["win_pct"], "created": cc.iso(),
                         "expires_ms": now_ms + 4 * 3600 * 1000})
            say("  + %s added to pending: paper trade opens if price goes %s %s (next 4 h)"
                % (i["symbol"], "above" if i["side"] == "long" else "below", cc.fmt_price(i["plan"]["entry"])))
    cc.write_json("trader/state/pending.json", {"orders": keep})
    doc["pending"] = keep

    good = [i for i in doc["ideas"] if i.get("risk", {}).get("verdict") == "PASS" and i["status"] == "ok"
            and i.get("verdict") in ("EDGE", "SLIGHT EDGE")]
    good.sort(key=lambda i: -i["score"])
    ranked = sorted([i for i in doc["ideas"] if "score" in i], key=lambda i: -i["score"])
    doc["ideas"] = ranked + [i for i in doc["ideas"] if "score" not in i]

    say("\n[4/6] Best idea")
    if good:
        b = good[0]
        doc["best"] = b["symbol"]
        o, pl = b["order"], b["plan"]
        cc.write_json("trader/plan.json", pl)
        cc.write_json("trader/orders.json", {"created": cc.iso(), "source": "autopilot", "orders": [o]})
        rk = cc.read_json("trader/state/risk.json", default={"verdicts": []})
        rk["verdicts"] = [v for v in rk.get("verdicts", []) if v.get("day") == day][-50:]
        rk["verdicts"].append({"day": day, "time": cc.iso(), "fingerprint": cc.fingerprint(o), "verdict": "PASS",
                               "symbol": o["symbol"], "fails": [], "source": "autopilot"})
        cc.write_json("trader/state/risk.json", rk)
        say("  %s %s (%s): entry %s | stop %s | target %s" % (b["symbol"], b["side"].upper(), b["setup"],
            cc.fmt_price(pl["entry"]), cc.fmt_price(pl["stop"]), cc.fmt_price(pl["target"])))
        say("  odds: target first %.0f%%, stop first %.0f%% | %s (%+.2fR per trade)" % (b["win_pct"], b["loss_pct"],
            b["verdict"], b["expectancy_R"]))
        say("  size: %s %s, max loss %s, margin %s" % (o["qty"], cc.base_of(o["symbol"]), cc.fmt_usd(o["max_loss_usdt"]),
            cc.fmt_usd(o["margin_usdt"])))
        if a.auto_paper and cfg.get("paper", True):
            st = broker.load_state()
            if any(x["symbol"] == o["symbol"] for x in st["positions"]):
                say("  -> already open, not opened again.")
            else:
                live = cc.last_price(ex, mk, o["symbol"])
                if abs(live / float(o["price"] or o["entry_ref"]) - 1) * 100 > 2:
                    say("  -> price moved more than 2%% since the plan; skipped.")
                else:
                    st["events"].append({"time": cc.iso(), "day": day, "kind": "approved", "fp": cc.fingerprint(o),
                                         "symbol": o["symbol"], "reply": "AUTO PAPER (no real money)"})
                    pos = broker.open_position(st, o, live, o["qty"], "paper", cc.utc_now())
                    pos["auto"] = True
                    broker.save_state(st)
                    doc["auto_opened"] = o["symbol"]
                    say("  -> AUTO PAPER trade opened at %s (fake money, real prices)." % cc.fmt_price(live))
                    cc.notify(cfg, "Paper trade opened: %s %s" % (o["symbol"], b["side"].upper()),
                              "Entry %s, stop %s, target %s" % (cc.fmt_price(live), cc.fmt_price(pl["stop"]),
                                                                cc.fmt_price(pl["target"])))
        else:
            say("  -> Ticket 1 is READY. It waits for YOUR yes (dashboard or: ticket.py approve --index 1 --reply \"yes\").")
    else:
        say("  No trade passes every check right now. That is a good answer: no edge, no trade.")

    say("\n[5/6] News")
    if a.no_news:
        doc["news_report"] = "skipped"
    else:
        coins = list(dict.fromkeys([cc.base_of(s) for s in (cfg.get("watchlist") or [])] +
                                   [cc.base_of(i["symbol"]) for i in doc["ideas"][:4]]))
        doc["news_report"] = sub("crypto-news", "news.py", ["--coins", ",".join(coins[:12]), "--hours", "12"])
    say("  " + doc["news_report"].replace("\n", "\n  ")[:3000])

    say("\n[6/6] Alerts")
    doc["alerts_report"] = sub("crypto-alerts", "alerts.py", ["check"])
    say("  " + doc["alerts_report"].replace("\n", "\n  "))
    doc["finished"] = cc.iso()
    cc.write_json("trader/autopilot.json", doc)
    say("\nSaved trader/autopilot.json. Nothing was ordered: you decide.")
    return 0


if __name__ == "__main__":
    sys.exit(cc.run(main))
