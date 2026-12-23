"""cryptocore: shared helpers for the Crypto Trader skills (Binance + MEXC).

Plain Python 3.8+, standard library only. Public market data only: no API
keys, no account access, nothing here can place an order.

Every skill folder carries its own copy of this file so each skill works on
its own. Edit the master copy and rebuild instead of editing the copies.

Markets
  exchange: "binance" or "mexc"
  market:   "spot" or "futures" (USDT-margined perpetuals)
Symbols are always written the Binance way, e.g. BTCUSDT. MEXC futures
symbols (BTC_USDT) are converted automatically.

Offline mode (tests, replays): set_offline(folder) or the CRYPTO_OFFLINE
environment variable. Raw API answers are then read from files named by
offline_name() instead of the network.
"""

import datetime
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

VERSION = "1.0"
UA = "crypto-trader-skills/1.0 (personal use; public market data)"
PAUSE = 0.12          # seconds between requests: stay far below rate limits
BACKOFF = 5.0         # seconds before one retry after 429/418/5xx
TIMEOUT = 20

EXCHANGES = ("binance", "mexc")
MARKETS = ("spot", "futures")

HOSTS = {
    ("binance", "spot"): ["https://api.binance.com", "https://api1.binance.com", "https://data-api.binance.vision"],
    ("binance", "futures"): ["https://fapi.binance.com"],
    ("mexc", "spot"): ["https://api.mexc.com"],
    # MEXC moved the futures API to api.mexc.com in Jan 2026; the old host is kept as a fallback.
    ("mexc", "futures"): ["https://api.mexc.com", "https://contract.mexc.com"],
}

INTERVAL_SECONDS = {"1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800,
                    "1h": 3600, "2h": 7200, "4h": 14400, "8h": 28800, "1d": 86400}
MEXC_SPOT_INTERVAL = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
                      "1h": "60m", "4h": "4h", "1d": "1d"}
MEXC_FUT_INTERVAL = {"1m": "Min1", "5m": "Min5", "15m": "Min15", "30m": "Min30",
                     "1h": "Min60", "4h": "Hour4", "8h": "Hour8", "1d": "Day1"}

STABLES = {"USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDP", "USDD", "PYUSD", "EUR", "EURI",
           "AEUR", "GBP", "TRY", "BRL", "USD1", "USDE", "XUSD", "BFUSD", "RLUSD", "USDS"}
LEVERAGED_WORDS = ("UP", "DOWN", "BULL", "BEAR")
# MEXC also lists gold, silver, oil, indexes and US stock tokens as USDT futures: not crypto, skip them
STOCK_NAMES = {"NVIDIA","TESLA","APPLE","MICROSOFT","GOOGLE","ALPHABET","AMAZON","META","NETFLIX","INTEL","AMD","COINBASE","MICROSTRATEGY","PALANTIR","SPACEX","OPENAI","ROBINHOOD"}
NON_CRYPTO = {"XAU", "XAG", "XPT", "XPD", "PAXG", "XAUT", "USOIL", "UKOIL", "WTI", "BRENT", "NGAS", "COPPER",
              "SPX", "NDX", "NAS100", "US30", "SP500", "DXY", "EUR", "GBP", "JPY", "CHF"}
LEVERAGED_MAJORS = {"BTC", "ETH", "BNB", "XRP", "ADA", "DOT", "LINK", "LTC", "TRX", "XLM", "EOS", "SXP",
                    "FIL", "YFI", "UNI", "AAVE", "SUSHI", "1INCH", "BCH", "XTZ", "SOL", "DOGE"}

