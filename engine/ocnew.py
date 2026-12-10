"""新しくできたプールを数える（タスク15の1歩目。読むだけ）。

使い方: python -m engine.ocnew --chain unichain --days 7
出力: results/ocnew/<chain>.jsonl（1行1プール: b, pool, kind, t0, t1）

印: Uniswap V2 系 PairCreated、V3 系 PoolCreated、V4 Initialize（V4 はプールの住所がないので id を入れる）
"""
from __future__ import annotations

import argparse
import json
import os

from engine import chain as ch

KINDS = {
    "0x0d3648bd0f6ba80134a33ba9275ac585d9d315f0ad8355cddefde31afa28d0e9": "v2",
    "0x783cca1c0412dd0d695e784568c96da2e9c22ff989357a2e8b1d9b2b4e6b7118": "v3",
    "0xdd466e674ea557f56295e2d0218a125ea4b4f0f6f3307b95f85e6110838d6438": "v4",
}
OUT = os.path.join("results", "ocnew")


def start_block(chain: str, days: float):
    head = ch.block_number(chain)
    t_head = ch.block_time(chain, head)
    back = min(10000, head - 1)
    sec = max((t_head - ch.block_time(chain, head - back)) / back, 0.01)
    return max(1, head - int(days * 86400 / sec)), head, sec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chain", required=True)
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--step", type=int, default=10000)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    start, head, sec = start_block(a.chain, a.days)
    logs, _ = ch.get_logs(a.chain, list(KINDS), start, head, a.step)
    rows = []
    for lg in logs:
        k = KINDS[lg["topics"][0]]
        if k == "v2":
            pool = "0x" + lg["data"][26:66]
        elif k == "v3":
            pool = "0x" + lg["data"][-40:]
        else:
            pool = lg["topics"][1]
        rows.append({"b": int(lg["blockNumber"], 16), "pool": pool.lower(), "kind": k, "factory": lg["address"].lower(),
                     "t0": "0x" + lg["topics"][1][-40:] if k != "v4" else "0x" + lg["topics"][2][-40:],
                     "t1": "0x" + lg["topics"][2][-40:] if k != "v4" else "0x" + lg["topics"][3][-40:]})
    with open(os.path.join(OUT, a.chain + ".jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    from collections import Counter
    print(f"[{a.chain}] {sec:.2f}秒/ブロック, {a.days}日, 新しいプール {len(rows)} {dict(Counter(r['kind'] for r in rows))}", flush=True)


if __name__ == "__main__":
    main()
