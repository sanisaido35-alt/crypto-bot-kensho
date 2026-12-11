"""預かり証の割引（市場の値段 対 償還レート）と、XLayer の Morpho 市場の担保額。読むだけ。使い方: python -m engine.lstgap"""
import json, urllib.request
from engine import chain as ch
from engine.rewards import get
E = {"wstETH": ("0x7f39c581f595b53c5cb19bd0b3f8da6c935e2ca0", "0x035faf82", "WETH"), "rETH": ("0xae78736cd615f374d3085123a210448e74fc6393", "0xe6aa216c", "WETH"),
     "cbETH": ("0xbe9895146f7af43049ca1c1ae358b0541ea49704", "0x3ba0b9a9", "WETH"), "weETH": ("0xcd5fe23c85820f7b72d0926fc9b05b43e359b7ee", "0x679aefce", "WETH"),
     "pufETH": ("0xd9a442856c234a39a81a089c06451ebaa4306a72", "0x07a2d13a" + hex(10**18)[2:].zfill(64), "WETH"),
     "osETH": ("0xf1c9acdc66974dfb6decb12aa385b9cd01190e38", None, "WETH"),
     "sUSDe": ("0x9d39a5de30e57443bff2a8307a4256c8797a3497", "0x07a2d13a" + hex(10**18)[2:].zfill(64), "USDe"),
     "sUSDS": ("0xa3931d71877c0e7a3148cb7eb4463524fec27fbd", "0x07a2d13a" + hex(10**18)[2:].zfill(64), "USDS")}
B = {"WETH": "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2", "USDe": "0x4c9edd5852cd905f086c759e8383e09bff1e68b3", "USDS": "0xdc035d45d973e3ec169d2276ddab16f1e407384f"}
p = get("https://coins.llama.fi/prices/current/" + ",".join("ethereum:" + a for a in [v[0] for v in E.values()] + list(B.values())))["coins"]
P = {k.split(":")[1].lower(): v for k, v in p.items()}
for n, (a, s, b) in E.items():
    if not s or a not in P or B[b] not in P: print(n, "読めず"); continue
    try:
        r = int(ch.call("ethereum", "eth_call", [{"to": a, "data": s}, "latest"]), 16) / 1e18
        print(n, "償還", round(r, 5), "市場", round(P[a]["price"] / P[B[b]]["price"], 5), "割引%", round((1 - P[a]["price"] / P[B[b]]["price"] / r) * 100, 3), "時刻差秒", P[a]["timestamp"] - P[B[b]]["timestamp"])
    except Exception as e: print(n, "ERR", e)
q = {"query": '{marketByUniqueKey(uniqueKey:"0x098d6d36afa41af228719f57ae4a0c91b29ba24f188c5bf072fb6c074d580a5b",chainId:196){state{collateralAssets collateralAssetsUsd borrowAssetsUsd supplyAssetsUsd}}}'}
try:
    r = urllib.request.Request("https://api.morpho.org/graphql", json.dumps(q).encode(), {"Content-Type": "application/json", "User-Agent": "mmbot-research/0.1"})
    print("Morpho", urllib.request.urlopen(r, timeout=40).read()[:400])
except Exception as e: print("Morpho ERR", e, getattr(e, "read", lambda: b"")()[:200])
