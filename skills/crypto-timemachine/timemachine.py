#!/usr/bin/env python3
"""crypto-timemachine: replay a trade thousands of times before you risk a dollar.

  python timemachine.py run                 (reads trader/plan.json from crypto-exit)
  python timemachine.py run --symbol SOLUSDT --side long --entry 180 --stop 176 --target 188
                            [--interval 15m] [--horizon 48] [--replays 10000] [--bars 1000]

Two honest answers:
  1. Simulation: 10,000 future paths stitched together from this coin's OWN
     recent candles (blocks of 6 candles kept in order, so trends and volatility
     bursts stay realistic). Each path runs until the stop, the target, or the
     horizon (default 48 candles). A candle that touches both counts as the stop.
  2. History: every past candle in the data, entered at its close with the same
     % stop and % target, followed forward the same way.

Verdict compares the win rate to the break-even win rate your reward:risk needs
(fees included). Past candles are not a promise about future ones.
Writes trader/timemachine.json.
"""
import argparse
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

BLOCK = 6
NOTE = "These odds come from this coin's past candles. The future can be different, especially around news."


def moves(bars):
    """Each candle as ratios to the previous close: (open, high, low, close)."""
    out = []
    for i in range(1, len(bars)):
        pc = bars[i - 1]["c"]
        b = bars[i]
        if pc <= 0:
            continue
        out.append((b["o"] / pc, b["h"] / pc, b["l"] / pc, b["c"] / pc))
    return out


def walk(path_moves, entry, stop, target, long):
    """Follow one path. Returns (outcome, bars_taken, exit_price)."""
    px = entry
    for k, (o, h, l, c) in enumerate(path_moves, 1):
        hi, lo = px * h, px * l
        if long:
            if lo <= stop:
                return "stop", k, stop
            if hi >= target:
                return "target", k, target
        else:
            if hi >= stop:
                return "stop", k, stop
            if lo <= target:
                return "target", k, target
        px = px * c
    return "neither", len(path_moves), px


def simulate(mv, entry, stop, target, side, horizon=48, replays=10000, seed=7, block=BLOCK):
    rng = random.Random(seed)
    long = side == "long"
    n = len(mv)
    if n < block * 4:
        raise cc.CoreError("not enough candles to simulate (%d)" % n)
    res = {"stop": 0, "target": 0, "neither": 0}
    times = {"stop": [], "target": []}
    finals = []
    for _ in range(replays):
        path = []
        while len(path) < horizon:
            s = rng.randrange(0, n - block)
            path.extend(mv[s:s + block])
        out, k, px = walk(path[:horizon], entry, stop, target, long)
        res[out] += 1
        if out in times:
            times[out].append(k)
        finals.append(px)
    finals.sort()

    def q(p):
        return finals[min(len(finals) - 1, int(p * len(finals)))]
    return {"replays": replays, "win": res["target"] / replays, "loss": res["stop"] / replays,
            "neither": res["neither"] / replays,
            "median_bars_to_target": median(times["target"]), "median_bars_to_stop": median(times["stop"]),
            "price_bands": {"p5": q(0.05), "p25": q(0.25), "p50": q(0.5), "p75": q(0.75), "p95": q(0.95)}}


