"""金庫の日での最終確認（生存した候補だけ、1回だけ）。

  python -m engine.lockbox <実行ID>

- scan.py と同じ分け方・同じしきい値（探す日の分位点）で条件を作り直し、金庫の日だけで成績を出す
- 参照（海外）データが無い日は、海外の部品を使う候補からは外す
- 金庫を何回・何個の候補に使ったかを results/lockbox_ledger.json に残す（使うほど価値が下がる）
- 基準: 手数料込みでプラス、かつ t値が「この回に試す候補数」で厳しくした値以上
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from . import features as F
from .dataset import load_market
from .scan import ALPHA, BLOCK_S, RESULTS, conditions, outcomes, split_days, stat


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_id")
    a = ap.parse_args()
    run_dir = RESULTS / "scans" / a.run_id
    todo = []
    for d in sorted(run_dir.iterdir()):
        c = pd.read_csv(d / "candidates.csv")
        s = c[c["survived"] == True]  # noqa: E712
        if len(s):
            todo.append((d.name, json.loads((d / "summary.json").read_text(encoding="utf-8")), s))
    k = sum(len(s) for _, _, s in todo)
    z = NormalDist().inv_cdf(1 - ALPHA / max(1, k))
    print(f"金庫で確かめる候補: {k}個 → 必要t {z:.2f}")
    out = []
    for name, summ, surv in todo:
        venue, symbol = summ["market"].split(":")
        m = load_market(venue, symbol)
        days = split_days(m.days)
        assert days == summ["days"], "日の分け方がスキャン時と違う"
        feat = F.compute(m.grid).shift(1)
        gday = m.grid["day"].to_numpy()
        conds = dict(conditions(feat, np.isin(gday, days["disc"])))
        ref_missing = {n.split(": ")[1] for n in m.notes if "が無い日" in n}
        ref_missing = {d.strip() for x in ref_missing for d in x.split(",")}
        ocs = {o["name"]: o for o in outcomes(m)}
        sec0 = m.grid.index[0]
        for _, r in surv.iterrows():
            uses_ref = any(x in r["cond"] for x in ("ref_", "gap_", "basis_", "rbtc_"))
            lock = [d for d in days["lock"] if not (uses_ref and d in ref_missing)]
            oc = ocs[r["outcome"]]
            pos = (oc["sec"] - sec0).astype(np.int64)
            mask = conds[r["cond"]][pos] & np.isin(gday[pos], lock)
            s = stat(oc["value"], oc["weight"], oc["sec"] // BLOCK_S, mask)
            ok = bool(s["mean"] > 0 and (s["t"] or 0) >= z)
            out.append({"market": summ["market"], "cond": r["cond"], "outcome": r["outcome"],
                        "disc_mean": r["disc_mean"], "val_mean": r["val_mean"],
                        "lock_days": ",".join(lock), "lock_n": s["n"], "lock_mean": s["mean"], "lock_t": s["t"],
                        "passed": ok})
    df = pd.DataFrame(out)
    df.to_csv(run_dir / "lockbox.csv", index=False)
    print(df[["market", "cond", "outcome", "disc_mean", "val_mean", "lock_n", "lock_mean", "lock_t", "passed"]].to_string(index=False))
    p = RESULTS / "lockbox_ledger.json"
    led = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    led.append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "run_id": a.run_id,
                "n_candidates": k, "lock_days": sorted({d for x in df["lock_days"] for d in x.split(",") if d})})
    p.write_text(json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
