#!/usr/bin/env python3
"""Crypto Trader dashboard: a local web page for all 11 skills.

  python dashboard.py            -> opens http://127.0.0.1:8765 in your browser

By default it runs only on this computer (127.0.0.1). With "phone_access": true it is
also reachable from your phone on the same WiFi, locked by a secret key (QR code in Settings).
Public market data only. No API keys. It never places a real order.
"""
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
SK = os.path.join(ROOT, "skills")
sys.path.insert(0, os.path.join(SK, "crypto-scanner"))
import cryptocore as cc  # noqa: E402

PORT = int(os.environ.get("CRYPTO_DASH_PORT", "8765"))
KEY_PATH = os.path.join(ROOT, "trader", "state", "phone_key.txt")
STATIC = {"/manifest.json": ("manifest.json", "application/manifest+json"), "/sw.js": ("sw.js", "text/javascript"),
          "/icon-192.png": ("icon-192.png", "image/png"), "/icon-512.png": ("icon-512.png", "image/png")}
SYM = re.compile(r"^[A-Za-z0-9]{2,20}$")
INTERVALS = set(cc.INTERVAL_SECONDS)
SCRIPTS = {"scan": "crypto-scanner/scan.py", "entry": "crypto-entry/entry.py", "exit": "crypto-exit/exit.py",
           "tm": "crypto-timemachine/timemachine.py", "budget": "crypto-budget/size.py",
           "risk": "crypto-risk/check.py", "broker": "crypto-broker/ticket.py", "alerts": "crypto-alerts/alerts.py",
           "news": "crypto-news/news.py", "funding": "crypto-funding/funding.py",
           "coin": "crypto-coininfo/coininfo.py"}
LOCK = threading.Lock()


class Bad(Exception):
    pass


def sym(v):
    v = str(v or "").strip()
    if not SYM.match(v):
        raise Bad("coin name %r is not valid" % v)
    return cc.norm_symbol(v)


def syms(v, limit=15):
    out = [sym(x) for x in re.split(r"[,\s]+", str(v or "")) if x.strip()]
    if not out:
        raise Bad("give at least one coin")
    return out[:limit]


def num(v, what, lo=None, hi=None):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise Bad("%s must be a number" % what)
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise Bad("%s is out of range" % what)
    return x


def pick(v, allowed, what):
    if v not in allowed:
        raise Bad("%s must be one of %s" % (what, ", ".join(sorted(allowed))))
    return v


def rule(v, kinds, what):
    v = str(v or "").strip().lower()
    if v in ("swing", "range") and "swing" in kinds:
        return v
    m = re.match(r"^([a-z]+):([0-9]*\.?[0-9]+)$", v)
    if not m or m.group(1) not in kinds:
        raise Bad("%s must look like %s" % (what, " / ".join(k + ":N" for k in kinds if k not in ("swing", "range"))))
    return v


def run(script, args, timeout=240):
    cmd = [sys.executable, os.path.join(SK, SCRIPTS[script])] + [str(a) for a in args]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env)
        return {"cmd": script + " " + " ".join(str(a) for a in args), "code": p.returncode,
                "out": (p.stdout or "") + (("\n" + p.stderr) if p.stderr.strip() and p.returncode else "")}
    except subprocess.TimeoutExpired:
        return {"cmd": script, "code": 124, "out": "Took too long (over %ds). Try fewer coins." % timeout}


def market_args(p):
    a = []
    if p.get("exchange"):
        a += ["--exchange", pick(p["exchange"], {"binance", "mexc"}, "exchange")]
    if p.get("market"):
        a += ["--market", pick(p["market"], {"spot", "futures"}, "market")]
    return a


