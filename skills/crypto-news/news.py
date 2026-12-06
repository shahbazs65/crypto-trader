#!/usr/bin/env python3
"""crypto-news: breaking crypto news for the coins you watch, plus who is moving.

  python news.py                      (watchlist from trader/watchlist.json or config)
  python news.py --coins BTC,ETH,SOL  [--hours 24] [--all] [--move-pct 5]

Reads public RSS feeds (CoinDesk, Cointelegraph, Decrypt, The Block; edit the
list with "news_feeds" in trader/config.json), keeps headlines that name your
coins, and flags the ones with market-moving words (hack, exploit, delisting,
listing, ETF, SEC, lawsuit, unlock, liquidation, outage...). Also lists your
coins that moved more than --move-pct in 24h on your exchange.
Shows only headlines you have not seen before unless --all.
Writes trader/news.json.
"""
import argparse
import email.utils
import hashlib
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "The Block": "https://www.theblock.co/rss.xml",
}
NAMES = {
    "BTC": ["bitcoin"], "ETH": ["ethereum", "ether"], "SOL": ["solana"], "BNB": ["bnb", "binance coin"],
    "XRP": ["xrp", "ripple"], "DOGE": ["dogecoin"], "ADA": ["cardano"], "AVAX": ["avalanche"],
    "LINK": ["chainlink"], "DOT": ["polkadot"], "TRX": ["tron"], "TON": ["toncoin", "ton network"],
    "LTC": ["litecoin"], "SUI": ["sui"], "APT": ["aptos"], "ARB": ["arbitrum"], "OP": ["optimism"],
    "NEAR": ["near protocol"], "PEPE": ["pepe"], "SHIB": ["shiba inu"], "WIF": ["dogwifhat"],
    "INJ": ["injective"], "UNI": ["uniswap"], "AAVE": ["aave"], "HYPE": ["hyperliquid"], "TIA": ["celestia"],
    "SEI": ["sei network"], "FIL": ["filecoin"], "ATOM": ["cosmos"], "ETC": ["ethereum classic"],
    "BCH": ["bitcoin cash"], "XLM": ["stellar"], "HBAR": ["hedera"], "ENA": ["ethena"], "ONDO": ["ondo"],
    "RNDR": ["render"], "FET": ["fetch.ai", "artificial superintelligence alliance"], "TAO": ["bittensor"],
}
HOT = ["hack", "hacked", "exploit", "drained", "stolen", "delist", "delisting", "listing", "lists", "etf",
       "sec ", "lawsuit", "sued", "charged", "ban", "unlock", "airdrop", "liquidation", "liquidated",
       "outage", "halt", "halted", "paused", "bankrupt", "insolven", "upgrade", "hard fork", "mainnet",
       "partnership", "acquire", "approval", "approved", "rejected", "fed ", "rate cut", "tariff", "whale"]
MARKET_WORDS = ["crypto market", "crypto prices", "bitcoin", "fed ", "rate", "etf"]
KEEP_DAYS = 14


def parse_time(s):
    """ISO-8601 (Atom feeds) -> naive UTC."""
    if not s:
        return None
    s = s.strip().replace("+00:00", "Z")
    if len(s) > 19 and s[19] == ".":
        s = s[:19] + s[s.find("Z"):] if "Z" in s else s[:19]
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            t = cc.datetime.datetime.strptime(s.strip(), fmt)
            if t.tzinfo:
                t = (t - t.utcoffset()).replace(tzinfo=None)
            return t
        except ValueError:
            pass
    return None


def utc_of_rfc822(s):
    try:
        t = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError):
        return parse_time(s)
    if t.tzinfo is None:
        return t
    return (t - t.utcoffset()).replace(tzinfo=None)


def parse_feed(data, source):
    items = []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return items
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = {}
        for ch in el:
            t = ch.tag.split("}")[-1]
            if t == "link" and ch.get("href"):
                get["link"] = ch.get("href")
            elif ch.text:
                get.setdefault(t, ch.text.strip())
        title = re.sub(r"\s+", " ", get.get("title", "")).strip()
        if not title:
            continue
        summ = re.sub(r"<[^>]+>", " ", get.get("description") or get.get("summary") or "")
        summ = re.sub(r"\s+", " ", summ).strip()[:300]
        when = utc_of_rfc822(get.get("pubDate") or get.get("published") or get.get("updated") or "")
        items.append({"source": source, "title": title, "link": get.get("link", ""), "summary": summ,
                      "time": cc.iso(when) if when else None})
    return items


def patterns(coins, extra_names=None):
    pats = {}
    for c in coins:
        words = [c.lower()] + NAMES.get(c, []) + (extra_names or {}).get(c, [])
        alts = [re.escape(w) for w in words if w]
        pats[c] = re.compile(r"(?<![a-z0-9])(" + "|".join(alts) + r")(?![a-z0-9])", re.I)
    return pats


