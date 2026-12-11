"""rETH の割引は実際に取れるか（eth_call の試し計算だけ。何も送らない）。使い方: python -m engine.rethcheck"""
from engine import chain as ch
R, W = "0xae78736cd615f374d3085123a210448e74fc6393", "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
b = hex(ch.block_number("ethereum"))
def C(to, d, frm=None, m="eth_call"):
    o = {"to": to, "data": d}
    if frm: o["from"] = frm
    return ch.call("ethereum", m, [o, b])
w = lambda x: (hex(x)[2:] if isinstance(x, int) else x[2:].lower()).zfill(64)
rate = int(C(R, "0xe6aa216c"), 16) / 1e18
print("block", int(b, 16), "償還レート", rate, "rETH契約のETH", int(ch.call("ethereum", "eth_getBalance", [R, b]), 16) / 1e18, "発行数", int(C(R, "0x18160ddd"), 16) / 1e18)
Q = "0x61ffe014ba17989e743c5f6cb21bf9697530b21e"
for amt in (0.2, 2, 20):
    for fee in (100, 500, 3000):
        try:
            x = int(amt * 1e18)
            out = int(C(Q, "0xc6a5026a" + w(W) + w(R) + w(x) + w(fee) + w(0))[2:66], 16) / 1e18
            print("買う", amt, "ETH 手数料", fee / 1e4, "% 1rETH=", round(amt / out, 5), "ETH 割引%", round((1 - amt / out / rate) * 100, 3))
        except Exception as e: print("買えず", amt, fee, str(e)[:60])
h = "0xcc9ee9483f662091a1de4795249e24ac0ac2630f"  # rETH を多く持つ住所（試し計算の差出人にするだけ）
try: print("その住所のrETH", int(C(R, "0x70a08231" + w(h)), 16) / 1e18)
except Exception as e: print(e)
for amt in (0.17, 1.7):
    for m in ("eth_call", "eth_estimateGas"):
        try: print("償還の試し", amt, m, C(R, "0x42966c68" + w(int(amt * 1e18)), h, m))
        except Exception as e: print("償還の試し", amt, m, "失敗", str(e)[:200])
print("ガス価格gwei", int(ch.call("ethereum", "eth_gasPrice", []), 16) / 1e9)
