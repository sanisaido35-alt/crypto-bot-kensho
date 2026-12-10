"""今の集計（送信者＋呼び先、行き先の住所）が落としている裁定の取り分の上限を出す（相談/006 問3）。

使い方: python -m engine.ocmissed --chain gnosis_official --run results/ocflow/gnosis_official_run5 --blocks 200

やり方: 交換の印が2つ以上ある取引で、全住所の差し引きを出す。
- ログを出していない住所（プールでもトークンでもない）が、どのトークンも1つも減らしていない取引だけを残す（誰も払っていない＝プールが払った）。
  値段で足し引きすると、ふつうの交換が値段のずれで増えて見えるので、トークン単位で見る
- そこで増えた額（今の値段）と、包みを戻して ETH で受け取った額（WETH Withdrawal）を足す
- 同じ取引が cands.jsonl か dests.jsonl に入っていれば「拾えていた」、なければ「落ちていた」
ガス代は引かない（上限を出すため）。
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter, defaultdict

from engine import chain as ch
from engine import ocwho
from engine.ocflow import SWAPS, ZERO

WITHDRAW = "0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65"
WNATIVE = {"gnosis_official": "0xe91d153e0b41518a2ce8dd3d7944fa863463a97d", "mantle": "0x78c1b0c915c4faa5fffa6cabf0219da63d7f4cb8",
           "sonic": "0x039e2fb66102314ce7b64ce5ce3e5183bc94ad38"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chain", default="gnosis_official")
    ap.add_argument("--run", required=True)
    ap.add_argument("--blocks", type=int, default=200)
    a = ap.parse_args()
    prog = json.load(open(os.path.join(a.run, "progress.json")))
    start = prog["end"] - a.blocks
    seen = {json.loads(x)["h"] for f in ("cands.jsonl", "dests.jsonl")
            for x in open(os.path.join(a.run, f), encoding="utf-8") if json.loads(x)["b"] >= start}
    recs, skipped = [], []
    for n in range(start, prog["end"]):
        try:
            rcs = ch.call(a.chain, "eth_getBlockReceipts", [hex(n)]) or []
        except ch.RpcError as e:
            print(f"block {n}: {e} → 飛ばす", flush=True)
            skipped.append(n)
            continue
        for rc in rcs:
            if rc.get("status") != "0x1":
                continue
            tp = [lg["topics"][0][:10] for lg in rc["logs"] if lg["topics"]]
            if sum(1 for t in tp if t in SWAPS) < 2:
                continue
            emit = {lg["address"].lower() for lg in rc["logs"]}
            net = defaultdict(Counter)
            for lg in rc["logs"]:
                t = lg["topics"]
                if t and t[0].startswith("0xddf252ad") and len(t) == 3 and len(lg["data"]) >= 66:
                    s, d, v, k = "0x" + t[1][-40:], "0x" + t[2][-40:], int(lg["data"][:66], 16), lg["address"].lower()
                    net[s][k] -= v
                    net[d][k] += v
                elif t and t[0] == WITHDRAW and len(t) == 2:
                    net["0x" + t[1][-40:]]["native"] += int(lg["data"][:66], 16)
            gas = int(rc["gasUsed"], 16) * int(rc.get("effectiveGasPrice", "0x0"), 16)
            recs.append({"b": n, "h": rc["transactionHash"], "to": (rc.get("to") or "").lower(), "gas": gas,
                         "net": {ad: {k: v for k, v in c.items() if v} for ad, c in net.items() if ad not in emit and ad != ZERO}})
    toks = Counter(k for r in recs for c in r["net"].values() for k in c if k != "native")
    llama, cg = ocwho.CH[a.chain]
    px = ocwho.prices(llama, [t for t, _ in toks.most_common(300)])
    wn = WNATIVE.get(a.chain)
    if wn and wn in px:
        px["native"] = px[wn]
    tot = {"拾えていた": 0.0, "落ちていた": 0.0}
    cnt = Counter()
    gas_missed = 0.0
    nat = ocwho.native_price(cg)
    top = []
    for r in recs:
        # 誰か（プール以外）が1つでもトークンを減らしていれば、払った人がいる（ふつうの交換）。トークン単位で見る
        if any(v < 0 for c in r["net"].values() for v in c.values()):
            continue
        usd = {ad: sum(v / 10 ** px[k][1] * px[k][0] for k, v in c.items() if k in px) for ad, c in r["net"].items()}
        if not usd or min(usd.values()) < -0.01 or max(usd.values()) <= 0.01:
            continue
        g = sum(v for v in usd.values() if v > 0)
        key = "拾えていた" if r["h"] in seen else "落ちていた"
        tot[key] += g
        cnt[key] += 1
        if key == "落ちていた":
            gas_missed += r["gas"] / 1e18 * nat
            top.append((g, r["h"], r["to"]))
    t0, t1 = ch.block_time(a.chain, start), ch.block_time(a.chain, prog["end"] - 1)
    hours = (t1 - t0) / 3600
    print(f"飛ばしたブロック {len(skipped)}")
    print(f"{a.chain} {a.blocks}ブロック = {hours:.2f}時間, 交換2つ以上の取引 {len(recs)}")
    for k in tot:
        print(f"  {k}: {cnt[k]}件 ${tot[k]:.2f}（1日に直すと ${tot[k] / hours * 24:.2f}）")
    print(f"  落ちていた取引のガス代 ${gas_missed:.2f}")
    for g, h, to in sorted(top, reverse=True)[:8]:
        print(f"   ${g:.2f} {to} {h}")


if __name__ == "__main__":
    main()
