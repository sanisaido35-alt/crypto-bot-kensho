"""清算の記録だけを、過去にさかのぼって集める（読むだけ）。

ブロックを1つずつ読む ocflow と違い、eth_getLogs で清算の印だけを範囲で取るので、何日分でも安く読める。
ねらい: 清算が多い日（荒れた日）はいつか、その日に誰が取っているか。

  python -m engine.ocliq --chain linea --days 14
  python -m engine.ocliq --summary            # 集めた分を日ごと・実行者ごとに数える

出力: results/ocliq/<chain>.jsonl（1行1件: b, h, addr, kind）と <chain>.json（範囲と時刻）
"""
import argparse
import collections
import glob
import json
import os
import time

from . import chain as ch

TOPICS = {
    "0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286": "aave",
    "0x298637f684da70674f26509b10f07ec2fbc77a335ab1e7d6215a4b2484d8bb52": "compv2",
    "0xa4946ede45d0c6f06a0f5ce92c9ad3b4751452d2fe0e25010783bcab57a67e41": "morpho",
}
OUT = os.path.join("results", "ocliq")
# 2026-12-12（タスク16、相談/024）: E014 で使わなかった仕組みの印。--set new で、この印だけを results/ocliq_new/ に集める。
# 印は公開のソースの宣言から作った。30日で全チェーン0件のものは「印が違う可能性」として扱う
from .keccak import topic as _t
NEW = {
    _t("Liquidate(address,address,address,uint256,uint256)"): "euler",
    _t("Liquidate(address,address,uint256,uint256)"): "silo1",
    _t("LiquidationCall(address,address,address,uint256,uint256,bool)"): "silo2",
    _t("LogLiquidate(address,uint256,uint256,address)"): "fluid",
    _t("AbsorbDebt(address,address,uint256,uint256)"): "comet_absorb",
    _t("BuyCollateral(address,address,uint256,uint256)"): "comet_buy",
}


def collect(chain: str, days: float, step: int):
    os.makedirs(OUT, exist_ok=True)
    head = ch.block_number(chain)
    t_head = ch.block_time(chain, head)
    # ブロックの間隔は思い込まず、1万ブロック前の時刻から測る
    back = min(10000, head - 1)
    sec = max((t_head - ch.block_time(chain, head - back)) / back, 0.01)
    start = max(1, head - int(days * 86400 / sec))
    t_start = ch.block_time(chain, start)
    print(f"[{chain}] {sec:.2f}秒/ブロック, {start}〜{head}（{(t_head - t_start) / 86400:.1f}日）", flush=True)
    logs, step = ch.get_logs(chain, list(TOPICS), start, head, step)
    with open(os.path.join(OUT, chain + ".jsonl"), "w", encoding="utf-8") as f:
        for lg in logs:
            f.write(json.dumps({"b": int(lg["blockNumber"], 16), "h": lg["transactionHash"],
                                "addr": lg["address"].lower(), "kind": TOPICS.get(lg["topics"][0], "?")}) + "\n")
    json.dump({"start": start, "end": head, "t_start": t_start, "t_end": t_head, "n": len(logs), "step": step},
              open(os.path.join(OUT, chain + ".json"), "w"))
    print(f"[{chain}] 清算 {len(logs)}件, done", flush=True)


def summary():
    for p in sorted(glob.glob(os.path.join(OUT, "*.json"))):
        m = json.load(open(p))
        rows = [json.loads(l) for l in open(p[:-5] + ".jsonl", encoding="utf-8")]
        span = max(m["end"] - m["start"], 1)
        day = collections.Counter()
        for r in rows:
            t = m["t_start"] + (r["b"] - m["start"]) / span * (m["t_end"] - m["t_start"])
            day[time.strftime("%m-%d", time.gmtime(t))] += 1
        kinds = collections.Counter(r["kind"] for r in rows)
        txs = len({r["h"] for r in rows})
        print(f"== {os.path.basename(p)[:-5]}: {len(rows)}件（取引 {txs}）, {(m['t_end'] - m['t_start']) / 86400:.1f}日, {dict(kinds)}")
        print("   " + " ".join(f"{d}:{n}" for d, n in sorted(day.items())))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--chain")
    ap.add_argument("--days", type=float, default=14)
    ap.add_argument("--step", type=int, default=10000)
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--set", default="old")
    a = ap.parse_args()
    if a.set == "new":
        TOPICS, OUT = NEW, os.path.join("results", "ocliq_new")
    if a.summary:
        summary()
    else:
        collect(a.chain, a.days, a.step)
