#!/usr/bin/env python3
"""crypto-coininfo: what you are actually buying. Size, supply, dilution, liquidity.

  python coininfo.py SOL                 one coin
  python coininfo.py compare SOL AVAX SUI

Reads CoinGecko's free public API (no key). For each coin:
  market cap and rank, fully diluted value (FDV), 24h volume
  circulating vs total / max supply  -> how many coins are still to come
  FDV / market cap                   -> dilution risk from future unlocks
  volume / market cap                -> how liquid it is
  distance from the all-time high, 7d / 30d change
Then flags in plain words: heavy dilution, thin liquidity, tiny cap, new coin.
Writes trader/coininfo.json. If CoinGecko picks the wrong coin, set
"coin_ids": {"SYMBOL": "coingecko-id"} in trader/config.json.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cryptocore as cc  # noqa: E402

BASE = "https://api.coingecko.com/api/v3"
IDS = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "BNB": "binancecoin", "XRP": "ripple",
       "DOGE": "dogecoin", "ADA": "cardano", "AVAX": "avalanche-2", "LINK": "chainlink", "DOT": "polkadot",
       "TRX": "tron", "TON": "the-open-network", "LTC": "litecoin", "SUI": "sui", "APT": "aptos",
       "ARB": "arbitrum", "OP": "optimism", "NEAR": "near", "PEPE": "pepe", "SHIB": "shiba-inu",
       "WIF": "dogwifcoin", "INJ": "injective-protocol", "UNI": "uniswap", "AAVE": "aave",
       "HYPE": "hyperliquid", "TIA": "celestia", "SEI": "sei-network", "FIL": "filecoin", "ATOM": "cosmos",
       "ETC": "ethereum-classic", "BCH": "bitcoin-cash", "XLM": "stellar", "HBAR": "hedera-hashgraph",
       "ENA": "ethena", "ONDO": "ondo-finance", "RENDER": "render-token", "FET": "fetch-ai", "TAO": "bittensor",
       "BONK": "bonk", "JUP": "jupiter-exchange-solana", "WLD": "worldcoin-wld", "TRUMP": "official-trump"}


def gecko(path, params=None, offline_name=None):
    if cc._OFFLINE:
        return cc._read_offline(offline_name)
    return cc.http_json(BASE + path, params)


def coin_id(sym, cfg):
    s = cc.base_of(sym)
    custom = (cfg.get("coin_ids") or {}).get(s)
    if custom:
        return custom
    if s in IDS:
        return IDS[s]
    d = gecko("/search", {"query": s}, "coingecko-search-%s.json" % s)
    coins = [c for c in d.get("coins", []) if str(c.get("symbol", "")).upper() == s]
    if not coins:
        raise cc.CoreError("CoinGecko does not know %s. Set coin_ids in trader/config.json." % s)
    coins.sort(key=lambda c: c.get("market_cap_rank") or 10 ** 9)
    return coins[0]["id"]


def analyse(doc):
    m = doc.get("market_data") or {}
    usd = lambda k: (m.get(k) or {}).get("usd") if isinstance(m.get(k), dict) else m.get(k)  # noqa: E731
    mc, fdv, vol = usd("market_cap"), usd("fully_diluted_valuation"), usd("total_volume")
    circ, total, mx = m.get("circulating_supply"), m.get("total_supply"), m.get("max_supply")
    r = {"id": doc.get("id"), "name": doc.get("name"), "symbol": str(doc.get("symbol", "")).upper(),
         "rank": doc.get("market_cap_rank") or m.get("market_cap_rank"), "price": usd("current_price"),
         "market_cap": mc, "fdv": fdv, "volume_24h": vol, "circulating": circ, "total_supply": total, "max_supply": mx,
         "ath": usd("ath"), "ath_change_pct": usd("ath_change_percentage"),
         "change_7d_pct": m.get("price_change_percentage_7d"), "change_30d_pct": m.get("price_change_percentage_30d"),
         "categories": [c for c in (doc.get("categories") or []) if c][:5], "genesis_date": doc.get("genesis_date")}
    cap = mx or total
    r["circulating_pct"] = round(circ / cap * 100, 1) if circ and cap else None
    r["fdv_to_mcap"] = round(fdv / mc, 2) if fdv and mc else None
    r["volume_to_mcap_pct"] = round(vol / mc * 100, 2) if vol and mc else None
    flags = []
    if r["fdv_to_mcap"] and r["fdv_to_mcap"] >= 3:
        flags.append("HEAVY DILUTION: FDV is %.1fx the market cap; lots of coins still to unlock" % r["fdv_to_mcap"])
    elif r["fdv_to_mcap"] and r["fdv_to_mcap"] >= 1.5:
        flags.append("some dilution ahead (FDV %.1fx market cap)" % r["fdv_to_mcap"])
    if r["circulating_pct"] is not None and r["circulating_pct"] < 40:
        flags.append("only %.0f%% of the supply is circulating" % r["circulating_pct"])
    if r["volume_to_mcap_pct"] is not None:
        if r["volume_to_mcap_pct"] < 2:
            flags.append("thin trading (%.1f%% of the cap per day): slippage and wicks" % r["volume_to_mcap_pct"])
        elif r["volume_to_mcap_pct"] > 50:
            flags.append("volume is %.0f%% of the cap: very speculative, hot money" % r["volume_to_mcap_pct"])
    if mc and mc < 100_000_000:
        flags.append("small cap (under $100M): moves fast both ways, easier to manipulate")
    if r["rank"] and r["rank"] <= 20:
        flags.append("top-20 coin: deepest liquidity")
    if r["ath_change_pct"] is not None and r["ath_change_pct"] < -80:
        flags.append("%.0f%% below its all-time high" % abs(r["ath_change_pct"]))
    r["flags"] = flags
    return r


def big(x):
    if x is None:
        return "-"
    for d, s in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= d:
            return "%.2f%s" % (x / d, s)
    return "%.0f" % x


def describe(r):
    L = ["%s (%s)  rank #%s  price %s" % (r["name"], r["symbol"], r["rank"] or "?", cc.fmt_price(r["price"])),
         "  market cap $%s | FDV $%s | 24h volume $%s" % (big(r["market_cap"]), big(r["fdv"]), big(r["volume_24h"])),
         "  supply: %s circulating of %s total / %s max (%s%% out)" % (big(r["circulating"]), big(r["total_supply"]),
                                                                    big(r["max_supply"]) if r["max_supply"] else "no",
                                                                    r["circulating_pct"] if r["circulating_pct"] is not None else "?")]
    if r["ath"]:
        L.append("  all-time high %s (%+.0f%% from it)" % (cc.fmt_price(r["ath"]), r["ath_change_pct"] or 0))
    ch = []
    if r["change_7d_pct"] is not None:
        ch.append("7d %+.1f%%" % r["change_7d_pct"])
    if r["change_30d_pct"] is not None:
        ch.append("30d %+.1f%%" % r["change_30d_pct"])
    if ch:
        L.append("  " + " | ".join(ch))
    if r["categories"]:
        L.append("  categories: " + ", ".join(r["categories"]))
    for f in r["flags"]:
        L.append("  -> " + f)
    return "\n".join(L)


def fetch(sym, cfg):
    cid = coin_id(sym, cfg)
    doc = gecko("/coins/" + cid, {"localization": "false", "tickers": "false", "market_data": "true",
                                  "community_data": "false", "developer_data": "false", "sparkline": "false"},
                "coingecko-coin-%s.json" % cid)
    return analyse(doc)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", default=cc.CONFIG_PATH)
    p.add_argument("--offline")
    compare = argv[:1] == ["compare"]
    p.add_argument("coins", nargs="+")
    a = p.parse_args(argv[1:] if compare else argv)
    if a.offline:
        cc.set_offline(a.offline)
    cfg = cc.load_config(a.config)
    rows = []
    for c in a.coins:
        try:
            rows.append(fetch(c, cfg))
        except cc.CoreError as e:
            print("%s: %s" % (c, e))
    if not rows:
        return 2
    cc.write_json("trader/coininfo.json", {"created": cc.iso(), "coins": rows})
    if compare and len(rows) > 1:
        print("%-8s %6s %10s %10s %8s %8s %8s %8s" % ("COIN", "RANK", "MCAP", "FDV", "FDV/MC", "OUT%", "VOL/MC", "7D"))
        for r in rows:
            print("%-8s %6s %10s %10s %8s %8s %7s%% %+7.1f%%" % (r["symbol"], r["rank"] or "-", big(r["market_cap"]),
                  big(r["fdv"]), r["fdv_to_mcap"] or "-", r["circulating_pct"] or "-", r["volume_to_mcap_pct"] or "-",
                  r["change_7d_pct"] or 0))
        print()
    for r in rows:
        print(describe(r) + "\n")
    print("Facts about the coin, not a price call.")
    return 0


if __name__ == "__main__":
    sys.exit(cc.run(main))