def median(xs):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[len(xs) // 2]


def history(bars, entry, stop, target, side, horizon=48, step=1):
    """Every past candle: enter at its close with the same % distances."""
    long = side == "long"
    sp = abs(entry - stop) / entry
    tp = abs(target - entry) / entry
    counts = {"stop": 0, "target": 0, "neither": 0}
    i = 0
    while i + horizon < len(bars):
        e = bars[i]["c"]
        s = e * (1 - sp) if long else e * (1 + sp)
        t = e * (1 + tp) if long else e * (1 - tp)
        out = "neither"
        for b in bars[i + 1:i + 1 + horizon]:
            if long:
                if b["l"] <= s:
                    out = "stop"
                    break
                if b["h"] >= t:
                    out = "target"
                    break
            else:
                if b["h"] >= s:
                    out = "stop"
                    break
                if b["l"] <= t:
                    out = "target"
                    break
        counts[out] += 1
        i += step
    total = sum(counts.values())
    if not total:
        return None
    return {"trades": total, "win": counts["target"] / total, "loss": counts["stop"] / total,
            "neither": counts["neither"] / total}


def expectancy(win, loss, rr_net):
    """Average result in R per trade, counting 'neither' as zero."""
    return win * rr_net - loss * 1.0


def verdict(win, loss, rr_net):
    decided = win + loss
    if decided < 0.05:
        return "UNCLEAR", "most paths hit neither the stop nor the target in time; widen the horizon or move the levels"
    wr = win / decided
    be = 1.0 / (1 + rr_net) if rr_net > 0 else 1.0
    edge = wr - be
    if edge > 0.08:
        return "EDGE", "wins %.0f%% of decided paths vs %.0f%% needed to break even" % (wr * 100, be * 100)
    if edge > 0.02:
        return "SLIGHT EDGE", "wins %.0f%% vs %.0f%% needed; thin margin" % (wr * 100, be * 100)
    if edge > -0.03:
        return "COIN FLIP", "wins %.0f%% vs %.0f%% needed; no real edge after fees" % (wr * 100, be * 100)
    return "NEGATIVE", "wins only %.0f%% vs %.0f%% needed; this trade loses money on average" % (wr * 100, be * 100)


def load_plan(a):
    if a.symbol:
        need = [x for x in ("entry", "stop", "target") if getattr(a, x) is None]
        if need:
            raise cc.CoreError("with --symbol also give --%s" % " --".join(need))
        return {"symbol": cc.norm_symbol(a.symbol), "side": a.side, "entry": a.entry, "stop": a.stop,
                "target": a.target}
    p = cc.read_json("trader/plan.json", what="trader/plan.json (run /crypto-exit first, or pass --symbol ...)")
    return p


def cmd_run(a, cfg):
    plan = load_plan(a)
    ex, mk = cc.pick_market(a, cfg)
    if not a.exchange and plan.get("exchange"):
        ex, mk = plan["exchange"], plan.get("market", mk)
    itv = a.interval or plan.get("interval") or "15m"
    side = plan.get("side", "long")
    entry, stop, target = float(plan["entry"]), float(plan["stop"]), float(plan["target"])
    bars = cc.closed_bars(cc.klines(ex, mk, plan["symbol"], itv, limit=a.bars), itv,
                          cc.parse_now(a.now) if a.now else None)
    if len(bars) < 100:
        raise cc.CoreError("only %d candles of history; need 100+" % len(bars))
    fee = cc.fee_pct(cfg, ex, mk) / 100.0 * 2 * entry
    risk, reward = abs(entry - stop), abs(target - entry)
    rr_net = (reward - fee) / (risk + fee)
    sim = simulate(moves(bars), entry, stop, target, side, a.horizon, a.replays, a.seed)
    hist = history(bars, entry, stop, target, side, a.horizon)
    v, why = verdict(sim["win"], sim["loss"], rr_net)
    doc = {"symbol": plan["symbol"], "exchange": ex, "market": mk, "interval": itv, "side": side,
           "entry": entry, "stop": stop, "target": target, "horizon_bars": a.horizon,
           "horizon_hours": round(a.horizon * cc.INTERVAL_SECONDS[itv] / 3600.0, 1),
           "reward_risk_after_fees": round(rr_net, 2), "simulation": sim, "history": hist,
           "expectancy_R": round(expectancy(sim["win"], sim["loss"], rr_net), 3),
           "verdict": v, "why": why, "candles_used": len(bars), "created": cc.iso(), "note": NOTE}
    cc.write_json("trader/timemachine.json", doc)
    print(report(doc))
    return 0


def report(d):
    s, h = d["simulation"], d["history"]
    L = ["TIME MACHINE  %s %s  (%s %s, %s candles, next %d candles = %.1f h)"
         % (d["symbol"], d["side"].upper(), d["exchange"], d["market"], d["interval"], d["horizon_bars"], d["horizon_hours"]),
         "  entry %s | stop %s | target %s | reward:risk after fees %.2f"
         % (cc.fmt_price(d["entry"]), cc.fmt_price(d["stop"]), cc.fmt_price(d["target"]), d["reward_risk_after_fees"]),
         "",
         "  %d simulated futures from %d real candles:" % (s["replays"], d["candles_used"]),
         "    target hit first   %5.1f%%" % (s["win"] * 100),
         "    stop hit first     %5.1f%%" % (s["loss"] * 100),
         "    neither in time    %5.1f%%" % (s["neither"] * 100)]
    if s.get("median_bars_to_target"):
        L.append("    typical time to target: %d candles" % s["median_bars_to_target"])
    b = s["price_bands"]
    L.append("    where the trade ended: 90%% of paths between %s and %s, middle %s"
             % (cc.fmt_price(b["p5"]), cc.fmt_price(b["p95"]), cc.fmt_price(b["p50"])))
    if h:
        L += ["", "  History: %d past candles entered the same way:" % h["trades"],
              "    target %5.1f%% | stop %5.1f%% | neither %5.1f%%" % (h["win"] * 100, h["loss"] * 100, h["neither"] * 100)]
    L += ["", "  Average result per trade: %+.2f R" % d["expectancy_R"],
          "  VERDICT: %s - %s" % (d["verdict"], d["why"]), "  " + d["note"]]
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    cc.add_market_args(r)
    r.add_argument("--symbol")
    r.add_argument("--side", choices=("long", "short"), default="long")
    r.add_argument("--entry", type=float)
    r.add_argument("--stop", type=float)
    r.add_argument("--target", type=float)
    r.add_argument("--interval")
    r.add_argument("--horizon", type=int, default=48)
    r.add_argument("--replays", type=int, default=10000)
    r.add_argument("--bars", type=int, default=1000)
    r.add_argument("--seed", type=int, default=7)
    r.add_argument("--now")
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    return cmd_run(a, cfg)


if __name__ == "__main__":
    sys.exit(cc.run(main))
