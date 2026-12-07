"""3取引所の板を1回ずつ取ってきて、スプレッドを表示する（公開API・口座不要）。

  python fetch_books.py
"""
from __future__ import annotations

import json
import urllib.request

UA = {"User-Agent": "mmbot-research/0.1"}


def get(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=10) as r:
        return json.load(r)


def bitbank(pair: str):
    d = get(f"https://public.bitbank.cc/{pair}/depth")["data"]
    bids = [(float(p), float(q)) for p, q in d["bids"]]
    asks = [(float(p), float(q)) for p, q in d["asks"]]
    return bids, asks


def gmo(symbol: str):
    d = get(f"https://api.coin.z.com/public/v1/orderbooks?symbol={symbol}")["data"]
    bids = [(float(x["price"]), float(x["size"])) for x in d["bids"]]
    asks = [(float(x["price"]), float(x["size"])) for x in d["asks"]]
    return bids, asks


def bitflyer(code: str):
    d = get(f"https://api.bitflyer.com/v1/getboard?product_code={code}")
    bids = [(x["price"], x["size"]) for x in d["bids"]]
    asks = [(x["price"], x["size"]) for x in d["asks"]]
    return bids, asks


TARGETS = [
    ("bitbank XRP/JPY", lambda: bitbank("xrp_jpy")),
    ("bitbank ETH/JPY", lambda: bitbank("eth_jpy")),
    ("bitbank BTC/JPY", lambda: bitbank("btc_jpy")),
    ("GMO BTC 現物", lambda: gmo("BTC")),
    ("GMO XRP 現物", lambda: gmo("XRP")),
    ("bitFlyer CFD BTC", lambda: bitflyer("FX_BTC_JPY")),
]


def main() -> None:
    print(f"{'銘柄':<18} {'買い最良':>14} {'売り最良':>14} {'スプレッドbps':>12} {'板の段数(買/売)':>14}")
    for name, fn in TARGETS:
        try:
            bids, asks = fn()
            bids.sort(key=lambda x: -x[0]); asks.sort(key=lambda x: x[0])
            bb, ba = bids[0][0], asks[0][0]
            mid = (bb + ba) / 2
            print(f"{name:<18} {bb:>14,.3f} {ba:>14,.3f} {(ba - bb) / mid * 1e4:>12.2f} {len(bids):>7}/{len(asks)}")
        except Exception as e:  # 1つ失敗しても他は続ける
            print(f"{name:<18} 取得失敗: {e}")


if __name__ == "__main__":
    main()