CONFIG_PATH = "trader/config.json"
DEFAULTS = {
    "exchange": "binance",          # binance | mexc
    "market": "futures",            # spot | futures
    "account_usdt": 100.0,          # the money you trade with, in USDT
    "risk_per_trade_pct": 1.0,      # max loss per trade, % of account
    "daily_loss_limit_pct": 3.0,    # stop trading for the day after losing this much
    "max_leverage": 5,              # futures only
    "default_leverage": 3,
    "max_open_positions": 3,
    "max_margin_pct": 30.0,         # max margin one trade may use, % of account
    "min_reward_risk": 1.5,
    "max_losses_in_a_row": 3,       # cooldown for the day after this many losers
    "taker_fee_pct": None,          # None = exchange default
    "maintenance_margin_pct": 0.5,  # used for the liquidation estimate
    "tz_offset_hours": 5,           # Pakistan time (PKT, UTC+5) for display
    "paper": True,                  # paper trading by default
    "ntfy_topic": "",               # optional phone alerts via ntfy.sh
    "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
}
DEFAULT_FEES = {("binance", "spot"): 0.10, ("binance", "futures"): 0.05,
                ("mexc", "spot"): 0.05, ("mexc", "futures"): 0.02}


class CoreError(Exception):
    """A problem worth showing the user in plain words."""


# ----------------------------------------------------------------- config / files

def read_json(path, default=None, what=None):
    if not os.path.exists(path):
        if default is not None:
            return default
        raise CoreError("%s not found (%s)." % (what or "file", path))
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except ValueError as e:
        raise CoreError("%s is not valid JSON: %s" % (path, e))


def write_json(path, doc):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def load_config(path=CONFIG_PATH, create=False):
    cfg = dict(DEFAULTS)
    if os.path.exists(path):
        user = read_json(path)
        if not isinstance(user, dict):
            raise CoreError("%s must hold a JSON object." % path)
        cfg.update({k: v for k, v in user.items() if not k.startswith("_")})
    elif create:
        write_json(path, DEFAULTS)
    cfg["exchange"] = str(cfg["exchange"]).lower()
    cfg["market"] = str(cfg["market"]).lower()
    check_market(cfg["exchange"], cfg["market"])
    return cfg


def check_market(exchange, market):
    if exchange not in EXCHANGES:
        raise CoreError("exchange must be binance or mexc, not %r." % exchange)
    if market not in MARKETS:
        raise CoreError("market must be spot or futures, not %r." % market)


def pick_market(args, cfg):
    """Command-line --exchange/--market win over the config file."""
    ex = (getattr(args, "exchange", None) or cfg["exchange"]).lower()
    mk = (getattr(args, "market", None) or cfg["market"]).lower()
    check_market(ex, mk)
    return ex, mk


def fee_pct(cfg, exchange, market):
    v = cfg.get("taker_fee_pct")
    return float(v) if v is not None else DEFAULT_FEES[(exchange, market)]


def add_market_args(p):
    p.add_argument("--exchange", choices=EXCHANGES, help="binance or mexc (default: config)")
    p.add_argument("--market", choices=MARKETS, help="spot or futures (default: config)")
    p.add_argument("--config", default=CONFIG_PATH)
    p.add_argument("--offline", help="read saved API answers from this folder instead of the network")


# ----------------------------------------------------------------- time

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def parse_now(text):
    """'2026-12-06 10:15' (UTC) -> naive UTC datetime. None -> now."""
    if not text:
        return utc_now()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text.strip(), fmt)
        except ValueError:
            pass
    raise CoreError("--now must look like 2026-12-06 10:15 (UTC).")


def ms_of(dt):
    return int((dt - datetime.datetime(1970, 1, 1)).total_seconds() * 1000)


def dt_of(ms):
    return datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=int(ms))


def fmt_time(ms_or_dt, tz_hours=5, with_utc=True):
    dt = dt_of(ms_or_dt) if isinstance(ms_or_dt, (int, float)) else ms_or_dt
    local = dt + datetime.timedelta(hours=tz_hours)
    label = "PKT" if tz_hours == 5 else "UTC%+g" % tz_hours
    if with_utc and tz_hours:
        return "%s %s (%s UTC)" % (local.strftime("%d %b %H:%M"), label, dt.strftime("%H:%M"))
    return "%s %s" % (local.strftime("%d %b %H:%M"), label if tz_hours else "UTC")


