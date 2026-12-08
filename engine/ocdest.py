"""ocflow の dests.jsonl を、行き先の住所ごと・呼び先（bot）ごとにまとめる（相談/004 問3-B）。

使い方: python -m engine.ocdest results/ocflow/linea_run4 [--top 12]

- 値段は DefiLlama の現在値。値段が付かないトークンは「不明」として数だけ出す
- ガス代は、その呼び先への全取引（失敗も含む）を引く
- 出力: 画面と <dir>/dests_summary.json
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter, defaultdict

from engine import ocwho


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--top", type=int, default=12)
    a = ap.parse_args()
    llama, cg = ocwho.CH[ocwho.chain_of(a.dir)]
    rows = [json.loads(x) for x in open(os.path.join(a.dir, "dests.jsonl"), encoding="utf-8")]
    tos = json.load(open(os.path.join(a.dir, "tos.json")))
    prog = json.load(open(os.path.join(a.dir, "progress.json")))
    hours = prog.get("hours") or 1.0
    tokc = Counter(t for r in rows for d in r["dests"].values() for t in d)
    px = ocwho.prices(llama, [t for t, _ in tokc.most_common(400)])
    nat = ocwho.native_price(cg)
    dst = defaultdict(lambda: {"n": 0, "usd": 0.0, "unk": 0, "max": 0.0, "to": Counter(), "from": Counter(), "tok": Counter(), "ex": ""})
    bot = defaultdict(lambda: {"n": 0, "usd": 0.0, "dst": Counter()})
    for r in rows:
        for addr, toks in r["dests"].items():
            usd, unk = 0.0, 0
            for t, v in toks.items():
                if t in px:
                    p, dec, sym = px[t]
                    usd += int(v) / 10 ** dec * p
                    dst[addr]["tok"][sym] += 1
                else:
                    unk += 1
            g = dst[addr]
            g["n"] += 1
            g["usd"] += usd
            g["unk"] += unk
            g["to"][r["to"]] += 1
            g["from"][r["from"]] += 1
            if usd >= g["max"]:
                g["max"], g["ex"] = usd, r["h"]
            b = bot[r["to"]]
            b["usd"] += usd
            b["dst"][addr] += 1
        bot[r["to"]]["n"] += 1
    print(f"== {a.dir}: {hours:.2f}時間, 記録 {len(rows)}, 行き先 {len(dst)}, 呼び先 {len(bot)}")
    print("-- 行き先ごと（値段の付いた受け取り額の多い順）")
    out = {"hours": hours, "dests": [], "bots": []}
    for addr, g in sorted(dst.items(), key=lambda x: -x[1]["usd"])[:a.top]:
        print(f"{addr} n={g['n']} ${g['usd']:.2f} (${g['usd'] / hours * 24:.0f}/日) 最大${g['max']:.2f} 不明{g['unk']} "
              f"bot{len(g['to'])} 送信者{len(g['from'])} {dict(g['tok'].most_common(4))} 例 {g['ex']}")
        out["dests"].append({"addr": addr, "n": g["n"], "usd": g["usd"], "max": g["max"], "unk": g["unk"],
                             "bots": g["to"].most_common(5), "froms": len(g["from"]), "tok": g["tok"].most_common(6), "ex": g["ex"]})
    print("-- 呼び先ごと（行き先へ送った額 − その呼び先の全ガス代）")
    for to, b in sorted(bot.items(), key=lambda x: -x[1]["usd"])[:a.top]:
        t = tos.get(to, [0, 0, 0, 0])
        gas = t[2] / 1e18 * nat
        print(f"{to} 記録{b['n']} / 全{t[0]}(失敗{t[1]}) 送り${b['usd']:.2f} ガス${gas:.2f} 差${b['usd'] - gas:.2f} "
              f"(${(b['usd'] - gas) / hours * 24:.0f}/日) 行き先{len(b['dst'])} 主 {b['dst'].most_common(1)[0]}")
        out["bots"].append({"to": to, "n": b["n"], "all": t[0], "fail": t[1], "usd": b["usd"], "gas": gas,
                            "dsts": b["dst"].most_common(5)})
    json.dump(out, open(os.path.join(a.dir, "dests_summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
