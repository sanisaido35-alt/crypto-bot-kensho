"""後追いの清算（liqlate）で、最初の清算の次のブロックに借り手がまだ清算できたか（健全度<1）を、過去の状態で確かめる。
  python -m engine.liqhf gnosis_official
Aave 系だけ。getUserAccountData(user) の6番目が健全度（1e18 が 1.0）。
"""
import json, sys
from . import chain as ch

c = sys.argv[1]
late = sorted([json.loads(l) for l in open(f"results/ocliq/{c}_late.jsonl", encoding="utf-8")], key=lambda r: r["b"])
who = {json.loads(l)["h"]: json.loads(l) for l in open(f"results/ocliq/{c}_who.jsonl", encoding="utf-8")}


def hf(pool, user, b):
    r = ch.call(c, "eth_call", [{"to": pool, "data": "0xbf92857c" + user[2:].rjust(64, "0")}, hex(b)])
    return int(r[2 + 64 * 5: 2 + 64 * 6], 16) / 1e18


first, out = {}, []
for r in late:
    for bo in set(r["bor"]):
        if bo in first and 1 <= r["b"] - first[bo] <= 30:
            pool, user = bo.split(":")
            try:
                seq = [round(hf(pool, user, b), 4) for b in range(first[bo], r["b"] + 1)]
            except Exception as ex:
                seq = "err " + str(ex)[:60]
            out.append({"h": r["h"], "first": first[bo], "b": r["b"], "user": user, "hf": seq})
            print(r["b"] - first[bo], user[:10], seq, flush=True)
            break
    for bo in r["bor"]:
        if bo not in first or r["b"] - first[bo] > 30:
            first[bo] = r["b"]
json.dump(out, open(f"results/ocliq/{c}_hf.json", "w"), indent=1)
