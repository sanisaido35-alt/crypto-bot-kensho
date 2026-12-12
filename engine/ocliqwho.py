"""ocliq で拾った清算の取引を読み、誰が実行して、同じ取引の中でいくら増えたかを数える（読むだけ）。

  python -m engine.ocliqwho --chain mantle --n 200     # 新しい順に n 件の取引
出力: results/ocliq/<chain>_who.jsonl（h, b, from, to, gas, net, n_liq, sigs）
"""
import argparse, json, os
from . import chain as ch
from .ocflow import scan_tx

ap = argparse.ArgumentParser()
ap.add_argument("--chain"); ap.add_argument("--n", type=int, default=200); ap.add_argument("--dir", default="ocliq")  # 印違いは --dir ocliq_new
a = ap.parse_args()
p = os.path.join("results", a.dir, a.chain)
rows = [json.loads(l) for l in open(p + ".jsonl", encoding="utf-8")]
cnt = {}
for r in rows:
    cnt[r["h"]] = cnt.get(r["h"], 0) + 1
hs = list(dict.fromkeys(r["h"] for r in sorted(rows, key=lambda r: -r["b"])))[: a.n]
with open(p + "_who.jsonl", "w", encoding="utf-8") as f:
    for i, h in enumerate(hs):
        try:
            rc = ch.call(a.chain, "eth_getTransactionReceipt", [h])
            cand, net, n_tr, emit, tp0 = scan_tx(rc)
            gas = int(rc["gasUsed"], 16) * int(rc.get("effectiveGasPrice", "0x0"), 16)
            f.write(json.dumps({"h": h, "b": int(rc["blockNumber"], 16), "from": rc["from"].lower(), "to": (rc["to"] or "").lower(),
                                "gas": gas, "cand": cand, "net": {k: str(v) for k, v in net.items() if v}, "n_liq": cnt[h]}) + "\n")
        except Exception as ex:
            print("skip", h[:12], str(ex)[:80], flush=True)
        if i % 50 == 0:
            f.flush(); print(f"[{a.chain}] {i}/{len(hs)}", flush=True)
print("done", flush=True)