def iso(dt=None):
    return (dt or utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


# ----------------------------------------------------------------- numbers

def D(x):
    return Decimal(str(x))


def round_step(x, step, mode="down"):
    """Round x to a multiple of step (exchange tick size / lot size)."""
    if not step or float(step) <= 0:
        return float(x)
    q = D(x) / D(step)
    q = q.quantize(Decimal(1), rounding=ROUND_DOWN if mode == "down" else ROUND_HALF_UP)
    return float(q * D(step))


def decimals_of(step):
    s = ("%.12f" % float(step)).rstrip("0")
    return len(s.split(".")[1]) if "." in s else 0


def fmt_price(x):
    if x is None:
        return "-"
    x = float(x)
    a = abs(x)
    if a >= 1000:
        return "{:,.2f}".format(x)
    if a >= 1:
        return "%.4f" % x
    if a >= 0.01:
        return "%.5f" % x
    if a == 0:
        return "0"
    return "%.8f" % x


def fmt_usd(x):
    return "-" if x is None else "${:,.2f}".format(float(x))


def pct(a, b):
    return None if not b else (float(a) / float(b) - 1.0) * 100.0


# ----------------------------------------------------------------- symbols

def norm_symbol(sym):
    s = str(sym).upper().replace("/", "").replace("-", "").replace("_", "").strip()
    if s and not s.endswith(("USDT", "USDC")):
        s += "USDT"
    return s


def mexc_fut_symbol(sym):
    s = norm_symbol(sym)
    for q in ("USDT", "USDC"):
        if s.endswith(q):
            return s[:-len(q)] + "_" + q
    return s


def base_of(sym):
    s = norm_symbol(sym)
    for q in ("USDT", "USDC"):
        if s.endswith(q):
            return s[:-len(q)]
    return s


def tradable(sym):
    """USDT pair, not a stablecoin pair, not a leveraged token."""
    s = norm_symbol(sym)
    if not s.endswith("USDT"):
        return False
    base = s[:-4]
    if not base or base in STABLES or base in NON_CRYPTO or base in STOCK_NAMES or base.endswith("STOCK"):
        return False
    # leveraged tokens: BTCUP, ETHDOWN, BTC3L, ETH5S ... (real coins like SYRUP or JUP stay in)
    if any(base.endswith(w) and base[:-len(w)] in LEVERAGED_MAJORS for w in LEVERAGED_WORDS):
        return False
    if len(base) > 2 and base[-2] in "2345" and base[-1] in "LS":
        return False
    return base.isalnum()


# ----------------------------------------------------------------- network / offline

_OFFLINE = os.environ.get("CRYPTO_OFFLINE") or None
SLEEP = time.sleep  # tests swap this out
_last = [0.0]


def set_offline(folder):
    global _OFFLINE
    _OFFLINE = folder or None


def offline_name(exchange, market, kind, symbol="all", interval=""):
    parts = [exchange, market, kind, norm_symbol(symbol) if symbol not in ("all", "") else "all"]
    if interval:
        parts.append(interval)
    return "-".join(parts) + ".json"


def _read_offline(name):
    path = os.path.join(_OFFLINE, name)
    if not os.path.exists(path):
        raise CoreError("offline file missing: %s" % path)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def http_json(url, params=None, timeout=TIMEOUT):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    wait = PAUSE - (time.time() - _last[0])
    if wait > 0:
        SLEEP(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in (1, 2):
        try:
            _last[0] = time.time()
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (418, 429) or e.code >= 500:
                if attempt == 1:
                    SLEEP(BACKOFF)
                    continue
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            if e.code == 451 or e.code == 403:
                raise CoreError("HTTP %d from %s. This exchange may be blocked on your network "
                                "or in your country. Try a VPN or the other exchange." % (e.code, url.split("?")[0]))
            raise CoreError("HTTP %d from %s %s" % (e.code, url.split("?")[0], body))
        except (urllib.error.URLError, OSError) as e:
            if attempt == 1:
                SLEEP(1.0)
                continue
            raise CoreError("Could not reach %s (%s). Check your internet." % (url.split("?")[0], e))
        except ValueError:
            raise CoreError("Not JSON from %s" % url.split("?")[0])


def api(exchange, market, path, params=None, offline=None):
    """GET one endpoint, trying each host. offline=(kind, symbol, interval)."""
    if _OFFLINE:
        kind, sym, itv = offline
        return _read_offline(offline_name(exchange, market, kind, sym, itv))
    err = None
    for host in HOSTS[(exchange, market)]:
        try:
            doc = http_json(host + path, params)
            if exchange == "mexc" and market == "futures" and isinstance(doc, dict) and doc.get("success") is False:
                raise CoreError("MEXC said: %s" % (doc.get("message") or doc.get("code")))
            return doc
        except CoreError as e:
            err = e
    raise err


def get_text(url, timeout=TIMEOUT, offline_file=None):
    """Plain GET for RSS feeds and the like."""
    if _OFFLINE and offline_file:
        path = os.path.join(_OFFLINE, offline_file)
        if not os.path.exists(path):
            raise CoreError("offline file missing: %s" % path)
        with open(path, "rb") as f:
            return f.read()
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 " + UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except (urllib.error.URLError, OSError) as e:
        raise CoreError("Could not read %s (%s)" % (url, e))


# ----------------------------------------------------------------- market data

def _bar(t, o, h, l, c, v, qv):
    return {"t": int(t), "o": float(o), "h": float(h), "l": float(l), "c": float(c),
            "v": float(v), "qv": float(qv) if qv is not None else float(v) * float(c)}


def parse_klines(exchange, market, doc, interval):
    bars = []
    if exchange == "mexc" and market == "futures":
        d = doc.get("data", doc) if isinstance(doc, dict) else {}
        times = d.get("time") or []
        for i, t in enumerate(times):
            amt = (d.get("amount") or [None] * len(times))[i]
            bars.append(_bar(int(t) * 1000, d["open"][i], d["high"][i], d["low"][i], d["close"][i],
                             d["vol"][i], amt))
    else:
        for row in doc or []:
            qv = row[7] if len(row) > 7 else None
            bars.append(_bar(row[0], row[1], row[2], row[3], row[4], row[5], qv))
    bars.sort(key=lambda b: b["t"])
    return bars


def klines(exchange, market, symbol, interval="15m", limit=500, end_ms=None):
    """Closed and forming bars, oldest first: [{t,o,h,l,c,v,qv}], t = open time in ms."""
    if interval not in INTERVAL_SECONDS:
        raise CoreError("interval must be one of %s" % ", ".join(INTERVAL_SECONDS))
    sym = norm_symbol(symbol)
    off = ("klines", sym, interval)
    if exchange == "binance":
        path = "/api/v3/klines" if market == "spot" else "/fapi/v1/klines"
        cap = 1000 if market == "spot" else 1500
        params = {"symbol": sym, "interval": interval, "limit": min(int(limit), cap)}
        if end_ms:
            params["endTime"] = int(end_ms)
        doc = api(exchange, market, path, params, off)
    elif market == "spot":
        if interval not in MEXC_SPOT_INTERVAL:
            raise CoreError("MEXC spot has no %s candles." % interval)
        params = {"symbol": sym, "interval": MEXC_SPOT_INTERVAL[interval], "limit": min(int(limit), 1000)}
        if end_ms:
            params["endTime"] = int(end_ms)
        doc = api(exchange, market, "/api/v3/klines", params, off)
    else:
        if interval not in MEXC_FUT_INTERVAL:
            raise CoreError("MEXC futures has no %s candles." % interval)
        end_s = int((end_ms or ms_of(utc_now())) / 1000)
        start_s = end_s - INTERVAL_SECONDS[interval] * min(int(limit), 2000)
        doc = api(exchange, market, "/api/v1/contract/kline/" + mexc_fut_symbol(sym),
                  {"interval": MEXC_FUT_INTERVAL[interval], "start": start_s, "end": end_s}, off)
    bars = parse_klines(exchange, market, doc, interval)
    if not bars:
        raise CoreError("No candles for %s on %s %s. Is the symbol listed there?" % (sym, exchange, market))
    return bars[-int(limit):]


def closed_bars(bars, interval, now=None):
    """Drop the bar that is still forming."""
    now_ms = ms_of(now or utc_now())
    step = INTERVAL_SECONDS[interval] * 1000
    return [b for b in bars if b["t"] + step <= now_ms]


def parse_tickers(exchange, market, doc):
    out = []
    if exchange == "mexc" and market == "futures":
        rows = doc.get("data", []) if isinstance(doc, dict) else doc
        if isinstance(rows, dict):
            rows = [rows]
        for r in rows or []:
            sym = norm_symbol(r.get("symbol", ""))
            last = float(r.get("lastPrice") or 0)
            rate = r.get("riseFallRate")
            chg = float(rate) * 100.0 if rate is not None else None
            out.append({"symbol": sym, "last": last, "change_pct": chg,
                        "quote_volume": float(r.get("amount24") or 0),
                        "high": float(r.get("high24Price") or 0), "low": float(r.get("lower24Price") or 0),
                        "funding_rate": float(r["fundingRate"]) if r.get("fundingRate") is not None else None,
                        "open_interest": float(r["holdVol"]) if r.get("holdVol") is not None else None})
    else:
        rows = doc if isinstance(doc, list) else [doc]
        for r in rows:
            last = float(r.get("lastPrice") or 0)
            opn = float(r.get("openPrice") or 0)
            chg = pct(last, opn) if opn else (float(r["priceChangePercent"]) if r.get("priceChangePercent") else None)
            out.append({"symbol": norm_symbol(r.get("symbol", "")), "last": last, "change_pct": chg,
                        "quote_volume": float(r.get("quoteVolume") or 0),
                        "high": float(r.get("highPrice") or 0), "low": float(r.get("lowPrice") or 0)})
    return [t for t in out if t["last"] > 0]


def tickers(exchange, market):
    """24h stats for every pair: [{symbol,last,change_pct,quote_volume,high,low}]"""
    if exchange == "binance":
        path = "/api/v3/ticker/24hr" if market == "spot" else "/fapi/v1/ticker/24hr"
        doc = api(exchange, market, path, None, ("tickers", "all", ""))
    elif market == "spot":
        doc = api(exchange, market, "/api/v3/ticker/24hr", None, ("tickers", "all", ""))
    else:
        doc = api(exchange, market, "/api/v1/contract/ticker", None, ("tickers", "all", ""))
    return parse_tickers(exchange, market, doc)


def ticker(exchange, market, symbol):
    sym = norm_symbol(symbol)
    if exchange == "binance":
        path = "/api/v3/ticker/24hr" if market == "spot" else "/fapi/v1/ticker/24hr"
        doc = api(exchange, market, path, {"symbol": sym}, ("ticker", sym, ""))
    elif market == "spot":
        doc = api(exchange, market, "/api/v3/ticker/24hr", {"symbol": sym}, ("ticker", sym, ""))
    else:
        doc = api(exchange, market, "/api/v1/contract/ticker", {"symbol": mexc_fut_symbol(sym)}, ("ticker", sym, ""))
    rows = parse_tickers(exchange, market, doc)
    rows = [r for r in rows if r["symbol"] == sym] or rows
    if not rows:
        raise CoreError("No price for %s on %s %s." % (sym, exchange, market))
    return rows[0]


def last_price(exchange, market, symbol):
    return ticker(exchange, market, symbol)["last"]


def universe(exchange, market, top=60, min_volume=5_000_000):
    """Most traded USDT pairs, by 24h quote volume."""
    rows = [t for t in tickers(exchange, market) if tradable(t["symbol"]) and t["quote_volume"] >= min_volume]
    rows.sort(key=lambda t: -t["quote_volume"])
    return rows[:top]


def _filter(filters, kind):
    for f in filters or []:
        if f.get("filterType") == kind:
            return f
    return {}


def symbol_rules(exchange, market, symbol):
    """Tick size, lot step, minimums. Falls back to safe guesses when offline data lacks them."""
    sym = norm_symbol(symbol)
    off = ("rules", sym, "")
    rules = {"symbol": sym, "tick": None, "step": None, "min_qty": 0.0, "min_notional": 5.0,
             "contract_size": 1.0, "max_leverage": None, "source": "exchange"}
    try:
        if exchange == "binance":
            path = "/api/v3/exchangeInfo" if market == "spot" else "/fapi/v1/exchangeInfo"
            params = {"symbol": sym} if market == "spot" else None
            doc = api(exchange, market, path, params, off)
            info = next((s for s in doc.get("symbols", []) if s.get("symbol") == sym), None)
            if not info:
                raise CoreError("%s is not listed on Binance %s." % (sym, market))
            f = info.get("filters", [])
            rules["tick"] = float(_filter(f, "PRICE_FILTER").get("tickSize") or 0) or None
            lot = _filter(f, "LOT_SIZE")
            rules["step"] = float(lot.get("stepSize") or 0) or None
            rules["min_qty"] = float(lot.get("minQty") or 0)
            mn = _filter(f, "NOTIONAL") or _filter(f, "MIN_NOTIONAL")
            rules["min_notional"] = float(mn.get("minNotional") or mn.get("notional") or 5.0)
        elif market == "spot":
            doc = api(exchange, market, "/api/v3/exchangeInfo", {"symbol": sym}, off)
            info = next((s for s in doc.get("symbols", []) if s.get("symbol") == sym), None)
            if not info:
                raise CoreError("%s is not listed on MEXC spot." % sym)
            f = info.get("filters", [])
            tick = _filter(f, "PRICE_FILTER").get("tickSize")
            rules["tick"] = float(tick) if tick else 10 ** -int(info.get("quotePrecision", 8))
            step = _filter(f, "LOT_SIZE").get("stepSize") or info.get("baseSizePrecision")
            rules["step"] = float(step) if step and float(step) > 0 else 10 ** -int(info.get("baseAssetPrecision", 6))
            rules["min_notional"] = float(info.get("quoteAmountPrecision") or 1.0)
        else:
            doc = api(exchange, market, "/api/v1/contract/detail", {"symbol": mexc_fut_symbol(sym)}, off)
            d = doc.get("data", doc)
            if isinstance(d, list):
                d = next((x for x in d if norm_symbol(x.get("symbol", "")) == sym), None) or {}
            cs = float(d.get("contractSize") or 1)
            rules["contract_size"] = cs
            rules["tick"] = float(d.get("priceUnit") or 0) or None
            rules["step"] = cs * float(d.get("volUnit") or 1)          # in coins
            rules["min_qty"] = cs * float(d.get("minVol") or 1)
            rules["min_notional"] = 0.0
            rules["max_leverage"] = d.get("maxLeverage")
    except CoreError as e:
        if "not listed" in str(e):
            raise
        rules["source"] = "guess (%s)" % e
    return rules


def guess_tick(price):
    p = abs(float(price))
    for lim, t in ((1000, 0.1), (100, 0.01), (10, 0.001), (1, 0.0001), (0.1, 0.00001), (0.01, 0.000001)):
        if p >= lim:
            return t
    return 0.00000001


def round_price(price, rules=None, mode="nearest"):
    tick = (rules or {}).get("tick") or guess_tick(price)
    return round(round_step(price, tick, mode), max(decimals_of(tick), 0))


# ----------------------------------------------------------------- futures extras

def funding(exchange, symbol):
    """Current funding rate (fraction per period), next funding time, mark/index price."""
    sym = norm_symbol(symbol)
    if exchange == "binance":
        d = api("binance", "futures", "/fapi/v1/premiumIndex", {"symbol": sym}, ("premium", sym, ""))
        return {"symbol": sym, "rate": float(d.get("lastFundingRate") or 0),
                "next_ms": int(d.get("nextFundingTime") or 0),
                "mark": float(d.get("markPrice") or 0), "index": float(d.get("indexPrice") or 0),
                "interval_hours": 8}
    d = api("mexc", "futures", "/api/v1/contract/funding_rate/" + mexc_fut_symbol(sym), None, ("funding", sym, ""))
    d = d.get("data", d)
    return {"symbol": sym, "rate": float(d.get("fundingRate") or 0),
            "next_ms": int(d.get("nextSettleTime") or 0), "mark": None, "index": None,
            "interval_hours": int(d.get("collectCycle") or 8)}


def funding_history(exchange, symbol, limit=21):
    sym = norm_symbol(symbol)
    if exchange == "binance":
        rows = api("binance", "futures", "/fapi/v1/fundingRate", {"symbol": sym, "limit": limit},
                   ("fundinghist", sym, ""))
        return [{"t": int(r["fundingTime"]), "rate": float(r["fundingRate"])} for r in rows]
    d = api("mexc", "futures", "/api/v1/contract/funding_rate/history",
            {"symbol": mexc_fut_symbol(sym), "page_num": 1, "page_size": limit}, ("fundinghist", sym, ""))
    d = d.get("data", d)
    rows = d.get("resultList", d) if isinstance(d, dict) else d
    out = [{"t": int(r.get("settleTime") or 0), "rate": float(r.get("fundingRate") or 0)} for r in rows or []]
    return sorted(out, key=lambda r: r["t"])


def open_interest_hist(symbol, period="1h", limit=25):
    """Binance only: open interest in USDT over time."""
    sym = norm_symbol(symbol)
    rows = api("binance", "futures", "/futures/data/openInterestHist",
               {"symbol": sym, "period": period, "limit": limit}, ("oihist", sym, period))
    return [{"t": int(r["timestamp"]), "oi": float(r.get("sumOpenInterestValue") or 0)} for r in rows]


def long_short_ratio(symbol, period="1h", limit=25):
    """Binance only: accounts long vs short."""
    sym = norm_symbol(symbol)
    rows = api("binance", "futures", "/futures/data/globalLongShortAccountRatio",
               {"symbol": sym, "period": period, "limit": limit}, ("lsratio", sym, period))
    return [{"t": int(r["timestamp"]), "ratio": float(r["longShortRatio"]),
             "long": float(r["longAccount"]), "short": float(r["shortAccount"])} for r in rows]


def liquidation_price(entry, leverage, side, mmr_pct=0.5):
    """Isolated-margin estimate. Real liquidation can come sooner (fees, tiers)."""
    lev = float(leverage)
    if lev <= 1:
        return None if side == "long" else entry * 2
    m = mmr_pct / 100.0
    if side == "long":
        return entry * (1 - 1 / lev + m)
    return entry * (1 + 1 / lev - m)


# ----------------------------------------------------------------- indicators

def ema(values, n):
    out, k, e = [], 2.0 / (n + 1), None
    for v in values:
        e = v if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def sma(values, n):
    return sum(values[-n:]) / float(min(n, len(values))) if values else None


def rsi_series(closes, n=14):
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    ag, al = gains / n, losses / n
    out[n] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def atr(bars, n=14):
    if len(bars) < 2:
        return None
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["h"], bars[i]["l"], bars[i - 1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    a = sum(trs[:n]) / float(min(n, len(trs)))
    for tr in trs[n:]:
        a = (a * (n - 1) + tr) / n
    return a


def day_open_ms(t_ms):
    """Start (00:00 UTC) of the day holding t_ms: crypto's daily candle opens here."""
    return int(t_ms) - int(t_ms) % 86400000


# ----------------------------------------------------------------- notify

def notify(cfg, title, message):
    """Console bell always; phone push via ntfy.sh only if the user set ntfy_topic."""
    sys.stdout.write("\a")
    topic = (cfg or {}).get("ntfy_topic")
    if not topic or _OFFLINE:
        return False
    try:
        req = urllib.request.Request("https://ntfy.sh/" + urllib.parse.quote(topic),
                                     data=message.encode("utf-8"),
                                     headers={"Title": title.encode("ascii", "replace").decode(), "User-Agent": UA})
        urllib.request.urlopen(req, timeout=10).read()
        return True
    except Exception:
        return False


def fingerprint(order):
    keys = ("exchange", "market", "symbol", "side", "type", "qty", "price", "stop_loss", "take_profit", "leverage")
    return "|".join(str(order.get(k)) for k in keys)


def run(main_fn, argv=None):
    """Turn CoreError into a clean message and exit code 2."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # Windows consoles choke on some characters
        except Exception:
            pass
    try:
        return main_fn(argv)
    except CoreError as e:
        sys.stderr.write("Error: %s\n" % e)
        return 2
    except KeyboardInterrupt:
        sys.stderr.write("\nStopped.\n")
        return 130