def action(name, p):
    m = market_args(p)
    if name == "scan":
        a = ["scan", "--interval", pick(p.get("interval", "15m"), INTERVALS, "interval"),
             "--side", pick(p.get("side", "both"), {"both", "long", "short"}, "side"),
             "--top", str(int(num(p.get("top", 40), "top", 5, 150))), "--watch", "5"]
        if p.get("symbols"):
            a += ["--symbols", ",".join(syms(p["symbols"], 40))]
        if p.get("fresh"):
            a += ["--fresh", "--min-volume", str(num(p.get("min_volume", 5e6), "min volume", 0))]
        return [run("scan", a + m)]
    if name == "funding_scan":
        ex = ["--exchange", p["exchange"]] if p.get("exchange") in ("binance", "mexc") else []
        return [run("funding", ["scan"] + ex)]
    if name == "funding":
        ex = ["--exchange", p["exchange"]] if p.get("exchange") in ("binance", "mexc") else []
        return [run("funding", syms(p.get("symbols")) + ex)]
    if name == "news":
        a = ["--all"] if p.get("all") else []
        if p.get("coins"):
            a += ["--coins", ",".join(cc.base_of(s) for s in syms(p["coins"], 20))]
        return [run("news", a + m)]
    if name == "coininfo":
        coins = [cc.base_of(s) for s in syms(p.get("coins"), 6)]
        return [run("coin", (["compare"] if len(coins) > 1 else []) + coins)]
    if name == "entry":
        return [run("entry", ["check", sym(p.get("symbol")), "--setup",
                              pick(p.get("setup", "breakout"), {"breakout", "orb", "pullback", "level"}, "setup"),
                              "--side", pick(p.get("side", "long"), {"long", "short"}, "side"),
                              "--interval", pick(p.get("interval", "15m"), INTERVALS, "interval")]
                    + (["--level", str(num(p["level"], "level", 0))] if p.get("level") else []) + m)]
    if name == "plan":
        a = ["plan", sym(p.get("symbol")), "--side", pick(p.get("side", "long"), {"long", "short"}, "side"),
             "--stop", rule(p.get("stop", "atr:1.5"), ("atr", "pct", "price", "swing", "range"), "stop"),
             "--target", rule(p.get("target", "r:2"), ("r", "pct", "price"), "target"),
             "--interval", pick(p.get("interval", "15m"), INTERVALS, "interval")]
        if p.get("entry"):
            a += ["--entry", str(num(p["entry"], "entry", 0))]
        if p.get("leverage"):
            a += ["--leverage", str(num(p["leverage"], "leverage", 1, 125))]
        out = [run("exit", a + m)]
        if out[0]["code"] != 0:
            return out
        out.append(run("tm", ["run", "--replays", "5000"]))
        out.append(run("budget", ["plan"]))
        if out[-1]["code"] == 0:
            out.append(run("risk", []))
            out.append(run("broker", ["show"]))
        return out
    if name == "approve":
        reply = str(p.get("reply", ""))[:200]
        return [run("broker", ["approve", "--index", str(int(num(p.get("index", 1), "index", 1, 20))), "--reply", reply])]
    if name == "paper":
        return [run("broker", ["paper", "--index", str(int(num(p.get("index", 1), "index", 1, 20)))])]
    if name == "placed":
        return [run("broker", ["placed", "--index", str(int(num(p.get("index", 1), "index", 1, 20))),
                               "--price", str(num(p.get("price"), "fill price", 0))])]
    if name == "positions":
        return [run("broker", ["positions"])]
    if name == "close":
        a = ["close", "--symbol", sym(p.get("symbol"))]
        if p.get("price"):
            a += ["--price", str(num(p["price"], "price", 0))]
        return [run("broker", a)]
    if name == "log":
        return [run("broker", ["log"])]
    if name == "limits":
        return [run("risk", ["limits"])]
    if name == "alert_add":
        return [run("alerts", ["add", sym(p.get("symbol")),
                               pick(p.get("kind"), {"above", "below", "move", "funding"}, "kind"),
                               str(num(p.get("value"), "value", 0))] + m)]
    if name == "alert_plan":
        return [run("alerts", ["from-plan"])]
    if name == "alerts_check":
        return [run("alerts", ["check"])]
    if name == "alert_remove":
        return [run("alerts", ["remove", str(int(num(p.get("index"), "index", 1, 500)))])]
    if name == "alerts_reset":
        return [run("alerts", ["reset"])]
    if name == "autopilot":
        a = [sys.executable, os.path.join(ROOT, "autopilot.py"), "--interval",
             pick(p.get("interval", "15m"), INTERVALS, "interval"), "--top", str(int(num(p.get("top", 40), "top", 5, 150)))]
        r = subprocess.run(a, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=900, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        return [{"cmd": "autopilot", "code": r.returncode, "out": r.stdout + (r.stderr if r.returncode else "")}]
    if name == "approve_paper":
        idx = str(int(num(p.get("index", 1), "index", 1, 20)))
        first = run("broker", ["approve", "--index", idx, "--reply", str(p.get("reply", ""))[:200]])
        if first["code"] != 0:
            return [first]
        return [first, run("broker", ["paper", "--index", idx])]
    if name == "setup_check":
        p2 = subprocess.run([sys.executable, os.path.join(ROOT, "check_setup.py")], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=180)
        return [{"cmd": "setup check", "code": p2.returncode, "out": p2.stdout + p2.stderr}]
    raise Bad("unknown action %s" % name)


def read(path, default=None):
    try:
        return cc.read_json(os.path.join(ROOT, path), default=default if default is not None else {})
    except cc.CoreError:
        return default if default is not None else {}


def state():
    cfg = cc.load_config(os.path.join(ROOT, cc.CONFIG_PATH), create=True)
    broker = read("trader/state/broker.json", {"events": [], "positions": []})
    closed = [e for e in broker.get("events", []) if e.get("kind") == "closed"]
    day = cc.utc_now().strftime("%Y-%m-%d")
    return {"config": cfg, "watchlist": read("trader/watchlist.json", {}).get("symbols") or cfg.get("watchlist", []),
            "positions": broker.get("positions", []), "closed": closed[-50:],
            "today_pnl": sum(e.get("pnl_usdt", 0) for e in closed if e.get("day") == day),
            "total_pnl": sum(e.get("pnl_usdt", 0) for e in closed),
            "alerts": read("trader/alerts.json", {"alerts": []}).get("alerts", []),
            "scan": read("trader/scan.json"), "plan": read("trader/plan.json"), "orders": read("trader/orders.json"),
            "tm": read("trader/timemachine.json"), "funding": read("trader/funding.json"),
            "autopilot": read("trader/autopilot.json"), "phone_access": bool(cfg.get("phone_access")),
            "auto": dict(AUTO)}


def prices(symbols, ex, mk):
    out = {}
    try:
        tk = {t["symbol"]: t for t in cc.tickers(ex, mk)}
        for s in symbols:
            if s in tk:
                out[s] = {"last": tk[s]["last"], "change_pct": tk[s]["change_pct"]}
    except cc.CoreError as e:
        out["_error"] = str(e)
    return out


CONFIG_KEYS = {"exchange": str, "market": str, "account_usdt": float, "risk_per_trade_pct": float,
               "daily_loss_limit_pct": float, "max_leverage": float, "default_leverage": float,
               "max_open_positions": int, "max_margin_pct": float, "min_reward_risk": float,
               "max_losses_in_a_row": int, "paper": bool, "ntfy_topic": str, "watchlist": list,
               "phone_access": bool, "auto_paper": bool, "auto_every_min": int}


def save_config(new):
    path = os.path.join(ROOT, cc.CONFIG_PATH)
    cur = cc.read_json(path, default=dict(cc.DEFAULTS))
    for k, t in CONFIG_KEYS.items():
        if k not in new:
            continue
        v = new[k]
        if t is list:
            v = [sym(x) for x in (v if isinstance(v, list) else re.split(r"[,\s]+", str(v))) if str(x).strip()][:30]
        elif t is bool:
            v = bool(v)
        elif t is str:
            v = str(v).strip()[:80]
        else:
            v = t(num(v, k, 0))
        cur[k] = v
    cc.check_market(cur["exchange"], cur["market"])
    if cur["max_leverage"] > 20:
        raise Bad("max leverage above 20x is not allowed here")
    if cur["risk_per_trade_pct"] > 5 or cur["daily_loss_limit_pct"] > 20:
        raise Bad("risk per trade max 5%, daily loss max 20%")
    cc.write_json(path, cur)
    return cur


def phone_key():
    try:
        with open(KEY_PATH) as f:
            k = f.read().strip()
        if len(k) >= 16:
            return k
    except OSError:
        pass
    k = secrets.token_urlsafe(18)
    os.makedirs(os.path.dirname(KEY_PATH), exist_ok=True)
    with open(KEY_PATH, "w") as f:
        f.write(k)
    return k


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # no packet is sent; this just picks the WiFi address
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body) if ctype == "application/json" else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def is_local(self):
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def allowed(self, u):
        if self.is_local():
            host = (self.headers.get("Host") or "").split(":")[0]
            if host in ("127.0.0.1", "localhost"):
                return True
            self.send(403, {"error": "local use only"})
            return False
        key = phone_key()
        cookie = self.headers.get("Cookie") or ""
        if ("ct=" + key) in cookie.replace(" ", "").split(";"):
            return True
        given = parse_qs(u.query).get("key", [""])[0]
        if given and secrets.compare_digest(given, key):
            self.send_response(302)
            self.send_header("Set-Cookie", "ct=%s; Max-Age=31536000; Path=/; HttpOnly; SameSite=Lax" % key)
            self.send_header("Location", "/")
            self.end_headers()
            return False
        self.send(403, "<h3>Locked.</h3><p>Scan the QR code from the dashboard Settings on your computer.</p>", "text/html")
        return False

    def do_GET(self):
        u = urlparse(self.path)
        if not self.allowed(u):
            return
        try:
            if u.path in STATIC:
                fn, ct = STATIC[u.path]
                with open(os.path.join(ROOT, fn), "rb") as f:
                    return self.send(200, f.read(), ct)
            if u.path == "/api/phone":
                if not self.is_local():
                    return self.send(403, {"error": "computer only"})
                cfg = cc.load_config(os.path.join(ROOT, cc.CONFIG_PATH))
                ip = lan_ip()
                on = bool(cfg.get("phone_access")) and SERVER_LAN[0]
                return self.send(200, {"enabled": bool(cfg.get("phone_access")), "running": on,
                                       "url": "http://%s:%d/?key=%s" % (ip, PORT, phone_key()) if on and ip else None})
            if u.path == "/":
                with open(os.path.join(ROOT, "dashboard.html"), "rb") as f:
                    return self.send(200, f.read(), "text/html")
            if u.path == "/api/state":
                return self.send(200, state())
            if u.path == "/api/prices":
                q = parse_qs(u.query)
                cfg = cc.load_config(os.path.join(ROOT, cc.CONFIG_PATH))
                ss = syms(q.get("symbols", [""])[0], 30)
                return self.send(200, prices(ss, cfg["exchange"], cfg["market"]))
            return self.send(404, {"error": "not found"})
        except (Bad, cc.CoreError) as e:
            return self.send(400, {"error": str(e)})

    def do_POST(self):
        if not self.allowed(urlparse(self.path)):
            return
        if self.headers.get("X-Requested-With") != "dashboard":
            return self.send(403, {"error": "bad request"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 100000)) or b"{}")
            u = urlparse(self.path)
            if u.path == "/api/shutdown":
                self.send(200, {"ok": True})
                threading.Thread(target=SERVER[0].shutdown, daemon=True).start()
                return
            if u.path == "/api/config":
                if not self.is_local():
                    return self.send(403, {"error": "settings can only be changed on the computer"})
                return self.send(200, {"config": save_config(body)})
            if u.path == "/api/run":
                with LOCK:
                    res = action(str(body.get("action")), body.get("params") or {})
                return self.send(200, {"results": res})
            return self.send(404, {"error": "not found"})
        except (Bad, cc.CoreError, ValueError) as e:
            return self.send(400, {"error": str(e)})


