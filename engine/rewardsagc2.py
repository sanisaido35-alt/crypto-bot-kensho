"""E018 追試2: agLP を作った・戻した実際の取引で、入れた物・出た物・ガス代を見る（読むだけ）"""
from engine import chain as ch
from engine.hlbridge import TR
H = """0x197a446f7a64d10945d9733cc57244daef47cb5e98c965b0da115e01f00bc7da 0xd0350d10331c82e9e459a14148aa6a1fe3496544ed337c05b92f6aef22fdaa2a 0x831bb44dacdf10cfe3614a4949e57d1c5b81baa527864404f78b30b1b1307493 0xf45ed22072949ef7f8e2dfb6ee915592c8927aed6d2a19c9744cee5444e89754 0xec25857f3d31670c909dfaded11facb67317ed69e2610d47ed7501c523ec1d0c 0x941e984d086a68e0066b6394bc0436b9d782801ad84dee17f8218c1eb63dee69 0xc3952f92ed8d5e2a27925175c28c28a75a178744bb89d6ac8c70d34b7651a231""".split()
S = {}
def sym(a):
    if a not in S:
        try:
            r = bytes.fromhex(ch.call("ethereum", "eth_call", [{"to": a, "data": "0x95d89b41"}, "latest"])[2:]); d = int(ch.call("ethereum", "eth_call", [{"to": a, "data": "0x313ce567"}, "latest"]), 16)
            S[a] = (r[64:].rstrip(b"\0").decode("utf8", "replace").strip(" \0\r\n\x04\x05"), d)
        except Exception: S[a] = (a, 0)
    return S[a]
for h in H:
    q = ch.call("ethereum", "eth_getTransactionReceipt", [h]); t = ch.call("ethereum", "eth_getTransactionByHash", [h])
    g, p = int(q["gasUsed"], 16), int(q["effectiveGasPrice"], 16)
    print("\n##", h[:10], "block", int(q["blockNumber"], 16), "from", q["from"], "to", q["to"], "sel", t["input"][:10], "len", len(t["input"]) // 2, "gas", g, "gwei", p / 1e9, "ETH", g * p / 1e18, "value", int(t["value"], 16) / 1e18)
    for l in q["logs"]:
        if l["topics"][0] == TR and len(l["topics"]) == 3:
            s, d = sym(l["address"]); print("  ", s, l["address"], "0x" + l["topics"][1][-40:][:8], "→", l["topics"][2][-40:][:8], int(l["data"], 16) / 10 ** d)
print("ガス価格", int(ch.call("ethereum", "eth_gasPrice", []), 16) / 1e9)
