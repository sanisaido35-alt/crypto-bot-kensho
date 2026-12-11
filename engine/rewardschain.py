"""USDC 報酬の候補3つで、実際に置かれている額と保有者を見る（読むだけ）。使い方: python -m engine.rewardschain"""
import collections, json
from engine import chain as ch
from engine.hlbridge import TR
ch.RPC["xlayer"] = "https://rpc.xlayer.tech"
C = lambda c, a, d, b="latest": ch.call(c, "eth_call", [{"to": a, "data": d}, b])
sym = lambda c, a: bytes.fromhex(C(c, a, "0x95d89b41")[2:])[64:].rstrip(b"\0").decode("utf8", "replace")
num = lambda c, a, s: int(C(c, a, s), 16)
for a in ("0x78D792eA0c1e125839ce12163c4D1FDf0158fAc8", "0xFd1A7b704f5283Cc187Cd408fb57Da630B3a3AC8"):
    print("\n##", a)
    try:
        d = num("ethereum", a, "0x313ce567"); ts = num("ethereum", a, "0x18160ddd")
        print(sym("ethereum", a), "dec", d, "supply", ts / 10 ** d, "code", len(ch.call("ethereum", "eth_getCode", [a, "latest"])) // 2)
    except Exception as e:
        print("ERR", e)
    for n, s in (("asset", "0x38d52e0f"), ("totalAssets", "0x01e1d114"), ("token0", "0x0dfe1681"), ("token1", "0xd21220a7"), ("getTotalAmounts", "0xc4a7761e"), ("owner", "0x8da5cb5b"), ("paused", "0x5c975abb"), ("cap/maxSupply", "0xd5abeb01")):
        try: print(n, C("ethereum", a, s))
        except Exception as e: print(n, "なし", str(e)[:60])
try:
    print("\n## xlayer Morpho", sym("xlayer", "0xd060CC9834cF655cdE650dD0C78ac59D98F690a1"), num("xlayer", "0xd060CC9834cF655cdE650dD0C78ac59D98F690a1", "0x18160ddd"))
    ids = "0x098D6d36afa41AF228719f57ae4a0c91b29ba24F"
    print("Morpho code", len(ch.call("xlayer", "eth_getCode", [ids, "latest"])) // 2)
except Exception as e:
    print("xlayer ERR", e)
from engine.rewards import get
for i in ("14762905946026409631", "16764379571220005425", "2563995937719941994"):
    o = get("https://api.merkl.xyz/v4/opportunities/" + i + "/campaigns")
    print("\n", o["name"], "TVL", o.get("tvl"), "tvlRecord", json.dumps(o.get("tvlRecord"))[:500], "deposit", o.get("depositUrl"), json.dumps(o.get("howToSteps"))[:600])
    for c in o["campaigns"][:2]:
        p = c["params"]; print({k: v for k, v in p.items() if k not in ("blacklist",)} if len(str(p)) < 3000 else str(p)[:3000]); print("黒", p.get("blacklist"))
        try:
            r = get(f"https://api.merkl.xyz/v4/rewards/count?chainId={o['chainId']}&campaignId={c['campaignId']}"); print("受取人の数", r)
            r = get(f"https://api.merkl.xyz/v4/rewards/?chainId={o['chainId']}&campaignId={c['campaignId']}&items=10"); print("受取", [(x.get("recipient"), x.get("amount"), x.get("reason")) for x in r][:10])
        except Exception as e: print("rewards ERR", e)
