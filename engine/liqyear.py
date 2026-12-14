"""Gnosis の清算（Aave 系の LiquidationCall）を過去 N 日さかのぼって集め、日ごとの件数と返済額を出す（相談/038 問1-2: 荒れた期間の頻度）。
  python -m engine.liqyear gnosis_official 365
出力: results/ocliq_year/<chain>.jsonl（b, user, debt, amt）
"""
import json, os, sys
from . import chain as ch

AAVE = "0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286"
c, days = sys.argv[1], float(sys.argv[2])
os.makedirs("results/ocliq_year", exist_ok=True)
head = ch.block_number(c); t_head = ch.block_time(c, head)
sec = (t_head - ch.block_time(c, head - 10000)) / 10000
start = head - int(days * 86400 / sec)
print(c, sec, start, head, flush=True)
logs, step = ch.get_logs(c, [AAVE], start, head, 20000)
with open(f"results/ocliq_year/{c}.jsonl", "w") as f:
    for lg in logs:
        t = lg["topics"]
        f.write(json.dumps({"b": int(lg["blockNumber"], 16), "debt": "0x" + t[2][-40:], "user": "0x" + t[3][-40:],
                            "amt": int(lg["data"][2:66], 16)}) + "\n")
json.dump({"start": start, "end": head, "t_start": ch.block_time(c, start), "t_end": t_head, "n": len(logs)},
          open(f"results/ocliq_year/{c}.json", "w"))
print("done", len(logs), flush=True)
