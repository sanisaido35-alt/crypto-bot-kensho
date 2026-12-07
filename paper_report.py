"""ペーパートレードの成績を戦略ごとに比べる。

  python paper_report.py            # paper/ の全期間
  python paper_report.py 20261124   # その日だけ

出すもの: 損益（時価評価）、最大ドローダウン、約定回数、買い／売り、在庫の偏り、
         リベート、約定60秒後の値動き（狩られ具合）、約定までの待ち時間
"""
from __future__ import annotations

import glob
import sys

import numpy as np
import pandas as pd


def load(kind: str, day: str | None) -> pd.DataFrame:
    files = sorted(glob.glob(f"paper/{kind}_{day or '*'}.csv"))
    if not files:
        return pd.DataFrame()
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    df["ts"] = pd.to_datetime(df["ts"], format="ISO8601", utc=True)
    return df


def main() -> None:
    day = sys.argv[1] if len(sys.argv) > 1 else None
    fills, snap, mid = load("fills", day), load("snap", day), load("mid", day)
    if snap.empty:
        print("まだ記録がありません")
        return
    hours = (snap["ts"].max() - snap["ts"].min()).total_seconds() / 3600
    print(f"期間: {snap['ts'].min():%m/%d %H:%M} 〜 {snap['ts'].max():%m/%d %H:%M} UTC（{hours:.1f}時間）\n")

    ms = mid.dropna(subset=["mid"]).set_index("ts")["mid"].sort_index() if not mid.empty else pd.Series(dtype=float)
    rows = []
    for name, s in snap.groupby("strategy"):
        s = s.sort_values("ts")
        eq = s["mtm_jpy"].to_numpy()
        dd = float(np.max(np.maximum.accumulate(eq) - eq)) if len(eq) else 0.0
        f = fills[fills["strategy"] == name] if not fills.empty else pd.DataFrame()
        r = {"戦略": name, "損益(円)": round(eq[-1]), "最大DD(円)": round(dd), "約定": len(f),
             "買い": int((f["side"] == "buy").sum()) if len(f) else 0,
             "売り": int((f["side"] == "sell").sum()) if len(f) else 0,
             "在庫|平均|": round(s["inventory"].abs().mean(), 4), "在庫最大": round(s["inventory"].abs().max(), 4),
             "リベート(円)": round(-f["fee_jpy"].sum(), 1) if len(f) else 0.0}
        if len(f) and len(ms):
            idx = ms.index.searchsorted(f["ts"] + pd.Timedelta(seconds=60))
            ok = idx < len(ms)
            m60 = ms.to_numpy()[idx[ok]]
            sign = np.where(f["side"].to_numpy()[ok] == "buy", 1, -1)
            px = f["price"].to_numpy()[ok]
            # 指値側から見た60秒後の損益（bps、手数料抜き）。マイナス = 狩られた
            r["60秒後bps"] = round(float(np.mean(sign * (m60 - px) / px * 1e4)), 2)
            r["待ち中央値s"] = round(float(f["wait_ms"].median()) / 1000, 1)
        rows.append(r)
    print(pd.DataFrame(rows).to_string(index=False))
    if not fills.empty:
        print("\n理由別（f006 は signal=条件で入った / exit=在庫を減らす決済）")
        print(fills.groupby(["strategy", "reason", "side"]).size().to_string())
    h = load("health", day)
    if not h.empty:
        ev = h[h["event"].isin(["halt", "resume"]) | h["detail"].astype(str).str.contains("切断|エラー")]
        print(f"\n受信の停止・切断: {len(ev)}件")


if __name__ == "__main__":
    main()
