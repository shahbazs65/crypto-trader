#!/usr/bin/env python3
"""crypto-budget: size the position so a stop-out costs only what you allow.

  python size.py plan                       (reads trader/plan.json from crypto-exit)
  python size.py plan [--risk-usdt 1.5] [--account 200] [--leverage 3] [--type limit|market]
  python size.py show

How the size is found
  max loss  = account x risk_per_trade_pct          (e.g. 100 USDT x 1% = 1 USDT)
  quantity  = max loss / (distance to stop + fees)  rounded DOWN to the exchange's lot step
  notional  = quantity x entry;  margin = notional / leverage (futures)
Caps: margin may not exceed max_margin_pct of the account; the order must meet
the exchange minimum. MEXC futures are sized in contracts (shown too).
Writes trader/orders.json, which crypto-risk checks next.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402


def size_trade(plan, cfg, rules, fee_pct, account=None, risk_usdt=None, leverage=None, order_type="limit"):
    mk = plan["market"]
    side = plan["side"]
    entry, stop = float(plan["entry"]), float(plan["stop"])
    acct = float(account if account is not None else cfg["account_usdt"])
    if acct <= 0:
        raise cc.CoreError("account_usdt must be above 0 (trader/config.json).")
    max_loss = float(risk_usdt) if risk_usdt is not None else acct * cfg["risk_per_trade_pct"] / 100.0
    lev = float(leverage if leverage is not None else plan.get("leverage") or (cfg["default_leverage"] if mk == "futures" else 1))
    if mk == "spot":
        lev = 1.0
    per_coin = abs(entry - stop) + entry * fee_pct / 100.0 * 2
    qty_exact = max_loss / per_coin
    notes = []
    max_margin = acct * cfg["max_margin_pct"] / 100.0
    if qty_exact * entry / lev > max_margin:
        qty_exact = max_margin * lev / entry
        notes.append("size capped so margin stays under %.0f%% of the account (%s)" % (cfg["max_margin_pct"], cc.fmt_usd(max_margin)))
    if mk == "spot" and qty_exact * entry > acct:
        qty_exact = acct / entry
        notes.append("size capped to the cash in the account")
    step = rules.get("step") or 0
    qty = cc.round_step(qty_exact, step, "down") if step else float("%.6g" % qty_exact)
    if step:
        qty = round(qty, cc.decimals_of(step))
    if qty <= 0 or qty < (rules.get("min_qty") or 0):
        why = " after the cap (%s)" % notes[-1] if notes else ""
        raise cc.CoreError("the size rounds down to %s %s%s, below the exchange minimum (%s). This trade is too "
                           "big for your account and limits: pick a cheaper coin, tighten the stop, or skip it."
                           % (qty, cc.base_of(plan["symbol"]), why, rules.get("min_qty")))
    notional = qty * entry
    if notional < (rules.get("min_notional") or 0):
        raise cc.CoreError("order value %s is below the exchange minimum %s. Skip it or raise the risk budget."
                           % (cc.fmt_usd(notional), cc.fmt_usd(rules["min_notional"])))
    real_loss = qty * per_coin
    o = {"exchange": plan["exchange"], "market": mk, "symbol": plan["symbol"],
         "side": "BUY" if side == "long" else "SELL", "position": side, "type": order_type.upper(),
         "qty": qty, "price": entry if order_type == "limit" else None, "entry_ref": entry,
         "stop_loss": float(plan["stop"]), "take_profit": float(plan["target"]),
         "leverage": lev if mk == "futures" else None, "margin_mode": "isolated" if mk == "futures" else None,
         "notional_usdt": round(notional, 2), "margin_usdt": round(notional / lev, 2),
         "max_loss_usdt": round(real_loss, 2), "max_loss_pct_of_account": round(real_loss / acct * 100, 2),
         "reward_usdt": round(qty * (abs(float(plan["target"]) - entry) - entry * fee_pct / 100.0 * 2), 2),
         "reward_risk_after_fees": plan.get("reward_risk_after_fees"), "liquidation_est": plan.get("liquidation_est"),
         "fee_pct_per_side": fee_pct, "account_usdt": acct, "notes": notes, "created": cc.iso()}
    if plan["exchange"] == "mexc" and mk == "futures":
        cs = rules.get("contract_size") or 1.0
        o["contracts"] = round(qty / cs)
        o["contract_size"] = cs
    return o


def describe(o, i=1):
    L = ["ORDER %d  %s %s %s  (%s %s)" % (i, o["side"], o["qty"], o["symbol"], o["exchange"], o["market"])]
    if o.get("contracts") is not None:
        L.append("  = %d contracts (1 contract = %g %s)" % (o["contracts"], o["contract_size"], cc.base_of(o["symbol"])))
    L.append("  %s at %s | stop %s | target %s" % (o["type"].lower(), cc.fmt_price(o["price"] or o["entry_ref"]),
                                                  cc.fmt_price(o["stop_loss"]), cc.fmt_price(o["take_profit"])))
    L.append("  value %s | margin %s%s" % (cc.fmt_usd(o["notional_usdt"]), cc.fmt_usd(o["margin_usdt"]),
                                          " at %gx isolated" % o["leverage"] if o.get("leverage") else ""))
    L.append("  if the stop hits you lose about %s (%.2f%% of %s); if the target hits you make about %s"
             % (cc.fmt_usd(o["max_loss_usdt"]), o["max_loss_pct_of_account"], cc.fmt_usd(o["account_usdt"]),
                cc.fmt_usd(o["reward_usdt"])))
    for n in o.get("notes", []):
        L.append("  note: " + n)
    return "\n".join(L)


def cmd_plan(a, cfg):
    plan = cc.read_json("trader/plan.json", what="trader/plan.json (run /crypto-exit first)")
    if a.offline:
        cc.set_offline(a.offline)
    rules = cc.symbol_rules(plan["exchange"], plan["market"], plan["symbol"])
    if str(rules.get("source", "")).startswith("guess"):
        print("(could not read the exchange's lot size; rounding to 6 significant digits)", file=sys.stderr)
    o = size_trade(plan, cfg, rules, cc.fee_pct(cfg, plan["exchange"], plan["market"]), a.account,
                   a.risk_usdt, a.leverage, a.type)
    doc = {"created": cc.iso(), "source": "trader/plan.json", "orders": [o]}
    cc.write_json("trader/orders.json", doc)
    print(describe(o))
    print("\nSaved trader/orders.json. Next: /crypto-risk checks it against your limits.")
    return 0


def cmd_show(a, cfg):
    doc = cc.read_json("trader/orders.json", what="trader/orders.json")
    for i, o in enumerate(doc.get("orders", []), 1):
        print(describe(o, i) + "\n")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan")
    sh = sub.add_parser("show")
    for q in (pl, sh):
        q.add_argument("--config", default=cc.CONFIG_PATH)
        q.add_argument("--offline")
    pl.add_argument("--account", type=float, help="override account_usdt")
    pl.add_argument("--risk-usdt", type=float, help="override the max loss in USDT")
    pl.add_argument("--leverage", type=float)
    pl.add_argument("--type", choices=("limit", "market"), default="limit")
    a = p.parse_args(argv)
    cfg = cc.load_config(a.config)
    return cmd_plan(a, cfg) if a.cmd == "plan" else cmd_show(a, cfg)


if __name__ == "__main__":
    sys.exit(cc.run(main))
