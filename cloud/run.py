#!/usr/bin/env python3
"""One cloud run (GitHub Actions): pick a reachable exchange, run the autopilot with Auto Paper,
and write trader/status.json for the iPhone page. Paper trading only; no keys, no real orders."""
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, "skills", "crypto-scanner"))
import cryptocore as cc  # noqa: E402

os.makedirs("trader", exist_ok=True)
if not os.path.exists(cc.CONFIG_PATH):
    shutil.copy("trader/config.default.json", cc.CONFIG_PATH)
cfg = cc.read_json(cc.CONFIG_PATH)
cfg.update({"paper": True, "auto_paper": True, "phone_access": False})
if not cfg.get("ntfy_topic"):
    import secrets
    cfg["ntfy_topic"] = "ct-" + secrets.token_hex(6)   # phone alerts: subscribe to this in the ntfy app

# GitHub's computers are in the USA, where Binance answers 451. Use Binance if it answers, else MEXC.
reach = {}
for ex in ("binance", "mexc"):
    try:
        cc.last_price(ex, "futures", "BTCUSDT")
        reach[ex] = "ok"
    except cc.CoreError as e:
        reach[ex] = str(e)[:160]
want = cfg.get("cloud_exchange") or "binance"
cfg["exchange"] = want if reach.get(want) == "ok" else ("mexc" if reach.get("mexc") == "ok" else want)
cfg["market"] = "futures"
cc.write_json(cc.CONFIG_PATH, cfg)

status = {"time": cc.iso(), "exchange": cfg["exchange"], "reach": reach, "ok": False, "output": ""}
if "ok" not in reach.values():
    status["output"] = "No exchange reachable from the cloud right now."
else:
    p = subprocess.run([sys.executable, "autopilot.py", "--auto-paper", "--top", "40"],
                       capture_output=True, text=True, timeout=1500, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    status["ok"] = p.returncode == 0
    status["output"] = (p.stdout + ("\n" + p.stderr if p.returncode else ""))[-6000:]
hist = cc.read_json("trader/state/runs.json", default={"runs": []})
hist["runs"] = (hist["runs"] + [{"time": status["time"], "exchange": status["exchange"], "ok": status["ok"],
                                 "opened": "AUTO PAPER trade opened" in status["output"]}])[-200:]
cc.write_json("trader/state/runs.json", hist)
cc.write_json("trader/status.json", status)
print(status["output"])
print("reach:", reach, "-> using", cfg["exchange"])
