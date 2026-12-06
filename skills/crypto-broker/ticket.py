#!/usr/bin/env python3
"""crypto-broker: order tickets, your yes, paper trading and the trade log.

This script NEVER talks to your exchange account and never places a real order.
It has no API keys. Real orders are placed by YOU in the Binance or MEXC app,
using the ticket it prints.

  python ticket.py show                          every ticket, READY only after a PASS from crypto-risk today
  python ticket.py approve --index 1 --reply "yes"
  python ticket.py paper --index 1               open it as a PAPER trade (fake money, real prices)
  python ticket.py placed --index 1 --price 68510 [--qty 0.003]   you placed it for real: record the fill
  python ticket.py positions                     open positions, live P/L; paper stops/targets close automatically
  python ticket.py close --symbol BTCUSDT --price 69900           record a close (paper or real)
  python ticket.py log                           every trade and today's result

State lives in trader/state/broker.json; crypto-risk reads it for the daily limit.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

STATE = "trader/state/broker.json"
YES = {"yes", "y", "haan", "han", "ha", "ji", "g", "jee", "ok", "okay", "confirm", "go"}
DOUBT = {"no", "nahi", "nai", "not", "wait", "ruko", "cancel", "stop", "but", "maybe", "later", "kal",
         "?", "dont", "don't", "mat"}


def load_state():
    s = cc.read_json(STATE, default={"events": [], "positions": []})
    s.setdefault("events", [])
    s.setdefault("positions", [])
    return s


def save_state(s):
    cc.write_json(STATE, s)


def parse_yes(reply, order):
    """A real yes for THIS order: a yes word, no doubt words, no other coin named."""
    text = (reply or "").strip().lower()
    if not text:
        return False, "empty reply"
    words = set(re.findall(r"[a-z?']+", text))
    if words & DOUBT or "?" in text:
        return False, "the reply has a doubt or a no in it"
    if not words & YES:
        return False, "no clear yes"
    base = cc.base_of(order["symbol"]).lower()
    coins = {w for w in words if len(w) >= 3 and w not in YES and w.isalpha()}
    known = {"btc", "eth", "sol", "bnb", "xrp", "doge", "ada", "avax", "link", "dot", "ltc", "trx", "sui", "pepe",
             "ton", "near", "apt", "arb", "op", "inj", "wif", "shib"}
    other = (coins & known) - {base}
    if other:
        return False, "the reply names a different coin (%s)" % ", ".join(sorted(other))
    return True, "yes"


def day_of(now):
    return now.strftime("%Y-%m-%d")


def risk_pass(fp, day):
    r = cc.read_json("trader/state/risk.json", default={"verdicts": []})
    vs = [v for v in r.get("verdicts", []) if v.get("fingerprint") == fp and v.get("day") == day]
    return vs[-1]["verdict"] == "PASS" if vs else None


def approved(state, fp, day):
    evs = [e for e in state["events"] if e.get("fp") == fp and e.get("day") == day and e["kind"] in ("approved", "declined")]
    return bool(evs) and evs[-1]["kind"] == "approved"


def status(o, state, day):
    fp = cc.fingerprint(o)
    rp = risk_pass(fp, day)
    if rp is None:
        return "NOT CHECKED", "run /crypto-risk first"
    if rp is False:
        return "BLOCKED", "crypto-risk failed this order"
    if any(e.get("fp") == fp and e["kind"] in ("opened",) for e in state["events"]):
        return "DONE", "already opened"
    if approved(state, fp, day):
        return "APPROVED", "you said yes; place it or open as paper"
    return "READY", "waiting for your explicit yes"


def manual_steps(o):
    ex, mk = o["exchange"], o["market"]
    side = "Buy/Long" if o["side"] == "BUY" else "Sell/Short"
    px = cc.fmt_price(o.get("price") or o["entry_ref"])
    qty = "%s contracts" % o["contracts"] if o.get("contracts") is not None else "%s %s" % (o["qty"], cc.base_of(o["symbol"]))
    if mk == "futures":
        return ["Open %s app > Futures > USDT-M > %s" % (ex.upper(), o["symbol"]),
                "Margin mode: Isolated | Leverage: %gx" % o["leverage"],
                "Order type: %s%s" % (o["type"].title(), " | Price: %s" % px if o["type"] == "LIMIT" else ""),
                "Quantity: %s" % qty,
                "Tick TP/SL: Take profit %s, Stop loss %s (trigger by Mark price)"
                % (cc.fmt_price(o["take_profit"]), cc.fmt_price(o["stop_loss"])),
                "Press %s. Then check the position shows the TP/SL." % side]
    return ["Open %s app > Spot > %s" % (ex.upper(), o["symbol"]),
            "Buy, %s%s, amount %s" % (o["type"].title(), " at %s" % px if o["type"] == "LIMIT" else "", qty),
            "After it fills, place an OCO sell: take profit %s, stop %s"
            % (cc.fmt_price(o["take_profit"]), cc.fmt_price(o["stop_loss"]))]


def render(o, i, st, why):
    L = ["TICKET %d  [%s]  %s" % (i, st, why),
         "  %s %s %s on %s %s" % (o["side"], o["qty"], o["symbol"], o["exchange"], o["market"]),
         "  entry %s | stop-loss %s | take-profit %s" % (cc.fmt_price(o.get("price") or o["entry_ref"]),
                                                       cc.fmt_price(o["stop_loss"]), cc.fmt_price(o["take_profit"])),
         "  max loss at the stop: %s | value %s | margin %s" % (cc.fmt_usd(o["max_loss_usdt"]),
                                                              cc.fmt_usd(o["notional_usdt"]), cc.fmt_usd(o["margin_usdt"]))]
    if st in ("READY", "APPROVED"):
        L.append("  How to place it yourself:")
        L += ["    %d. %s" % (k, s) for k, s in enumerate(manual_steps(o), 1)]
    return "\n".join(L)


def load_orders():
    return cc.read_json("trader/orders.json", what="trader/orders.json").get("orders", [])


def pick(orders, idx):
    if not 1 <= idx <= len(orders):
        raise cc.CoreError("no order %d (there are %d)" % (idx, len(orders)))
    return orders[idx - 1]


def now_of(a):
    return cc.parse_now(a.now) if getattr(a, "now", None) else cc.utc_now()


def cmd_show(a, cfg):
    state, orders, day = load_state(), load_orders(), day_of(now_of(a))
    print("Mode: %s\n" % ("PAPER (fake money)" if cfg.get("paper", True) else "LIVE (you place real orders yourself)"))
    for i, o in enumerate(orders, 1):
        st, why = status(o, state, day)
        print(render(o, i, st, why) + "\n")
    return 0


def cmd_approve(a, cfg):
    state, orders, now = load_state(), load_orders(), now_of(a)
    o = pick(orders, a.index)
    st, why = status(o, state, day_of(now))
    if st not in ("READY", "APPROVED"):
        raise cc.CoreError("ticket %d is %s: %s" % (a.index, st, why))
    ok, why = parse_yes(a.reply, o)
    state["events"].append({"time": cc.iso(now), "day": day_of(now), "kind": "approved" if ok else "declined",
                            "fp": cc.fingerprint(o), "symbol": o["symbol"], "reply": a.reply})
    save_state(state)
    if not ok:
        print("Not approved (%s). Nothing happens without a clear yes for this order." % why)
        return 1
    print("Approved ticket %d (%s), your words: %r." % (a.index, o["symbol"], a.reply))
    print("Paper: python ticket.py paper --index %d    Real: place it in the app, then record it with 'placed'." % a.index)
    return 0


def open_position(state, o, price, qty, mode, now):
    pos = {"id": "%s-%d" % (o["symbol"], len(state["events"]) + 1), "symbol": o["symbol"],
           "exchange": o["exchange"], "market": o["market"], "side": o.get("position") or ("long" if o["side"] == "BUY" else "short"),
           "qty": float(qty), "entry": float(price), "stop": o["stop_loss"], "target": o["take_profit"],
           "leverage": o.get("leverage"), "fee_pct": o.get("fee_pct_per_side", 0.05), "mode": mode,
           "opened": cc.iso(now), "opened_ms": cc.ms_of(now), "fp": cc.fingerprint(o)}
    state["positions"].append(pos)
    state["events"].append({"time": cc.iso(now), "day": day_of(now), "kind": "opened", "fp": pos["fp"],
                            "symbol": pos["symbol"], "side": pos["side"], "qty": pos["qty"], "price": pos["entry"],
                            "mode": mode})
    return pos


def cmd_open(a, cfg, mode):
    state, orders, now = load_state(), load_orders(), now_of(a)
    o = pick(orders, a.index)
    st, why = status(o, state, day_of(now))
    if st != "APPROVED":
        raise cc.CoreError("ticket %d is %s (%s). It needs a PASS from crypto-risk and your yes first." % (a.index, st, why))
    price = a.price
    if price is None:
        if mode == "live":
            raise cc.CoreError("give --price: the price your real order filled at")
        price = cc.last_price(o["exchange"], o["market"], o["symbol"])
        ref = float(o.get("price") or o["entry_ref"])
        drift = abs(price / ref - 1) * 100
        if drift > 2.0:
            raise cc.CoreError("price is now %s, %.1f%% away from the planned entry %s. The plan is stale: "
                               "run it again." % (cc.fmt_price(price), drift, cc.fmt_price(ref)))
    pos = open_position(state, o, price, a.qty or o["qty"], mode, now)
    save_state(state)
    print("%s position opened: %s %s %s at %s | stop %s | target %s" % (mode.upper(), pos["side"], pos["qty"],
          pos["symbol"], cc.fmt_price(pos["entry"]), cc.fmt_price(pos["stop"]), cc.fmt_price(pos["target"])))
    print("Check it any time: python ticket.py positions")
    return 0


def pnl(pos, price):
    sgn = 1 if pos["side"] == "long" else -1
    gross = (float(price) - pos["entry"]) * pos["qty"] * sgn
    fees = (pos["entry"] + float(price)) * pos["qty"] * float(pos.get("fee_pct") or 0.05) / 100.0
    return gross - fees


def close_position(state, pos, price, now, reason):
    p = pnl(pos, price)
    state["positions"] = [x for x in state["positions"] if x["id"] != pos["id"]]
    state["events"].append({"time": cc.iso(now), "day": day_of(now), "kind": "closed", "symbol": pos["symbol"],
                            "side": pos["side"], "qty": pos["qty"], "entry": pos["entry"], "price": float(price),
                            "pnl_usdt": round(p, 4), "mode": pos["mode"], "reason": reason, "id": pos["id"]})
    return p


def cmd_positions(a, cfg):
    state, now = load_state(), now_of(a)
    if not state["positions"]:
        print("No open positions.")
        return 0
    changed = False
    for pos in list(state["positions"]):
        try:
            last = cc.last_price(pos["exchange"], pos["market"], pos["symbol"])
        except cc.CoreError as e:
            print("%s: no price (%s)" % (pos["symbol"], e))
            continue
        hit = None
        if pos["mode"] == "paper":
            try:
                bars = cc.klines(pos["exchange"], pos["market"], pos["symbol"], "1m", limit=1000)
                for b in bars:
                    if b["t"] + 60000 <= pos.get("opened_ms", 0):
                        continue
                    lo_hit = b["l"] <= pos["stop"] if pos["side"] == "long" else b["h"] >= pos["stop"]
                    tp_hit = b["h"] >= pos["target"] if pos["side"] == "long" else b["l"] <= pos["target"]
                    if lo_hit:
                        hit = ("stop", pos["stop"])
                        break
                    if tp_hit:
                        hit = ("target", pos["target"])
                        break
            except cc.CoreError:
                pass
        if hit:
            p = close_position(state, pos, hit[1], now, hit[0])
            changed = True
            print("PAPER %s %s closed at %s by the %s: %s" % (pos["side"], pos["symbol"], cc.fmt_price(hit[1]),
                                                              hit[0], cc.fmt_usd(p)))
            cc.notify(cfg, "%s %s hit" % (pos["symbol"], hit[0]), "P/L %s" % cc.fmt_usd(p))
            continue
        u = pnl(pos, last)
        print("%-5s %s %s %s | entry %s now %s | P/L %s | stop %s target %s" % (pos["mode"].upper(), pos["side"],
              pos["qty"], pos["symbol"], cc.fmt_price(pos["entry"]), cc.fmt_price(last), cc.fmt_usd(u),
              cc.fmt_price(pos["stop"]), cc.fmt_price(pos["target"])))
    if changed:
        save_state(state)
    return 0


def cmd_close(a, cfg):
    state, now = load_state(), now_of(a)
    sym = cc.norm_symbol(a.symbol)
    pos = next((p for p in state["positions"] if p["symbol"] == sym), None)
    if not pos:
        raise cc.CoreError("no open %s position" % sym)
    price = a.price if a.price is not None else cc.last_price(pos["exchange"], pos["market"], sym)
    p = close_position(state, pos, price, now, a.reason)
    save_state(state)
    print("Closed %s %s %s at %s: %s %s" % (pos["mode"], pos["side"], sym, cc.fmt_price(price),
                                            "profit" if p >= 0 else "loss", cc.fmt_usd(abs(p))))
    return 0


def cmd_log(a, cfg):
    state, day = load_state(), day_of(now_of(a))
    closed = [e for e in state["events"] if e["kind"] == "closed"]
    if not closed:
        print("No closed trades yet.")
    wins = [e for e in closed if e["pnl_usdt"] > 0]
    for e in closed[-30:]:
        print("%s %-5s %-5s %-12s %s -> %s  %s (%s)" % (e["time"][:16], e["mode"], e["side"], e["symbol"],
              cc.fmt_price(e["entry"]), cc.fmt_price(e["price"]), cc.fmt_usd(e["pnl_usdt"]), e.get("reason", "")))
    if closed:
        total = sum(e["pnl_usdt"] for e in closed)
        today = sum(e["pnl_usdt"] for e in closed if e["day"] == day)
        print("\n%d trades | win rate %.0f%% | total %s | today %s" % (len(closed), len(wins) / len(closed) * 100,
                                                                    cc.fmt_usd(total), cc.fmt_usd(today)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    cmds = {n: sub.add_parser(n) for n in ("show", "approve", "paper", "placed", "positions", "close", "log")}
    for q in cmds.values():
        q.add_argument("--config", default=cc.CONFIG_PATH)
        q.add_argument("--offline")
        q.add_argument("--now")
    for n in ("approve", "paper", "placed"):
        cmds[n].add_argument("--index", type=int, default=1)
    cmds["approve"].add_argument("--reply", required=True, help="the user's exact words")
    for n in ("paper", "placed"):
        cmds[n].add_argument("--price", type=float)
        cmds[n].add_argument("--qty", type=float)
    cmds["close"].add_argument("--symbol", required=True)
    cmds["close"].add_argument("--price", type=float)
    cmds["close"].add_argument("--reason", default="manual")
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    if a.cmd == "paper":
        return cmd_open(a, cfg, "paper")
    if a.cmd == "placed":
        return cmd_open(a, cfg, "live")
    return {"show": cmd_show, "approve": cmd_approve, "positions": cmd_positions, "close": cmd_close,
            "log": cmd_log}[a.cmd](a, cfg)


if __name__ == "__main__":
    sys.exit(cc.run(main))
