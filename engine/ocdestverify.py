"""行き先の住所が本当に増えたかを、取引の前後の残高で確かめる（読むだけ）。

使い方: python -m engine.ocdestverify results/ocflow/gnosis_official_run4 0xADDR [--n 12]

- 同じブロックに複数あるときは1回だけ数える
- 取引の中で、行き先へ送った住所（出どころ）と、送信者が払った ETH（tx.value）も出す
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter

from engine import chain as ch
from engine import ocwho
from engine.ocverify import bal

TRANSFER = "0xddf252ad"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("addr")
    ap.add_argument("--n", type=int, default=12)
    a = ap.parse_args()
    chain = ocwho.chain_of(a.dir)
    llama, _ = ocwho.CH[chain]
    addr = a.addr.lower()
    rows = [json.loads(x) for x in open(os.path.join(a.dir, "dests.jsonl"), encoding="utf-8")]
    rows = [r for r in rows if addr in r["dests"]]
    px = ocwho.prices(llama, sorted({t for r in rows for t in r["dests"][addr]}))
    rows.sort(key=lambda r: -sum(int(v) / 10 ** px[t][1] * px[t][0] for t, v in r["dests"][addr].items() if t in px))
    seen, claim, real, srcs = set(), 0.0, 0.0, Counter()
    for r in rows[:a.n]:
        if r["b"] in seen:
            continue
        seen.add(r["b"])
        c = d = 0.0
        for t, v in r["dests"][addr].items():
            if t not in px:
                continue
            p, dec, sym = px[t]
            c += int(v) / 10 ** dec * p
            b0, b1 = bal(chain, addr, t, r["b"] - 1), bal(chain, addr, t, r["b"])
            if b0 is None or b1 is None:
                d = float("nan")
                break
            d += (b1 - b0) / 10 ** dec * p
        rc = ch.call(chain, "eth_getTransactionReceipt", [r["h"]])
        tx = ch.call(chain, "eth_getTransactionByHash", [r["h"]])
        src = Counter()
        for lg in rc["logs"]:
            tp = lg["topics"]
            if tp and tp[0].startswith(TRANSFER) and len(tp) == 3 and "0x" + tp[2][-40:] == addr:
                s = "0x" + tp[1][-40:]
                src["bot" if s == r["to"] else "sender" if s == r["from"] else s[:10]] += 1
        srcs.update(src)
        claim += c
        real += d
        print(f"b{r['b']} 記録${c:.2f} 残高の増え${d:.2f} 出どころ{dict(src)} value={int(tx['value'], 16) / 1e18:.5f} ログ{len(rc['logs'])} {r['h']}", flush=True)
    print(f"計: {len(seen)}件 記録${claim:.2f} 残高${real:.2f} 出どころ{dict(srcs)} （全{len(rows)}件のうち上位）")


if __name__ == "__main__":
    main()
