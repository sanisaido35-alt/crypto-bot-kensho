"""新しい V4 プールの「生まれたときの値段」と「後で落ち着いた値段」を比べる（タスク15の3歩目。読むだけ）。

使い方: python -m engine.ocnewgap --chain unichain
入力: results/ocnew/<chain>.jsonl, <chain>_act.json
対象: 流動性が入ったプール（段は問わない。--tier A で A段だけ）
比べる相手: そのプールで最初に売買が起きた後の値段、と24時間以内の最後の売買の値段（売買のたびに外の値段へ寄せられる前提）
"""
import argparse, json, os
from engine import chain as ch

INIT = "0xdd466e674ea557f56295e2d0218a125ea4b4f0f6f3307b95f85e6110838d6438"
SWAP = "0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f"


def dec(chain, a, cache={}):
    if a == "0x" + "0" * 40:
        return 18
    if a not in cache:
        try:
            cache[a] = int(ch.call(chain, "eth_call", [{"to": a, "data": "0x313ce567"}, "latest"], log=lambda *x: None), 16)
        except Exception:
            cache[a] = None
    return cache[a]


def price(sqrt_hex, d0, d1):
    s = int(sqrt_hex, 16) / 2 ** 96
    return s * s * 10 ** (d0 - d1)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chain", required=True); ap.add_argument("--tier", default=None); ap.add_argument("--step", type=int, default=10000); a = ap.parse_args()
    d = os.path.join("results", "ocnew")
    meta = {json.loads(l)["pool"]: json.loads(l) for l in open(os.path.join(d, a.chain + ".jsonl"))}
    act = [o for o in json.load(open(os.path.join(d, a.chain + "_act.json"))) if o["n_liq"] and (a.tier is None or o["tier"] == a.tier)]
    head = ch.block_number(a.chain)
    out = []
    for o in act:
        m = meta[o["pool"]]; pm = m["factory"]; b = m["b"]
        d0, d1 = dec(a.chain, m["t0"]), dec(a.chain, m["t1"])
        if d0 is None or d1 is None:
            continue
        il, _ = ch.get_logs(a.chain, INIT, b, b, 1, address=pm, topic1=o["pool"], log=lambda *x: None)
        if not il:
            continue
        p0 = price("0x" + il[0]["data"][2 + 64 * 3: 2 + 64 * 4], d0, d1)
        sw, _ = ch.get_logs(a.chain, SWAP, b, min(head, b + 86400), a.step, address=pm, topic1=o["pool"], log=lambda *x: None)
        r = {"pair": o["pair"], "tier": o["tier"], "p_init": p0, "n_swap24h": len(sw)}
        if sw:
            w = lambda lg: "0x" + lg["data"][2 + 64 * 2: 2 + 64 * 3]
            p1, pl = price(w(sw[0]), d0, d1), price(w(sw[-1]), d0, d1)
            r.update(first_swap_after_s=int(sw[0]["blockNumber"], 16) - b, p_after_first=p1, p_last24h=pl,
                     gap_pct=round((pl / p0 - 1) * 100, 3) if p0 else None)
        out.append(r)
        print(json.dumps(r, ensure_ascii=False), flush=True)
    json.dump(out, open(os.path.join(d, a.chain + "_gap.json"), "w"), ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main()