def tag(items, coins, extra_names=None):
    pats = patterns(coins, extra_names)
    out = []
    for it in items:
        text = " " + it["title"] + " " + it["summary"] + " "
        hits = [c for c, p in pats.items() if p.search(text)]
        low = text.lower()
        hot = sorted({w.strip() for w in HOT if w in low})
        market = any(w in low for w in MARKET_WORDS)
        if hits or (market and hot):
            it = dict(it, coins=hits, hot=hot, id=hashlib.sha1((it["link"] or it["title"]).encode()).hexdigest()[:16])
            out.append(it)
    return out


def dedupe(items):
    seen, out = set(), []
    for it in items:
        key = re.sub(r"[^a-z0-9]", "", it["title"].lower())[:60]
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def watch_coins(a, cfg):
    if a.coins:
        return [cc.base_of(c) for c in a.coins.split(",") if c.strip()]
    wl = cc.read_json("trader/watchlist.json", default={})
    syms = wl.get("symbols") or cfg.get("watchlist") or ["BTCUSDT", "ETHUSDT"]
    pos = cc.read_json("trader/state/broker.json", default={}).get("positions", [])
    syms = list(dict.fromkeys(list(syms) + [p["symbol"] for p in pos]))
    return [cc.base_of(s) for s in syms]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cc.add_market_args(p)
    p.add_argument("--coins", help="comma list, e.g. BTC,ETH,SOL")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--all", action="store_true", help="show already-seen headlines too")
    p.add_argument("--move-pct", type=float, default=5.0)
    p.add_argument("--json", action="store_true")
    p.add_argument("--now")
    a = p.parse_args(argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    ex, mk = cc.pick_market(a, cfg)
    now = cc.parse_now(a.now) if a.now else cc.utc_now()
    coins = watch_coins(a, cfg)
    feeds = cfg.get("news_feeds") or FEEDS
    items, errors = [], []
    for name, url in feeds.items():
        try:
            data = cc.get_text(url, offline_file="feed-%s.xml" % re.sub(r"[^a-z0-9]", "", name.lower()))
            items += parse_feed(data, name)
        except cc.CoreError as e:
            errors.append("%s: %s" % (name, e))
    items = dedupe(tag(items, coins, cfg.get("coin_names")))
    cutoff = now - cc.datetime.timedelta(hours=a.hours)
    items = [it for it in items if not it["time"] or cc.parse_now(it["time"][:16].replace("T", " ")) >= cutoff]
    items.sort(key=lambda it: it["time"] or "", reverse=True)
    state = cc.read_json("trader/state/news.json", default={"seen": {}})
    fresh = [it for it in items if a.all or it["id"] not in state["seen"]]
    for it in items:
        state["seen"].setdefault(it["id"], cc.iso(now))
    keep = cc.iso(now - cc.datetime.timedelta(days=KEEP_DAYS))
    state["seen"] = {k: v for k, v in state["seen"].items() if v >= keep}
    cc.write_json("trader/state/news.json", state)

    movers = []
    try:
        tk = {t["symbol"]: t for t in cc.tickers(ex, mk)}
        for c in coins:
            t = tk.get(c + "USDT")
            if t and t["change_pct"] is not None and abs(t["change_pct"]) >= a.move_pct:
                movers.append({"symbol": t["symbol"], "change_pct": round(t["change_pct"], 2), "last": t["last"]})
    except cc.CoreError as e:
        errors.append("prices: %s" % e)

    cc.write_json("trader/news.json", {"created": cc.iso(now), "coins": coins, "items": items, "movers": movers,
                                       "errors": errors})
    tz = cfg["tz_offset_hours"]
    print("NEWS for %s (last %g h, %s)" % (", ".join(coins), a.hours, "all" if a.all else "new only"))
    if movers:
        print("\nMoving now (24h on %s %s):" % (ex, mk))
        for m in movers:
            print("  %-12s %+6.2f%%  %s" % (m["symbol"], m["change_pct"], cc.fmt_price(m["last"])))
    if not fresh:
        print("\nNo new headlines about your coins.")
    for it in fresh[:a.all and 40 or 25]:
        when = cc.fmt_time(cc.parse_now(it["time"][:16].replace("T", " ")), tz, False) if it["time"] else "?"
        flag = " [!] " + ", ".join(it["hot"]) if it["hot"] else ""
        print("\n- %s | %s | %s%s" % (when, it["source"], "/".join(it["coins"]) or "market", flag))
        print("  " + it["title"])
        if it["link"]:
            print("  " + it["link"])
    if errors:
        print("\n(%s)" % "; ".join(errors))
    print("\nA headline is not a trade. Big news means big wicks: widen stops or stay out.")
    return 0


if __name__ == "__main__":
    sys.exit(cc.run(main))