SERVER_LAN = [False]
SERVER = [None]
AUTO = {"on": False, "last_run": None, "next_run": None, "last_check": None, "running": False, "last_result": ""}


def self_update():
    """If this folder is a git clone (phone setup), pull new code and restart when it changed."""
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        return False
    try:
        before = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout
        subprocess.run(["git", "pull", "--ff-only", "-q"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        after = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    if before and after and before != after:
        print("New version downloaded. Restarting...", flush=True)
        try:
            SERVER[0].server_close()
        except Exception:
            pass
        os.execv(sys.executable, [sys.executable] + sys.argv)
    return False


def auto_loop():
    """Auto Paper: runs the autopilot on a timer and checks paper positions, with no page open."""
    last_run = 0.0
    last_check = 0.0
    last_update = time.time()
    while True:
        try:
            if time.time() - last_update > 3 * 3600 and not AUTO["running"]:
                last_update = time.time()
                with LOCK:
                    self_update()
            cfg = cc.load_config(os.path.join(ROOT, cc.CONFIG_PATH))
            on = bool(cfg.get("auto_paper")) and bool(cfg.get("paper", True))
            AUTO["on"] = on
            every = max(5, int(cfg.get("auto_every_min") or 15)) * 60
            now = time.time()
            if on and now - last_run >= every:
                AUTO["running"] = True
                with LOCK:
                    r = subprocess.run([sys.executable, os.path.join(ROOT, "autopilot.py"), "--auto-paper"],
                                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                       timeout=900, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
                AUTO["running"] = False
                last_run = last_check = time.time()
                AUTO["last_run"] = cc.iso()
                AUTO["last_result"] = "opened a paper trade" if "AUTO PAPER trade opened" in r.stdout else \
                    ("no trade" if r.returncode == 0 else "error: " + (r.stderr or r.stdout)[-200:])
            elif on and now - last_check >= 300:
                with LOCK:
                    run("broker", ["positions"])
                last_check = time.time()
                AUTO["last_check"] = cc.iso()
            if on:
                AUTO["next_run"] = cc.iso(cc.utc_now() + cc.datetime.timedelta(seconds=max(0, every - (time.time() - last_run))))
        except Exception as e:  # never let the loop die
            AUTO["running"] = False
            AUTO["last_result"] = "error: %s" % e
        time.sleep(20)


class Server(ThreadingHTTPServer):
    # On Windows, address reuse lets two programs share a port silently; refuse instead.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


def stop_old(port):
    """Ask older dashboards (this port and the next few) to stop, so the new version can start."""
    import urllib.request
    hosts = ["127.0.0.1"] + ([lan_ip()] if lan_ip() else [])
    key = phone_key()
    for p in range(port, port + 6):
        for h in hosts:
            try:
                req = urllib.request.Request("http://%s:%d/api/shutdown" % (h, p), data=b"{}",
                                             headers={"X-Requested-With": "dashboard", "Content-Type": "application/json",
                                                      "Cookie": "ct=" + key})
                urllib.request.urlopen(req, timeout=1.5).read()
            except Exception:
                pass
    time.sleep(1.5)


def main():
    global PORT
    os.chdir(ROOT)
    cfg = cc.load_config(os.path.join(ROOT, cc.CONFIG_PATH), create=True)
    lan = bool(cfg.get("phone_access"))
    stop_old(PORT)
    srv = None
    for port in range(PORT, PORT + 6):
        try:
            srv = Server(("0.0.0.0" if lan else "127.0.0.1", port), H)
            PORT = port
            break
        except OSError:
            continue
    if srv is None:
        print("Ports %d-%d are busy. Close other dashboard windows and try again." % (PORT, PORT + 5))
        return 1
    SERVER[0] = srv
    SERVER_LAN[0] = lan
    threading.Thread(target=auto_loop, daemon=True).start()
    url = "http://127.0.0.1:%d" % PORT
    print("Crypto Trader dashboard running at %s" % url)
    if lan:
        ip = lan_ip()
        phone_url = "http://%s:%d/?key=%s" % (ip, PORT, phone_key()) if ip else ""
        try:
            with open(os.path.join(ROOT, "trader", "state", "phone_url.txt"), "w") as f:
                f.write(phone_url)
        except OSError:
            pass
        print("Phone access ON (same WiFi): open Settings on the computer and scan the QR code.")
        print("If Windows asks about the firewall, allow it on PRIVATE networks only.")
    if cfg.get("auto_paper"):
        print("AUTO PAPER is ON: scans every %s min and opens PAPER trades by itself (never real money)."
              % cfg.get("auto_every_min", 15))
    print("Keep this window open. Close it to stop the dashboard.")
    if not os.environ.get("CRYPTO_DASH_NO_BROWSER"):
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    print("Dashboard stopped.")


if __name__ == "__main__":
    main()
