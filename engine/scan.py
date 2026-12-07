"""歪みスキャナー。

  python -m engine.scan bitbank:xrp_jpy bitbank:btc_jpy bitbank:eth_jpy

やること:
  1. 状態の部品（features.py）を全部計算し、1秒ずらす（未来の情報を使わないため）
  2. 部品ごとに「小さい側10%・25%／大きい側25%・10%」（種類の部品は値ごと）で条件を作る
  3. 条件 × 儲けの物差し（MMで買い指値／売り指値／両側、成行で買い／売り）× 時間幅 を総当たり
  4. 日を「探す日 50% → 確かめる日 30% → 金庫 20%」に分ける
     - 探す日で: 手数料込みでプラス、t値3以上、5分ブロックが30個以上 のものを候補に
     - 確かめる日で: 候補の数（過去の実行分も累積）で厳しくした基準を超えたものだけ「生存」
     - 金庫の日はここでは絶対に使わない（findings に上げる最終確認用）
  5. 結果を results/scans/<実行ID>/ と notebook/experiments/auto/ に書く

統計:
  5分ごとのブロックで平均を取り、ブロック平均のばらつきから t値を出す（近い時刻どうしの相関を弱めるため）
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from . import features as F
from .dataset import Market, load_market

HORIZONS = (10, 60, 300)      # 成行
MAKER_HORIZONS = (60, 300)    # 指値。10秒は間に約定がなく測れないことが多い（E008）
BLOCK_S = 300
DISC_T = 3.0
MIN_BLOCKS = 30
ALPHA = 0.05
SPLIT = (0.5, 0.3)  # 探す・確かめる。残りが金庫
RESULTS = Path("results")
NOTE_DIR = Path("notebook") / "experiments" / "auto"


def split_days(days: list[str]) -> dict[str, list[str]]:
    n = len(days)
    a = max(1, int(round(n * SPLIT[0])))
    b = max(1, int(round(n * SPLIT[1])))
    if n - a - b < 1:
        b = max(1, n - a - 1)
    return {"disc": days[:a], "val": days[a:a + b], "lock": days[a + b:]}


def conditions(feat: pd.DataFrame, disc_mask: np.ndarray) -> list[tuple[str, np.ndarray]]:
    out = []
    for name in feat.columns:
        x = feat[name].to_numpy()
        kind = F.REGISTRY[name]["kind"]
        if kind == "cat":
            for v in np.unique(x[~np.isnan(x)]):
                out.append((f"{name}=={int(v)}", x == v))
            continue
        xd = x[disc_mask & ~np.isnan(x)]
        if len(xd) < 1000 or np.nanstd(xd) == 0:
            continue
        q = np.quantile(xd, [0.1, 0.25, 0.75, 0.9])
        out += [(f"{name}<=q10({q[0]:.3g})", x <= q[0]), (f"{name}<=q25({q[1]:.3g})", x <= q[1]),
                (f"{name}>=q75({q[2]:.3g})", x >= q[2]), (f"{name}>=q90({q[3]:.3g})", x >= q[3])]
    return out


def outcomes(m: Market) -> list[dict]:
    """儲けの物差し。各要素: name, sec(その事象の秒), value(bps, 手数料込み), weight"""
    g = m.grid
    mid = g["mid"].to_numpy()
    secs = g.index.to_numpy()
    t0 = secs[0]
    out = []
    # 成行で入って h秒後に出る（往復の手数料＋スプレッド込み）
    cost = 2 * m.fees["taker"] + m.spread_bps
    for h in HORIZONS:
        fwd = (np.roll(mid, -h) / mid - 1) * 1e4
        fwd[-h:] = np.nan
        same_day = g["day"].to_numpy() == np.roll(g["day"].to_numpy(), -h)
        fwd[~same_day] = np.nan
        ok = ~np.isnan(fwd)
        out.append({"name": f"taker_long_{h}s", "sec": secs[ok], "value": fwd[ok] - cost, "weight": np.ones(ok.sum())})
        out.append({"name": f"taker_short_{h}s", "sec": secs[ok], "value": -fwd[ok] - cost, "weight": np.ones(ok.sum())})
    # 指値で並んでいて約定した（攻めた側の反対）。h秒後の仲値で評価
    tr = m.trades
    idx = (tr["sec"].to_numpy() - t0).astype(np.int64)
    side = tr["side"].to_numpy()
    px = tr["price"].to_numpy()
    w = px * tr["size"].to_numpy()
    for h in MAKER_HORIZONS:
        j = idx + h
        ok = j < len(mid)
        mh = np.full(len(idx), np.nan)
        mh[ok] = mid[j[ok]]
        edge = side * (px - mh) / px * 1e4 - m.fees["maker"]
        good = ~np.isnan(edge)
        for nm, sel in (("maker_bid", side < 0), ("maker_ask", side > 0), ("maker_both", np.ones(len(side), bool))):
            s = good & sel
            out.append({"name": f"{nm}_{h}s", "sec": tr["sec"].to_numpy()[s], "value": edge[s], "weight": w[s]})
    return out


def stat(value, weight, block, mask) -> dict:
    """事象の加重平均と、ブロック単位のクラスタ頑健標準誤差による t値。

    注意（2026-11-23 に見つけたバグ）: ブロック平均を1ブロック1票で平均すると、
    「条件に当てはまる事象の数」がその後の値動きに左右されるため偏る（ランダムでもプラスに見えた）。
    平均は事象ごとの加重平均のまま、ばらつきだけをブロック単位で見積もる。
    """
    v, w, b = value[mask], weight[mask], block[mask]
    if len(v) == 0:
        return {"n": 0, "blocks": 0, "mean": np.nan, "t": np.nan}
    ub, inv = np.unique(b, return_inverse=True)
    G = len(ub)
    W = w.sum()
    mean = float((v * w).sum() / W)
    if G < 2:
        return {"n": int(len(v)), "blocks": G, "mean": mean, "t": np.nan}
    s = np.bincount(inv, weights=w * (v - mean))
    se = np.sqrt((s ** 2).sum() * G / (G - 1)) / W
    t = float(mean / se) if se > 0 else np.nan
    return {"n": int(len(v)), "blocks": G, "mean": mean, "t": t}


def ledger_k(market: str, val_key: str, add: int) -> int:
    """確かめる日のデータを何回使ったか（累積の候補数）。使うほど基準が厳しくなる。"""
    p = RESULTS / "validation_ledger.json"
    led = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    key = f"{market}|{val_key}"
    led[key] = led.get(key, 0) + add
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")
    return led[key]


def scan_market(m: Market, run_id: str, persist_ledger: bool = True) -> dict:
    days = split_days(m.days)
    feat = F.compute(m.grid).shift(1)  # 1秒ずらす
    gday = m.grid["day"].to_numpy()
    disc_rows = np.isin(gday, days["disc"])
    conds = conditions(feat, disc_rows)
    sec0 = m.grid.index[0]
    rows = []
    base = []
    for oc in outcomes(m):
        pos = (oc["sec"] - sec0).astype(np.int64)
        oday = gday[pos]
        block = oc["sec"] // BLOCK_S
        in_disc, in_val = np.isin(oday, days["disc"]), np.isin(oday, days["val"])
        base.append({"outcome": oc["name"], **{f"disc_{k}": v for k, v in stat(oc["value"], oc["weight"], block, in_disc).items()}})
        for cname, cmask in conds:
            cm = cmask[pos]
            s = stat(oc["value"], oc["weight"], block, cm & in_disc)
            rows.append({"cond": cname, "outcome": oc["name"], **{f"disc_{k}": v for k, v in s.items()},
                         "_val": (oc, block, cm & in_val)})
    tested = len(rows)
    cands = [r for r in rows if r["disc_mean"] > 0 and (r["disc_t"] or 0) >= DISC_T and r["disc_blocks"] >= MIN_BLOCKS]
    val_key = hashlib.md5(",".join(days["val"]).encode()).hexdigest()[:8]
    k_cum = ledger_k(m.name, val_key, len(cands)) if persist_ledger else max(1, len(cands))
    z = NormalDist().inv_cdf(1 - ALPHA / max(1, k_cum))
    for r in cands:
        oc, block, vm = r["_val"]
        s = stat(oc["value"], oc["weight"], block, vm)
        r.update({f"val_{k}": v for k, v in s.items()})
        r["survived"] = bool(s["mean"] > 0 and (s["t"] or 0) >= z and s["blocks"] >= MIN_BLOCKS // 2)
    for r in rows:
        r.pop("_val", None)
    df = pd.DataFrame(rows)
    cdf = pd.DataFrame(cands) if cands else pd.DataFrame(columns=list(df.columns) + ["survived"])
    summary = {
        "run_id": run_id, "market": m.name, "days": days, "notes": m.notes,
        "n_features": int(feat.shape[1]), "n_conditions": len(conds), "n_tested": tested,
        "n_candidates": len(cands), "k_cumulative": k_cum, "z_threshold": round(z, 2),
        "n_survived": int(cdf["survived"].sum()) if len(cdf) else 0,
    }
    return {"summary": summary, "all": df, "cands": cdf, "baseline": pd.DataFrame(base)}


def write_results(res: dict) -> Path:
    s = res["summary"]
    d = RESULTS / "scans" / s["run_id"] / s["market"].replace(":", "_")
    d.mkdir(parents=True, exist_ok=True)
    res["all"].to_csv(d / "all.csv", index=False)
    res["cands"].to_csv(d / "candidates.csv", index=False)
    res["baseline"].to_csv(d / "baseline.csv", index=False)
    (d / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    # 実験ノートへの自動記録
    NOTE_DIR.mkdir(parents=True, exist_ok=True)
    surv = res["cands"][res["cands"]["survived"]] if len(res["cands"]) else res["cands"]
    top = res["cands"].sort_values("disc_t", ascending=False).head(10) if len(res["cands"]) else res["cands"]
    lines = [
        f"# SCAN {s['run_id']} {s['market']}", "",
        "- 自動記録（engine/scan.py）",
        f"- 探す日: {s['days']['disc'][0]}〜{s['days']['disc'][-1]}（{len(s['days']['disc'])}日）",
        f"- 確かめる日: {s['days']['val'][0]}〜{s['days']['val'][-1]}（{len(s['days']['val'])}日）",
        f"- 金庫（未使用）: {', '.join(s['days']['lock']) or 'なし'}",
        f"- 部品 {s['n_features']}個 → 条件 {s['n_conditions']}個 → 試した組み合わせ {s['n_tested']}個",
        f"- 探す日で候補: {s['n_candidates']}個 / 確かめる日の累積候補数 {s['k_cumulative']} → 必要なt値 {s['z_threshold']}",
        f"- **生存: {s['n_survived']}個**",
    ] + [f"- 注意: {n}" for n in s["notes"]] + ["", "## 手数料込みの素の成績（条件なし、探す日）", "",
         "| 物差し | 平均bps | t |", "|---|---|---|"]
    for _, b in res["baseline"].iterrows():
        lines.append(f"| {b['outcome']} | {b['disc_mean']:.2f} | {b['disc_t']:.1f} |")
    lines += ["", "## 生存", ""]
    if len(surv):
        lines += ["| 条件 | 物差し | 探す日 平均/t | 確かめる日 平均/t |", "|---|---|---|---|"]
        for _, r in surv.iterrows():
            lines.append(f"| `{r['cond']}` | {r['outcome']} | {r['disc_mean']:.2f} / {r['disc_t']:.1f} | {r['val_mean']:.2f} / {r['val_t']:.1f} |")
    else:
        lines.append("なし")
    lines += ["", "## 探す日での上位候補（確かめる日の結果つき）", ""]
    if len(top):
        lines += ["| 条件 | 物差し | 探す日 平均/t | 確かめる日 平均/t | 生存 |", "|---|---|---|---|---|"]
        for _, r in top.iterrows():
            lines.append(f"| `{r['cond']}` | {r['outcome']} | {r['disc_mean']:.2f} / {r['disc_t']:.1f} | "
                         f"{r['val_mean']:.2f} / {r['val_t']:.1f} | {'○' if r['survived'] else '×'} |")
    else:
        lines.append("なし")
    p = NOTE_DIR / f"SCAN-{s['run_id']}-{s['market'].replace(':', '_')}.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("markets", nargs="+", help="venue:symbol 例 bitbank:xrp_jpy")
    a = ap.parse_args()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    for spec in a.markets:
        v, s = spec.split(":")
        m = load_market(v, s)
        res = scan_market(m, run_id)
        p = write_results(res)
        print(json.dumps(res["summary"], ensure_ascii=False))
        print(f"→ {p}")


if __name__ == "__main__":
    main()
