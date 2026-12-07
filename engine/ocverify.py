"""候補の「増え分」を、実際の残高の変化で確かめる（ETH そのものの支払いが Transfer に出ないため）。

使い方: python -m engine.ocverify results/ocflow/base_official_run1 --chain base_official --top 120 --sample 40

- 送信者と呼び先について、ブロックの前後で ETH・WETH・候補のトークンの残高を読む
- 本当の増え分 = 残高の変化の合計（送信者はガス代を足し戻す）。同じブロックに同じ人の別の取引があると混ざる
"""
from __future__ import annotations

import argparse
import json
import os
import random

from engine import chain as ch
from engine.ocwho import prices, CH, chain_of, native_price

LP = {"0x0c396cd9", "0x70935338", "0x40d0efd1", "0x26f6a048", "0xdccd412f", "0xf8e1a15a", "0x0961e699"}
_cache: dict = {}


def bal(chain, who, tok, n):
    k = (who, tok, n)
    if k not in _cache:
        if tok == "eth":
            _cache[k] = int(ch.call(chain, "eth_getBalance", [who, hex(n)]), 16)
        else:
            r = ch.call(chain, "eth_call", [{"to": tok, "data": "0x70a08231" + who[2:].rjust(64, "0")}, hex(n)])
            _cache[k] = int(r, 16) if r and r != "0x" else 0
    return _cache[k]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--top", type=int, default=120)
    ap.add_argument("--sample", type=int, default=40)
    ap.add_argument("--skip-to", default="")
    a = ap.parse_args()
    a.chain = chain_of(a.dir)
    a.llama, cg = CH[a.chain]
    skip = set(a.skip_to.split(",")) - {""}
    cands = [json.loads(x) for x in open(os.path.join(a.dir, "cands.jsonl"), encoding="utf-8")]
    cands = [c for c in cands if not (LP & {s for s, _ in c["tp0"]}) and c["to"] not in skip and not c.get("liq")]
    toks = sorted({t for c in cands for t in c["net"]})
    px = prices(a.llama, toks[:400])
    eth_px = native_price(cg)
    for c in cands:
        c["claim"] = sum(int(v) / 10 ** px[t][1] * px[t][0] for t, v in c["net"].items() if t in px)
    cands.sort(key=lambda c: -c["claim"])
    random.seed(1)
    pick = cands[:a.top] + random.sample(cands[a.top:], min(a.sample, max(0, len(cands) - a.top)))
    out_p = os.path.join(a.dir, "verified.jsonl")
    done = {json.loads(x)["h"] for x in open(out_p, encoding="utf-8")} if os.path.exists(out_p) else set()
    f = open(out_p, "a", encoding="utf-8")
    seen = set()  # 残高の変化はブロック単位なので、同じ呼び先・同じブロックは1回だけ数える
    for i, c in enumerate(pick):
        if c["h"] in done or (c["to"], c["b"]) in seen:
            continue
        seen.add((c["to"], c["b"]))
        n = c["b"]
        tl = sorted(c["net"])
        true_usd, parts = 0.0, {}
        try:
            for who in (c["to"], c["from"]):
                d = bal(a.chain, who, "eth", n) - bal(a.chain, who, "eth", n - 1)
                if who == c["from"]:
                    d += c["gas"]
                parts[who[:8] + ":eth"] = d
                true_usd += d / 1e18 * eth_px
                for t in tl:
                    d = bal(a.chain, who, t, n) - bal(a.chain, who, t, n - 1)
                    if d:
                        parts[who[:8] + ":" + (px[t][2] if t in px else t[:8])] = d
                    if t in px:
                        true_usd += d / 10 ** px[t][1] * px[t][0]
        except ch.RpcError as e:
            print("skip", c["h"][:12], e, flush=True)
            continue
        gas_usd = c["gas"] / 1e18 * eth_px
        f.write(json.dumps({"h": c["h"], "b": n, "to": c["to"], "from": c["from"], "claim": round(c["claim"], 4),
                            "true": round(true_usd, 4), "gas": round(gas_usd, 4), "parts": {k: str(v) for k, v in parts.items()},
                            "tp0": [s for s, _ in c["tp0"]]}) + "\n")
        f.flush()
        _cache.clear()
        if i % 10 == 0:
            print(f"{i}/{len(pick)} claim {c['claim']:.2f} true {true_usd:.4f}", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
