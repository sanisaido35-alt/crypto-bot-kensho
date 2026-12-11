"""rETH を1つのプールで買い、別のプールで売る往復と、償還用ETHの履歴（試し計算だけ）。使い方: python -m engine.rethloop"""
from engine import chain as ch
R, W = "0xae78736cd615f374d3085123a210448e74fc6393", "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
Q = "0x61ffe014ba17989e743c5f6cb21bf9697530b21e"
h = ch.block_number("ethereum"); b = hex(h)
w = lambda x: (hex(x)[2:] if isinstance(x, int) else x[2:].lower()).zfill(64)
def q(a, o, x, fee):
    return int(ch.call("ethereum", "eth_call", [{"to": Q, "data": "0xc6a5026a" + w(a) + w(o) + w(x) + w(fee) + w(0)}, b])[2:66], 16)
for amt in (0.05, 0.2, 1):
    x = int(amt * 1e18)
    r = {}
    for f in (500, 3000):
        r[f] = q(W, R, x, f)
    for f in r:
        for g in (100, 500, 3000):
            if g == f: continue
            try: print(amt, "ETH 買", f, "売", g, "戻り%", round((q(R, W, r[f], g) / x - 1) * 100, 3))
            except Exception as e: print(amt, f, g, "ERR", str(e)[:50])
for d in (1, 2, 3, 5, 7, 10, 14, 21, 30):
    try: print(d, "日前 rETH契約のETH", int(ch.call("ethereum", "eth_getBalance", [R, hex(h - 7200 * d)]), 16) / 1e18)
    except Exception as e: print(d, "ERR", str(e)[:60])
