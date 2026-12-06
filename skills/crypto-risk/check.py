#!/usr/bin/env python3
"""crypto-risk: check every proposed order against your limits. Stops anything over them.

  python check.py                 (checks trader/orders.json from crypto-budget)
  python check.py --no-live       (skip the live price check)
  python check.py limits          (show your limits and today's status)

Each order must pass every rule:
  - has a stop-loss and a take-profit on the correct sides
  - loss at the stop <= risk_per_trade_pct of the account
  - today's losses + this trade's max loss <= daily_loss_limit_pct
  - not after max_losses_in_a_row losing trades today (cooldown)
  - open positions < max_open_positions, and no second position in the same coin
  - leverage <= max_leverage; estimated liquidation sits beyond the stop
  - margin <= max_margin_pct of the account
  - reward:risk after fees >= min_reward_risk
  - entry within 2% of the live price (the plan is not stale)
Verdicts go to trader/state/risk.json; crypto-broker only shows READY for a PASS from today.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

STALE_PCT = 2.0


def today_stats(state, day):
    closed = [e for e in state.get("events", []) if e.get("kind") == "closed" and e.get("day") == day]
    realized = sum(float(e.get("pnl_usdt") or 0) for e in closed)
    streak = 0
    for e in reversed(closed):
        if float(e.get("pnl_usdt") or 0) < 0:
            streak += 1
        else:
            break
    return {"realized_usdt": realized, "closed_trades": len(closed), "losses_in_a_row": streak,
            "open_positions": [p for p in state.get("positions", [])]}


def check(orders, cfg, state, day, live=None):
    acct = float(cfg["account_usdt"])
    st = today_stats(state, day)
    loss_today = -min(st["realized_usdt"], 0.0)
    daily_cap = acct * cfg["daily_loss_limit_pct"] / 100.0
    trade_cap = acct * cfg["risk_per_trade_pct"] / 100.0
    open_syms = {p["symbol"] for p in st["open_positions"]}
    results = []
    planned_loss = 0.0
    for i, o in enumerate(orders, 1):
        fails, warns = [], []
        side = o.get("position") or ("long" if o.get("side") == "BUY" else "short")
        long = side == "long"
        entry = float(o.get("price") or o.get("entry_ref") or 0)
        sl, tp = o.get("stop_loss"), o.get("take_profit")
        qty = float(o.get("qty") or 0)
        if not o.get("symbol") or not cc.tradable(o["symbol"]):
            fails.append("symbol %r is not a normal USDT pair" % o.get("symbol"))
        if qty <= 0 or entry <= 0:
            fails.append("quantity and price must be above zero")
        if sl is None:
            fails.append("no stop-loss: every trade needs one")
        if tp is None:
            warns.append("no take-profit")
        if sl is not None and entry:
            sl = float(sl)
            if (long and sl >= entry) or (not long and sl <= entry):
                fails.append("stop-loss is on the wrong side of the entry")
        if tp is not None and entry:
            tp = float(tp)
            if (long and tp <= entry) or (not long and tp >= entry):
                fails.append("take-profit is on the wrong side of the entry")
        fee = float(o.get("fee_pct_per_side") or 0.05)
        max_loss = qty * (abs(entry - float(sl)) + entry * fee / 100.0 * 2) if sl is not None and entry else None
        if max_loss is not None:
            if max_loss > trade_cap * 1.02:
                fails.append("loss at the stop %s is over your per-trade limit %s (%.1f%% of account)"
                             % (cc.fmt_usd(max_loss), cc.fmt_usd(trade_cap), cfg["risk_per_trade_pct"]))
            if loss_today + planned_loss + max_loss > daily_cap * 1.0001:
                fails.append("today's losses %s + this trade's %s would pass the daily limit %s"
                             % (cc.fmt_usd(loss_today + planned_loss), cc.fmt_usd(max_loss), cc.fmt_usd(daily_cap)))
        if loss_today >= daily_cap:
            fails.append("daily loss limit already reached (%s lost today). Done for today." % cc.fmt_usd(loss_today))
        if st["losses_in_a_row"] >= cfg["max_losses_in_a_row"]:
            fails.append("%d losing trades in a row today: cooldown until tomorrow (00:00 UTC = 05:00 PKT)"
                         % st["losses_in_a_row"])
        n_open = len(st["open_positions"]) + i - 1
        if n_open >= cfg["max_open_positions"]:
            fails.append("already %d open position(s); your limit is %d" % (n_open, cfg["max_open_positions"]))
        if o.get("symbol") in open_syms:
            fails.append("you already have an open %s position" % o.get("symbol"))
        if o.get("market") == "futures":
            lev = float(o.get("leverage") or 1)
            if lev > cfg["max_leverage"]:
                fails.append("leverage %gx is over your limit %gx" % (lev, cfg["max_leverage"]))
            liq = cc.liquidation_price(entry, lev, side, cfg["maintenance_margin_pct"]) if entry else None
            if liq and sl is not None and ((long and liq >= sl) or (not long and liq <= sl)):
                fails.append("estimated liquidation %s comes before the stop %s" % (cc.fmt_price(liq), cc.fmt_price(sl)))
            margin = qty * entry / lev if lev else qty * entry
            if margin > acct * cfg["max_margin_pct"] / 100.0 * 1.01:
                fails.append("margin %s is over %.0f%% of the account" % (cc.fmt_usd(margin), cfg["max_margin_pct"]))
            if o.get("margin_mode") != "isolated":
                warns.append("use ISOLATED margin so one trade cannot eat the whole account")
        elif side == "short":
            fails.append("spot cannot short")
        elif qty * entry > acct * 1.001:
            fails.append("order value %s is more than the account %s" % (cc.fmt_usd(qty * entry), cc.fmt_usd(acct)))
        if sl is not None and tp is not None and entry:
            rr = (abs(tp - entry) - entry * fee / 100 * 2) / (abs(entry - sl) + entry * fee / 100 * 2)
            if rr < cfg["min_reward_risk"]:
                fails.append("reward:risk after fees %.2f is below your minimum %.2f" % (rr, cfg["min_reward_risk"]))
        px = (live or {}).get(o.get("symbol"))
        if px and entry:
            drift = abs(px / entry - 1) * 100
            if drift > STALE_PCT:
                fails.append("live price %s is %.1f%% away from the planned entry %s: the plan is stale"
                             % (cc.fmt_price(px), drift, cc.fmt_price(entry)))
        elif live is not None:
            warns.append("could not read the live price")
        if not fails and max_loss:
            planned_loss += max_loss
        results.append({"index": i, "symbol": o.get("symbol"), "fingerprint": cc.fingerprint(o),
                        "verdict": "PASS" if not fails else "FAIL", "fails": fails, "warnings": warns,
                        "max_loss_usdt": round(max_loss, 2) if max_loss else None})
    return results, st


def cmd_check(a, cfg):
    doc = cc.read_json("trader/orders.json", what="trader/orders.json (run /crypto-budget first)")
    orders = doc.get("orders", [])
    if not orders:
        raise cc.CoreError("no orders in trader/orders.json")
    state = cc.read_json("trader/state/broker.json", default={"events": [], "positions": []})
    now = cc.parse_now(a.now) if a.now else cc.utc_now()
    day = now.strftime("%Y-%m-%d")
    live = None
    if not a.no_live:
        live = {}
        for o in orders:
            try:
                live[o["symbol"]] = cc.last_price(o["exchange"], o["market"], o["symbol"])
            except cc.CoreError:
                pass
    res, st = check(orders, cfg, state, day, live)
    risk = cc.read_json("trader/state/risk.json", default={"verdicts": []})
    risk["verdicts"] = [v for v in risk.get("verdicts", []) if v.get("day") == day][-50:]
    for r in res:
        risk["verdicts"].append({"day": day, "time": cc.iso(now), "fingerprint": r["fingerprint"],
                                 "verdict": r["verdict"], "symbol": r["symbol"], "fails": r["fails"]})
    cc.write_json("trader/state/risk.json", risk)
    print("RISK CHECK  account %s | today: %s realized, %d trade(s) closed, %d open"
          % (cc.fmt_usd(cfg["account_usdt"]), cc.fmt_usd(st["realized_usdt"]), st["closed_trades"],
             len(st["open_positions"])))
    for r in res:
        print("\n  Order %d %s: %s" % (r["index"], r["symbol"], r["verdict"]))
        for f in r["fails"]:
            print("    X " + f)
        for w in r["warnings"]:
            print("    ! " + w)
        if r["verdict"] == "PASS":
            print("    max loss %s. Next: /crypto-broker shows the ticket for your yes." % cc.fmt_usd(r["max_loss_usdt"]))
    return 0 if all(r["verdict"] == "PASS" for r in res) else 1


def cmd_limits(a, cfg):
    state = cc.read_json("trader/state/broker.json", default={"events": [], "positions": []})
    day = (cc.parse_now(a.now) if a.now else cc.utc_now()).strftime("%Y-%m-%d")
    st = today_stats(state, day)
    acct = cfg["account_usdt"]
    print("YOUR LIMITS (trader/config.json)")
    print("  account                %s (%s %s)" % (cc.fmt_usd(acct), cfg["exchange"], cfg["market"]))
    print("  max loss per trade     %.1f%% = %s" % (cfg["risk_per_trade_pct"], cc.fmt_usd(acct * cfg["risk_per_trade_pct"] / 100)))
    print("  daily loss limit       %.1f%% = %s" % (cfg["daily_loss_limit_pct"], cc.fmt_usd(acct * cfg["daily_loss_limit_pct"] / 100)))
    print("  max leverage           %gx" % cfg["max_leverage"])
    print("  max open positions     %d" % cfg["max_open_positions"])
    print("  min reward:risk        %.1f" % cfg["min_reward_risk"])
    print("  cooldown after         %d losers in a row" % cfg["max_losses_in_a_row"])
    print("TODAY (UTC day %s)" % day)
    print("  realized P/L %s | closed %d | losers in a row %d | open %d"
          % (cc.fmt_usd(st["realized_usdt"]), st["closed_trades"], st["losses_in_a_row"], len(st["open_positions"])))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", nargs="?", default="check", choices=("check", "limits"))
    p.add_argument("--config", default=cc.CONFIG_PATH)
    p.add_argument("--offline")
    p.add_argument("--no-live", action="store_true")
    p.add_argument("--now")
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    return cmd_check(a, cfg) if a.cmd == "check" else cmd_limits(a, cfg)


if __name__ == "__main__":
    sys.exit(cc.run(main))
