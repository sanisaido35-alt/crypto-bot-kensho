"""オンチェーンで「1回の取引の中で増えて終わった」取引を拾う（読むだけ・鍵なし）。

使い方: python -m engine.ocflow --chain base_official --blocks 5400 [--start N] [--tag T]

やること
- eth_getBlockReceipts で1ブロックずつ読む（1ブロック1回、0.5回/秒以下）
- 取引ごとに ERC-20 の Transfer を足し引きし、「送信者＋呼び先」の組の差し引きを出す
- 候補 = 出も入りもあって、どのトークンも減っておらず、1つ以上増えている取引
- 呼び先ごとに、回数・失敗の数・ガス代も数える（当たった取引だけ見ないため）

限界
- ETH そのものの受け渡し（内部送金、tx.value）は見えない。WETH の Transfer だけ見ている
- フラッシュを使わない清算（返済と担保が別トークンで終わる）は候補に入らない
"""
from __future__ import annotations

import argparse
import json
import os
import time
from collections import Counter

from engine import chain as ch

# 清算の印（Aave 系 LiquidationCall、Compound v2 系 LiquidateBorrow、Morpho Blue Liquidate〔未確認の値〕）
LIQ = {"0xe413a321", "0x298637f6", "0xa4946ede"}
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


def scan_tx(rc: dict):
    frm = (rc.get("from") or "").lower()
    to = (rc.get("to") or "").lower()
    actor = {frm, to} - {""}
    net: Counter = Counter()
    has_in = has_out = False
    n_tr = 0
    emit: Counter = Counter()
    topics0: Counter = Counter()
    for lg in rc["logs"]:
        tp = lg["topics"]
        if not tp:
            continue
        emit[lg["address"].lower()] += 1
        topics0[tp[0][:10]] += 1
        if tp[0] != TRANSFER or len(tp) != 3 or len(lg["data"]) < 66:
            continue
        n_tr += 1
        src = "0x" + tp[1][-40:]
        dst = "0x" + tp[2][-40:]
        amt = int(lg["data"][:66], 16)
        tok = lg["address"].lower()
        s_in, d_in = src in actor, dst in actor
        if s_in and not d_in:
            net[tok] -= amt
            has_out = True
        elif d_in and not s_in:
            net[tok] += amt
            has_in = True
    cand = has_in and has_out and all(v >= 0 for v in net.values()) and any(v > 0 for v in net.values())
    if LIQ & set(topics0):
        cand = cand or "liq"  # 清算は、減ったトークンがあっても記録する
    return cand, net, n_tr, emit, topics0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chain", default="base_official")
    ap.add_argument("--blocks", type=int, default=5400)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--tag", default=time.strftime("%Y%m%dT%H%M", time.gmtime()))
    a = ap.parse_args()
    out = os.path.join("results", "ocflow", f"{a.chain}_{a.tag}")
    os.makedirs(out, exist_ok=True)
    prog_p = os.path.join(out, "progress.json")
    tos_p = os.path.join(out, "tos.json")
    if os.path.exists(prog_p):
        prog = json.load(open(prog_p))
        tos = json.load(open(tos_p)) if os.path.exists(tos_p) else {}
    else:
        head = ch.block_number(a.chain)
        start = a.start or head - a.blocks
        prog = {"start": start, "end": start + a.blocks, "next": start, "txs": 0, "cands": 0, "skipped": [],
                "t_start": ch.block_time(a.chain, start)}
        tos = {}
    f = open(os.path.join(out, "cands.jsonl"), "a", encoding="utf-8")
    t0 = time.time()
    n = prog["next"]
    while n < prog["end"]:
        try:
            rcs = ch.call(a.chain, "eth_getBlockReceipts", [hex(n)])
        except ch.RpcError as e:
            print(f"block {n}: {e} → 飛ばす", flush=True)
            prog["skipped"].append(n)
            rcs = None
        if rcs is None and n not in prog["skipped"]:
            time.sleep(4)  # まだ出来ていないブロック
            continue
        for rc in rcs or []:
            to = (rc.get("to") or "").lower()
            gas = int(rc["gasUsed"], 16) * int(rc.get("effectiveGasPrice", "0x0"), 16) + int(rc.get("l1Fee") or "0x0", 16)
            ok = rc.get("status") == "0x1"
            t = tos.setdefault(to, [0, 0, 0, 0])  # 回数, 失敗, ガス(wei), 候補
            t[0] += 1
            t[1] += 0 if ok else 1
            t[2] += gas
            prog["txs"] += 1
            if not ok or len(rc["logs"]) < 3:
                continue
            cand, net, n_tr, emit, tp0 = scan_tx(rc)
            if not cand:
                continue
            t[3] += 1
            prog["cands"] += 1
            f.write(json.dumps({
                "b": n, "liq": cand == "liq", "h": rc["transactionHash"], "from": rc["from"].lower(), "to": to, "gas": gas,
                "net": {k: str(v) for k, v in net.items() if v}, "ntr": n_tr, "nlog": len(rc["logs"]),
                "emit": emit.most_common(12), "tp0": tp0.most_common(12),
            }) + "\n")
        n += 1
        prog["next"] = n
        if (n - prog["start"]) % 50 == 0:
            f.flush()
            json.dump(prog, open(prog_p, "w"))
            json.dump(tos, open(tos_p, "w"))
            done = n - prog["start"]
            print(f"{done}/{prog['end'] - prog['start']} blocks, txs {prog['txs']}, cands {prog['cands']}, {time.time() - t0:.0f}s", flush=True)
    f.close()
    try:
        prog["hours"] = (ch.block_time(a.chain, prog["end"] - 1) - prog["t_start"]) / 3600
    except Exception:
        pass
    json.dump(prog, open(prog_p, "w"))
    json.dump(tos, open(tos_p, "w"))
    print("done", flush=True)


if __name__ == "__main__":
    main()
