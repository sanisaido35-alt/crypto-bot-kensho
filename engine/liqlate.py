"""E014 で集めた清算の取引（*_who.jsonl）の受け取りを読み直し、借り手ごとに「最初の清算のあと、
同じ借り手がまだ清算できたか」を数える（相談/036 の (B) 机上判定: 勝った bot より1ブロック遅れたら何が残るか）。

  python -m engine.liqlate --chain sonic      # 受け取りを読み直して results/ocliq/<chain>_late.jsonl
  python -m engine.liqlate --report           # 集計
新しい収集はしない（既に記録した取引の受け取りだけを読む）。
"""
import argparse, json, os, statistics as st
from . import chain as ch

AAVE = "0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286"
MORPHO = "0xa4946ede45d0c6f06a0f5ce92c9ad3b4751452d2fe0e25010783bcab57a67e41"
COMP = "0x298637f684da70674f26509b10f07ec2fbc77a335ab1e7d6215a4b2484d8bb52"
CHAINS = ['gnosis_official', 'ink', 'katana', 'linea', 'mantle', 'scroll', 'soneium', 'sonic']


def borrowers(rc):
    out = []
    for lg in rc["logs"]:
        t = lg["topics"]
        if t and t[0] in (AAVE, MORPHO) and len(t) > 3:
            out.append(lg["address"].lower() + ":" + "0x" + t[3][-40:])
        elif t and t[0] == COMP:
            out.append(lg["address"].lower() + ":" + "0x" + lg["data"][2 + 64 + 24: 2 + 128])
    return out


def fetch(c):
    p = f"results/ocliq/{c}_late.jsonl"
    done = {json.loads(l)["h"] for l in open(p, encoding="utf-8")} if os.path.exists(p) else set()
    who = [json.loads(l) for l in open(f"results/ocliq/{c}_who.jsonl", encoding="utf-8")]
    with open(p, "a", encoding="utf-8") as f:
        for w in who:
            if w["h"] in done:
                continue
            try:
                rc = ch.call(c, "eth_getTransactionReceipt", [w["h"]])
                f.write(json.dumps({"h": w["h"], "b": w["b"], "from": w["from"], "bor": borrowers(rc)}) + "\n"); f.flush()
            except Exception as ex:
                print("skip", w["h"][:12], str(ex)[:60], flush=True)
    print(c, "done", flush=True)


def report():
    from .ocwho import CH, prices, native_price
    res = {}
    for c in CHAINS:
        p = f"results/ocliq/{c}_late.jsonl"
        if not os.path.exists(p):
            continue
        meta = json.load(open(f"results/ocliq/{c}.json"))
        spb = (meta["t_end"] - meta["t_start"]) / (meta["end"] - meta["start"])
        who = {json.loads(l)["h"]: json.loads(l) for l in open(f"results/ocliq/{c}_who.jsonl", encoding="utf-8")}
        late = [json.loads(l) for l in open(p, encoding="utf-8")]
        llama, cg = CH[c]
        px = prices(llama, sorted({t for w in who.values() for t in w["net"]})); npx = native_price(cg)

        def usd(w):
            return sum(int(v) / 10 ** px[t.lower()][1] * px[t.lower()][0] for t, v in w["net"].items()
                       if t.lower() in px) - w["gas"] / 1e18 * npx
        first, rows = {}, []
        for r in sorted(late, key=lambda r: r["b"]):
            v = usd(who[r["h"]])
            for bo in set(r["bor"]):
                if bo in first and 1 <= r["b"] - first[bo][0] <= 30:  # 最初の清算から30ブロック以内に同じ借り手がまた清算された
                    rows.append({"lag": r["b"] - first[bo][0], "v": v, "same": r["from"] == first[bo][1]})
                    break
            for bo in r["bor"]:
                if bo not in first or r["b"] - first[bo][0] > 30:
                    first[bo] = (r["b"], r["from"])
        bs = [r["b"] for r in late]
        days = (max(bs) - min(bs)) * spb / 86400
        pos = sum(r["v"] for r in rows if r["v"] > 0)
        res[c] = {"日数": round(days, 1), "取引": len(late), "後追い": len(rows),
                  "後追いのうち別の人": sum(not r["same"] for r in rows),
                  "後追いの遅れ中央(ブロック)": st.median([r["lag"] for r in rows]) if rows else None,
                  "後追いの純額中央": round(st.median([r["v"] for r in rows]), 2) if rows else None,
                  "後追いのプラス合計/日": round(pos / max(days, 0.01), 2)}
        print(c, res[c], flush=True)
    json.dump(res, open("results/ocliq/late1block.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--chain"); ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    report() if a.report else fetch(a.chain)
