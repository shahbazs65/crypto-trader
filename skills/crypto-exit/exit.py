#!/usr/bin/env python3
"""crypto-exit: set the stop-loss and take-profit BEFORE you enter.

  python exit.py plan SYMBOL --side long --entry 68500 --stop atr:1.5 --target r:2
                 [--target2 r:3] [--leverage 3] [--interval 15m]
  python exit.py plan            (reads trader/entry.json from crypto-entry)
  python exit.py show

Stop rules:   atr:1.5   1.5 x ATR(14) away from entry
              pct:2     2% away from entry
              price:67200
              swing     just beyond the lowest low (long) / highest high (short) of the last 10 candles
              range     just beyond the opening range / trigger candle from crypto-entry
Target rules: r:2       2 x the risk (reward:risk 2)
              pct:4     4% away
              price:71000

Futures: also estimates the liquidation price at your leverage and refuses a
plan whose stop sits beyond liquidation (you would be liquidated first).
Fees are counted in the reward:risk. Writes trader/plan.json.
A stop is a plan, not a guarantee: a fast market can fill past it.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

NOTE = "A stop is a plan, not a guarantee: a fast market or a wick can fill past it."


def parse_rule(text, kinds, what):
    t = str(text).strip().lower()
    if t in ("swing", "range") and "swing" in kinds:
        return t, None
    if ":" not in t:
        raise cc.CoreError("%s must look like %s" % (what, " / ".join(k + ":N" for k in kinds if k not in ("swing", "range"))))
    k, v = t.split(":", 1)
    if k not in kinds:
        raise cc.CoreError("%s rule %r unknown; use %s" % (what, k, ", ".join(kinds)))
    try:
        return k, float(v)
    except ValueError:
        raise cc.CoreError("%s value %r is not a number" % (what, v))


def compute(entry, side, stop_rule, stop_val, target_rule, target_val, atr=None, swing=None, rng=None,
            fee_pct=0.05, leverage=1, mmr_pct=0.5, market="futures", target2=None):
    long = side == "long"
    sgn = 1 if long else -1
    if stop_rule == "atr":
        if not atr:
            raise cc.CoreError("ATR unavailable; use pct: or price: for the stop.")
        stop = entry - sgn * stop_val * atr
    elif stop_rule == "pct":
        stop = entry * (1 - sgn * stop_val / 100.0)
    elif stop_rule == "price":
        stop = stop_val
    elif stop_rule == "swing":
        if swing is None:
            raise cc.CoreError("no swing level available")
        stop = swing - sgn * 0.1 * (atr or entry * 0.002)
    elif stop_rule == "range":
        if rng is None:
            raise cc.CoreError("no range from crypto-entry; run /crypto-entry first or use another stop rule")
        stop = rng - sgn * 0.1 * (atr or entry * 0.002)
    else:
        raise cc.CoreError("unknown stop rule")
    if (long and stop >= entry) or (not long and stop <= entry):
        raise cc.CoreError("the stop %s is on the wrong side of the entry %s for a %s"
                           % (cc.fmt_price(stop), cc.fmt_price(entry), side))
    risk = abs(entry - stop)
    if risk / entry * 100 < 0.1:
        raise cc.CoreError("the stop is only %.3f%% away: inside normal noise and fees. Widen it." % (risk / entry * 100))

    def tgt(rule, val):
        if rule == "r":
            return entry + sgn * val * risk
        if rule == "pct":
            return entry * (1 + sgn * val / 100.0)
        if rule == "price":
            return val
        raise cc.CoreError("unknown target rule")

    target = tgt(target_rule, target_val)
    if (long and target <= entry) or (not long and target >= entry):
        raise cc.CoreError("the target is on the wrong side of the entry for a %s" % side)
    fee = entry * fee_pct / 100.0 * 2             # in and out, per coin
    rr_gross = abs(target - entry) / risk
    rr_net = (abs(target - entry) - fee) / (risk + fee)
    plan = {"side": side, "entry": entry, "stop": stop, "target": target,
            "risk_pct": round(risk / entry * 100, 3), "reward_pct": round(abs(target - entry) / entry * 100, 3),
            "reward_risk": round(rr_gross, 2), "reward_risk_after_fees": round(rr_net, 2),
            "breakeven_winrate_pct": round(100.0 / (1 + rr_net), 1) if rr_net > 0 else 100.0,
            "fee_pct_per_side": fee_pct, "atr": atr}
    if target2:
        t2 = tgt(*target2)
        plan["target2"] = t2
    if market == "futures":
        lev = float(leverage or 1)
        liq = cc.liquidation_price(entry, lev, side, mmr_pct)
        plan["leverage"] = lev
        plan["liquidation_est"] = liq
        if liq is not None:
            plan["liq_distance_pct"] = round(abs(entry - liq) / entry * 100, 2)
            if (long and liq >= stop) or (not long and liq <= stop):
                raise cc.CoreError("at %gx the estimated liquidation (%s) comes BEFORE your stop (%s). "
                                   "Lower the leverage or tighten the stop." % (lev, cc.fmt_price(liq), cc.fmt_price(stop)))
            plan["stop_to_liq_ratio"] = round(abs(entry - liq) / risk, 2)
    return plan


def gather(a, cfg):
    entry_doc = cc.read_json("trader/entry.json", default={})
    sym = cc.norm_symbol(a.symbol or entry_doc.get("symbol") or "")
    if not sym:
        raise cc.CoreError("give a SYMBOL, or run /crypto-entry first so trader/entry.json exists.")
    ex, mk = cc.pick_market(a, cfg)
    side = a.side or (entry_doc.get("side") if entry_doc.get("symbol") == sym else None) or "long"
    entry = a.entry
    if entry is None and entry_doc.get("symbol") == sym:
        entry = entry_doc.get("trigger_price") or entry_doc.get("last_close")
    if entry is None:
        entry = cc.last_price(ex, mk, sym)
    bars = []
    try:
        bars = cc.closed_bars(cc.klines(ex, mk, sym, a.interval, limit=120), a.interval,
                              cc.parse_now(a.now) if a.now else None)
    except cc.CoreError as e:
        if a.stop.startswith(("atr", "swing")):
            raise
        print("(no candles: %s)" % e, file=sys.stderr)
    atr = cc.atr(bars[-60:], 14) if bars else None
    swing = None
    if bars:
        recent = bars[-10:]
        swing = min(b["l"] for b in recent) if side == "long" else max(b["h"] for b in recent)
    rng = None
    if entry_doc.get("symbol") == sym:
        if side == "long":
            rng = entry_doc.get("range_low") or entry_doc.get("bar_low")
        else:
            rng = entry_doc.get("range_high") or entry_doc.get("bar_high")
    return sym, ex, mk, side, float(entry), atr, swing, rng


def describe(p, tz):
    sym = p["symbol"]
    lines = ["EXIT PLAN  %s  %s  (%s %s)" % (sym, p["side"].upper(), p["exchange"], p["market"]),
             "  Entry        %s" % cc.fmt_price(p["entry"]),
             "  Stop-loss    %s   (-%.2f%%)" % (cc.fmt_price(p["stop"]), p["risk_pct"]),
             "  Take-profit  %s   (+%.2f%%)" % (cc.fmt_price(p["target"]), p["reward_pct"])]
    if p.get("target2"):
        lines.append("  Target 2     %s" % cc.fmt_price(p["target2"]))
    lines.append("  Reward:risk  %.2f  (%.2f after fees). You need to win more than %.1f%% of trades like this to profit."
                 % (p["reward_risk"], p["reward_risk_after_fees"], p["breakeven_winrate_pct"]))
    if p["market"] == "futures":
        lines.append("  Leverage     %gx   est. liquidation %s (%.1f%% away; stop is %.1fx closer)"
                     % (p["leverage"], cc.fmt_price(p.get("liquidation_est")), p.get("liq_distance_pct", 0),
                        p.get("stop_to_liq_ratio", 0)))
    for w in p.get("warnings", []):
        lines.append("  ! " + w)
    lines.append("  " + NOTE)
    return "\n".join(lines)


def cmd_plan(a, cfg):
    sym, ex, mk, side, entry, atr, swing, rng = gather(a, cfg)
    if mk == "spot" and side == "short":
        raise cc.CoreError("spot cannot short; use --market futures")
    rules = cc.symbol_rules(ex, mk, sym)
    srule, sval = parse_rule(a.stop, ("atr", "pct", "price", "swing", "range"), "--stop")
    trule, tval = parse_rule(a.target, ("r", "pct", "price"), "--target")
    t2 = parse_rule(a.target2, ("r", "pct", "price"), "--target2") if a.target2 else None
    lev = a.leverage if a.leverage is not None else (cfg["default_leverage"] if mk == "futures" else 1)
    if mk == "futures" and lev > cfg["max_leverage"]:
        raise cc.CoreError("leverage %gx is above your limit of %gx (trader/config.json max_leverage)."
                           % (lev, cfg["max_leverage"]))
    p = compute(entry, side, srule, sval, trule, tval, atr, swing, rng, cc.fee_pct(cfg, ex, mk), lev,
                cfg["maintenance_margin_pct"], mk, t2)
    for k in ("entry", "stop", "target", "target2"):
        if p.get(k) is not None:
            p[k] = cc.round_price(p[k], rules, "nearest")
    warnings = []
    if p["reward_risk_after_fees"] < cfg["min_reward_risk"]:
        warnings.append("reward:risk after fees %.2f is below your minimum %.2f" % (p["reward_risk_after_fees"],
                                                                                   cfg["min_reward_risk"]))
    if atr and abs(p["entry"] - p["stop"]) < 0.5 * atr:
        warnings.append("stop is tighter than half an ATR (%s): normal wicks may hit it" % cc.fmt_price(atr))
    p.update({"symbol": sym, "exchange": ex, "market": mk, "interval": a.interval, "stop_rule": a.stop,
              "target_rule": a.target, "created": cc.iso(), "warnings": warnings})
    cc.write_json("trader/plan.json", p)
    print(describe(p, cfg["tz_offset_hours"]))
    print("\nSaved trader/plan.json. Next: /crypto-timemachine for the odds, then /crypto-budget to size it.")
    return 0


def cmd_show(a, cfg):
    p = cc.read_json("trader/plan.json", what="trader/plan.json (run plan first)")
    print(describe(p, cfg["tz_offset_hours"]))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan")
    sh = sub.add_parser("show")
    cc.add_market_args(pl)
    sh.add_argument("--config", default=cc.CONFIG_PATH)
    sh.add_argument("--offline")
    pl.add_argument("symbol", nargs="?")
    pl.add_argument("--side", choices=("long", "short"))
    pl.add_argument("--entry", type=float)
    pl.add_argument("--stop", default="atr:1.5")
    pl.add_argument("--target", default="r:2")
    pl.add_argument("--target2")
    pl.add_argument("--leverage", type=float)
    pl.add_argument("--interval", default="15m")
    pl.add_argument("--now")
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    return cmd_plan(a, cfg) if a.cmd == "plan" else cmd_show(a, cfg)


if __name__ == "__main__":
    sys.exit(cc.run(main))
