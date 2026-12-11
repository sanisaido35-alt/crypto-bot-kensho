"""E018 追試: AlphaGrowth の持ち分（agLP）の本当の対象額・保有者・作り方を見る（読むだけ）。使い方: python -m engine.rewardsagc"""
from engine import chain as ch
from engine.hlbridge import TR
LP = {"USDrf-USDC": "0x78D792eA0c1e125839ce12163c4D1FDf0158fAc8", "sUSDrf-USDrf": "0xFd1A7b704f5283Cc187Cd408fb57Da630B3a3AC8"}
BL = "0x6A7D612835DdbcaBe16680b84E6B2eCBBb1C9239"
H = ["0xAF09b751806Be118D385Cad6047bEDe20f45fa60", "0x6533B5FcB6C16E0753BFD50A0114DF72499944a4", "0x54F4f0c648857F2b25e737630CA6075A69D3729C", "0xc5999b11cd40f4112D8F3Df6Ef438506E68108Bc", "0x0e240044843F309c82076D682ce46CDF4351D727", "0xcCA0A99B94529493DdFfE7c61A3AE454828CD3BB"]
def C(a, d):
    try: return ch.call("ethereum", "eth_call", [{"to": a, "data": d}, "latest"])
    except Exception as e: return "ERR " + str(e)[:80]
for n, a in LP.items():
    ts = int(C(a, "0x18160ddd"), 16)
    print("\n##", n, "発行", ts / 1e6)
    for h in [BL] + H:
        print("  ", h, "持ち", int(C(a, "0x70a08231" + h[2:].lower().zfill(64)), 16) / 1e6, "(対象外)" if h == BL else "", "code", len(ch.call("ethereum", "eth_getCode", [h, "latest"])) // 2)
    code = ch.call("ethereum", "eth_getCode", [a, "latest"]); print("code", len(code) // 2, code[:200] if len(code) < 400 else "")
    sels = {code[i + 2:i + 10] for i in range(0, len(code) - 10, 2) if code[i:i + 2] == "63"}
    print("関数の印", sorted(sels))
    for nm, s in (("owner", "8da5cb5b"), ("asset", "38d52e0f"), ("minter", "07546172"), ("pool", "16f0115b"), ("poolManager", "dc4c90d3"), ("token0", "0dfe1681"), ("vault", "fbfa77cf"), ("hook", "7f5a7c7b")):
        r = C(a, "0x" + s)
        if not r.startswith("ERR") and len(r) > 2: print(nm, r[:200])
b = ch.block_number("ethereum")
import collections
for n, a in LP.items():
    txs = collections.OrderedDict()
    for s in range(b - 7200, b + 1, 100):
        try:
            for l in ch.call("ethereum", "eth_getLogs", [{"address": a, "topics": [TR], "fromBlock": hex(s), "toBlock": hex(min(b, s + 99))}]):
                txs.setdefault(l["transactionHash"], []).append((int(l["blockNumber"], 16), "0x" + l["topics"][1][-40:], "0x" + l["topics"][2][-40:], int(l["data"], 16) / 1e6))
        except Exception as e: print("ERR", s, str(e)[:80])
    print("\n##", n, "24時間の動き", len(txs))
    for h, v in txs.items(): print(h, v)
