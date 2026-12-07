"""ocflow の結果を、呼び先（bot のコントラクト）ごとにまとめる。

使い方: python -m engine.ocwho results/ocflow/base_official_run1 [--llama base]

- 値段は DefiLlama の現在値（1回の問い合わせ）。値段が付かないトークンの増え分は「不明」として別に数える
- ガス代は、その呼び先への全取引（失敗も、候補でないものも）を引く
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import urllib.request
from collections import Counter, defaultdict

WETH = {"base": "0x4200000000000000000000000000000000000006"}
# チェーン名 → (DefiLlama の名前, ガス代に使う通貨の coingecko の名前)
CH = {
    "base_official": ("base", "ethereum"), "scroll": ("scroll", "ethereum"), "sonic": ("sonic", "sonic-3"),
    "berachain": ("berachain", "berachain-bera"), "gnosis_official": ("xdai", "xdai"), "linea": ("linea", "ethereum"),
    "unichain": ("unichain", "ethereum"), "ink": ("ink", "ethereum"), "hyperevm": ("hyperliquid", "hyperliquid"),
    "celo": ("celo", "celo"), "katana": ("katana", "ethereum"), "plasma": ("plasma", "plasma"),
    "mantle": ("mantle", "mantle"), "soneium": ("soneium", "ethereum"),
}


def chain_of(d: str) -> str:
    return os.path.basename(os.path.normpath(d)).rsplit("_", 1)[0]


def native_price(cg: str) -> float:
    req = urllib.request.Request("https://coins.llama.fi/prices/current/coingecko:" + cg, headers={"User-Agent": "research/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["coins"]["coingecko:" + cg]["price"]

SIG = {
    "0xd78ad95f": "V2swap", "0xc42079f9": "V3swap", "0x19b47279": "PancakeV3swap", "0x40e9cecb": "V4swap",
    "0xe413a321": "AaveLiq", "0x298a1c6b": "MorphoLiq", "0xb3d084820": "Solidly", "0x0d3648bd": "BalFlash",
    "0x efefaba5".replace(" ", ""): "AaveFlash", "0x2170c741": "BalSwap", "0xb2e76ae9": "BalSwap2",
    "0x1c411e9a": "V2sync", "0xe1fffcc4": "WethDeposit", "0x7fcf532c": "WethWithdraw", "0x8c5be1e5": "Approval",
}


def prices(llama: str, toks: list[str]) -> dict:
    out = {}
    for i in range(0, len(toks), 80):
        q = ",".join(f"{llama}:{t}" for t in toks[i:i + 80])
        req = urllib.request.Request("https://coins.llama.fi/prices/current/" + q, headers={"User-Agent": "research/0.1"})
        with urllib.request.urlopen(req, timeout=60) as r:
            for k, v in json.load(r)["coins"].items():
                if v.get("confidence", 1) >= 0.9 and "decimals" in v:
                    out[k.split(":")[1].lower()] = (v["price"], v["decimals"], v.get("symbol", "?"))
        import time
        time.sleep(2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    a = ap.parse_args()
    a.llama, cg = CH[chain_of(a.dir)]
    cands = [json.loads(x) for x in open(os.path.join(a.dir, "cands.jsonl"), encoding="utf-8")]
    # 自分の流動性を引き出しただけの取引を外す（V3 の Burn / Collect / DecreaseLiquidity、V2 の Burn、報酬の受け取り）
    LP = {"0x0c396cd9", "0x70935338", "0x40d0efd1", "0x26f6a048", "0xdccd412f", "0xf8e1a15a", "0x0961e699"}
    n0 = len(cands)
    cands = [c for c in cands if not (LP & {s for s, _ in c["tp0"]}) and not c.get("liq")]
    print(f"流動性の引き出しとして外した: {n0 - len(cands)} / {n0}")
    tos = json.load(open(os.path.join(a.dir, "tos.json")))
    prog = json.load(open(os.path.join(a.dir, "progress.json")))
    tokc = Counter(t for c in cands for t in c["net"])
    px = prices(a.llama, [t for t, _ in tokc.most_common(400)])
    eth = native_price(cg)
    agg = defaultdict(lambda: {"n": 0, "usd": 0.0, "unk": 0, "max": 0.0, "from": Counter(), "emit": Counter(), "sig": Counter(), "tok": Counter(), "ex": ""})
    for c in cands:
        g = agg[c["to"]]
        usd, unk = 0.0, 0
        for t, v in c["net"].items():
            if t in px:
                usd += int(v) / 10 ** px[t][1] * px[t][0]
                g["tok"][px[t][2]] += 1
            else:
                unk += 1
        c["usd"] = usd
        g["n"] += 1
        g["usd"] += usd
        g["unk"] += unk
        if usd >= g["max"]:
            g["max"], g["ex"] = usd, c["h"]
        g["from"][c["from"]] += 1
        for e, k in c["emit"]:
            g["emit"][e] += 1
        for s, k in c["tp0"]:
            g["sig"][SIG.get(s, s)] += 1
    rows = []
    for to, g in agg.items():
        n_all, n_fail, gas_wei, _ = tos.get(to, [0, 0, 0, 0])
        gas_usd = gas_wei / 1e18 * eth
        rows.append({
            "to": to, "cands": g["n"], "all_tx": n_all, "fail": n_fail, "gross_usd": round(g["usd"], 2),
            "gas_usd": round(gas_usd, 2), "net_usd": round(g["usd"] - gas_usd, 2), "max_usd": round(g["max"], 2),
            "unknown_tok": g["unk"], "senders": len(g["from"]),
            "tokens": " ".join(f"{k}:{v}" for k, v in g["tok"].most_common(4)),
            "sigs": " ".join(f"{k}:{v}" for k, v in g["sig"].most_common(6) if k not in ("0xddf252ad", "Approval")),
            "top_emit": " ".join(e for e, _ in g["emit"].most_common(4)), "example": g["ex"],
        })
    rows.sort(key=lambda r: -r["net_usd"])
    if not rows:
        print("候補なし")
        return
    with open(os.path.join(a.dir, "who.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    hours = prog.get("hours", (prog["next"] - prog["start"]) * 2 / 3600)
    tot = sum(r["net_usd"] for r in rows if r["net_usd"] > 0)
    print(f"blocks {prog['next'] - prog['start']} ({hours:.2f}h), txs {prog['txs']}, cands {len(cands)}, 呼び先 {len(rows)}, ETH ${eth:.0f}")
    print(f"黒字の呼び先 {sum(r['net_usd'] > 0 for r in rows)}、その合計 ${tot:.0f}（1日換算 ${tot / hours * 24:.0f}）")
    sizes = sorted(c["usd"] for c in cands)
    if sizes:
        q = lambda p: sizes[int(p * (len(sizes) - 1))]
        print(f"1件の増え分: 中央値 ${q(.5):.4f}, 90% ${q(.9):.3f}, 99% ${q(.99):.2f}, 最大 ${sizes[-1]:.2f}")
    print(f"{'to':12} {'cand':>5} {'all':>6} {'fail':>5} {'gross':>9} {'gas':>8} {'net':>9} {'max':>8} snd  tokens | sigs")
    for r in rows[:int(os.environ.get("TOPN", "30"))]:
        print(f"{r['to'][:12]} {r['cands']:5} {r['all_tx']:6} {r['fail']:5} {r['gross_usd']:9.2f} {r['gas_usd']:8.2f} {r['net_usd']:9.2f} {r['max_usd']:8.2f} {r['senders']:3}  {r['tokens']} | {r['sigs']}")


if __name__ == "__main__":
    main()
