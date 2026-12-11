"""新しいプール（V4）の生まれてからの動きを数える（タスク15の2歩目。読むだけ）。

使い方: python -m engine.ocnewact --chain unichain
入力: results/ocnew/<chain>.jsonl と <chain>_tokens.json
出力: results/ocnew/<chain>_act.json（プールごと: 段, 流動性が入るまでの秒, 時間帯ごとの売買回数）

段（Muse 008 の分け方の簡易版）: A=両方とも主要トークン（名前と出現回数で判定。名前のなりすましは未確認）, N=それ以外
"""
import argparse, json, os
from collections import Counter
from engine import chain as ch

SWAP = "0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f"
MODLIQ = "0xf208f4912782fd25c7f114ca3723a2d5dd6f3bcc3ac8db5af63baa85f711d5ec"
MAJOR = {"WETH", "NATIVE", "USDC", "USDT", "USD₮0", "USDT0", "WBTC", "cbBTC", "weETH", "wstETH", "rETH", "cbETH",
         "ezETH", "UNI", "DAI", "wS", "stS", "LINEA", "PAXG", "FBTC", "SOL", "HYPE", "WMNT", "USDe"}
BUCKETS = [(60, "0-1分"), (300, "1-5分"), (900, "5-15分"), (3600, "15-60分"), (21600, "1-6時間"), (86400, "6-24時間"), (10**12, "24時間超")]


def bucket(s):
    for lim, name in BUCKETS:
        if s < lim:
            return name


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chain", required=True); ap.add_argument("--tier", default=None)
    ap.add_argument("--step", type=int, default=10000); a = ap.parse_args()
    d = os.path.join("results", "ocnew")
    rows = [json.loads(l) for l in open(os.path.join(d, a.chain + ".jsonl")) if '"v4"' in l]
    sym = json.load(open(os.path.join(d, a.chain + "_tokens.json")))
    tier_of = lambda r: "A" if sym.get(r["t0"]) in MAJOR and sym.get(r["t1"]) in MAJOR else "N"
    if a.tier:
        rows = [r for r in rows if tier_of(r) == a.tier]
    if not rows:
        print("V4 なし"); return
    head = ch.block_number(a.chain)
    sec = (ch.block_time(a.chain, head) - ch.block_time(a.chain, head - 10000)) / 10000
    ids = [r["pool"] for r in rows]
    start = min(r["b"] for r in rows)
    pm = rows[0]["factory"]
    ev = {}
    for t, name in ((SWAP, "swap"), (MODLIQ, "liq")):
        for i in range(0, len(ids), 50):
            logs, _ = ch.get_logs(a.chain, t, start, head, a.step, address=pm, topic1=ids[i:i + 50], log=lambda *x: None)
            for lg in logs:
                ev.setdefault(lg["topics"][1].lower(), []).append((name, int(lg["blockNumber"], 16)))
    out = []
    for r in rows:
        s0, s1 = sym.get(r["t0"], "?"), sym.get(r["t1"], "?")
        tier = tier_of(r)
        es = ev.get(r["pool"], [])
        liq = [b for n, b in es if n == "liq"]
        sw = Counter(bucket((b - r["b"]) * sec) for n, b in es if n == "swap")
        out.append({"pool": r["pool"], "pair": f"{s0}/{s1}", "tier": tier, "age_h": round((head - r["b"]) * sec / 3600, 1),
                    "liq_after_s": round((min(liq) - r["b"]) * sec) if liq else None, "n_liq": len(liq),
                    "swaps": dict(sw), "n_swap": sum(sw.values())})
    json.dump(out, open(os.path.join(d, a.chain + "_act.json"), "w"), ensure_ascii=False, indent=0)
    for tier in "AN":
        g = [o for o in out if o["tier"] == tier]
        if not g:
            continue
        tot = Counter()
        for o in g:
            tot.update(o["swaps"])
        print(f"[{a.chain}] 段{tier}: プール{len(g)}, 流動性あり{sum(1 for o in g if o['n_liq'])}, 売買あり{sum(1 for o in g if o['n_swap'])}, "
              f"売買合計{sum(o['n_swap'] for o in g)}, 時間帯 {[(n, tot.get(n, 0)) for _, n in BUCKETS]}", flush=True)


if __name__ == "__main__":
    main()
