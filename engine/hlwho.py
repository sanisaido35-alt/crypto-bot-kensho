"""Hyperliquid で「誰が、どの銘柄で、どれだけ取っているか」を口座ごとに数える。

  python -m engine.hlwho                 # lake/trades/hyperliquid の全部
  python -m engine.hlwho --since 2026-11-24

取り分 = 約定のあと h 秒の値動きで測る（markout）。指値側・攻め側の両方を口座ごとに足す。
  指値側の向き: side=B（買いが攻めた）なら売り手 users[1] が指値で売った → 向き −1
  取り分(ドル) = 向き × (h秒後の最終約定値 − 約定値) × 数量
手数料・リベートは入れていない（総額）。h秒より長く持った分の損益も入らない。

出力: results/hlwho/<実行時刻>/coins.csv（銘柄ごと）, accounts.csv（口座ごと）, coin_account.csv
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

SRC = Path("lake") / "trades" / "hyperliquid"
H = (10, 60, 300)


def load(since: str | None) -> pd.DataFrame:
    files = [f for d in sorted(SRC.iterdir()) if d.is_dir() and (since is None or d.name >= since)
             for f in sorted(d.glob("*.parquet"))]
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    df = df.drop_duplicates(["coin", "tid", "time"]).sort_values(["coin", "time", "tid"]).reset_index(drop=True)
    return df


def markouts(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for coin, g in df.groupby("coin", sort=False):
        g = g.copy()
        last = g.drop_duplicates("time", keep="last")[["time", "px"]]
        for h in H:
            q = pd.DataFrame({"time": g["time"].values + h * 1000})
            m = pd.merge_asof(q, last.rename(columns={"px": f"p{h}"}), on="time", direction="backward")
            ok = g["time"].values + h * 1000 <= g["time"].max()  # 終わり際は未来が無い
            g[f"p{h}"] = np.where(ok, m[f"p{h}"].values, np.nan)
        out.append(g)
    df = pd.concat(out, ignore_index=True)
    df["notional"] = df["px"] * df["sz"]
    df["mdir"] = np.where(df["side"] == "B", -1.0, 1.0)  # 指値側の向き
    df["maker"] = np.where(df["side"] == "B", df["seller"], df["buyer"])
    df["taker"] = np.where(df["side"] == "B", df["buyer"], df["seller"])
    for h in H:
        df[f"mk{h}"] = df["mdir"] * (df[f"p{h}"] - df["px"]) * df["sz"]  # 指値側のドル。攻め側はこの符号反転
    return df


def coin_table(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for coin, g in df.groupby("coin"):
        mk = g.groupby("maker")["notional"].sum().sort_values(ascending=False)
        share = mk / mk.sum()
        tk = g.groupby("taker")["notional"].sum()
        v = g.dropna(subset=["mk60"])
        r = {"coin": coin, "約定数": len(g), "出来高$": round(g["notional"].sum()),
             "指値側の口座数": len(mk), "上位1の占有": round(share.iloc[0], 3),
             "上位5の占有": round(share.iloc[:5].sum(), 3), "HHI": round((share ** 2).sum(), 3),
             "攻め側の口座数": len(tk),
             "小口の攻め（<1万$/期間）の割合": round(tk[tk < 1e4].sum() / tk.sum(), 3)}
        for h in H:
            vv = g.dropna(subset=[f"mk{h}"])
            r[f"指値側{h}s_bps"] = round(vv[f"mk{h}"].sum() / vv["notional"].sum() * 1e4, 2) if len(vv) else np.nan
        # 小口の攻めに当たったときだけの指値側の取り分
        small = set(tk[tk < 1e4].index)
        s = v[v["taker"].isin(small)]
        r["小口相手の指値60s_bps"] = round(s["mk60"].sum() / s["notional"].sum() * 1e4, 2) if len(s) else np.nan
        rows.append(r)
    return pd.DataFrame(rows).sort_values("出来高$", ascending=False)


def account_table(df: pd.DataFrame) -> pd.DataFrame:
    mk = df.groupby("maker").agg(**{"指値$": ("notional", "sum"), "指値数": ("notional", "size"),
                                    "指値銘柄": ("coin", "nunique")},
                                 **{f"指値{h}s$": (f"mk{h}", "sum") for h in H})
    tk = df.groupby("taker").agg(**{"攻め$": ("notional", "sum"), "攻め数": ("notional", "size")},
                                 **{f"攻め{h}s$": (f"mk{h}", lambda x: -x.sum()) for h in H})
    a = mk.join(tk, how="outer").fillna(0)
    for h in H:
        a[f"合計{h}s$"] = a[f"指値{h}s$"] + a[f"攻め{h}s$"]
    a["指値の割合"] = a["指値$"] / (a["指値$"] + a["攻め$"])
    a["指値300s_bps"] = a["指値300s$"] / a["指値$"].replace(0, np.nan) * 1e4
    return a.sort_values("合計300s$", ascending=False).round(2)


def coin_account(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["coin", "maker"]).agg(**{"指値$": ("notional", "sum"), "指値数": ("notional", "size")},
                                          **{f"指値{h}s$": (f"mk{h}", "sum") for h in H})
    g["指値300s_bps"] = g["指値300s$"] / g["指値$"] * 1e4
    return g.reset_index().sort_values("指値300s$", ascending=False).round(2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default=None)
    a = ap.parse_args()
    df = markouts(load(a.since))
    span = (df["time"].max() - df["time"].min()) / 3.6e6
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    out = Path("results") / "hlwho" / run
    out.mkdir(parents=True, exist_ok=True)
    c, acc, ca = coin_table(df), account_table(df), coin_account(df)
    c.to_csv(out / "coins.csv", index=False, encoding="utf-8-sig")
    acc.to_csv(out / "accounts.csv", encoding="utf-8-sig")
    ca.to_csv(out / "coin_account.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 250)
    print(f"約定 {len(df):,}件、{df['coin'].nunique()}銘柄、{span:.1f}時間、口座 {pd.concat([df.maker, df.taker]).nunique():,}")
    print(c.head(40).to_string(index=False))
    print("\n稼いでいる口座（300秒後で測った合計）上位20")
    print(acc.head(20)[["指値$", "攻め$", "指値の割合", "指値銘柄", "指値300s$", "攻め300s$", "合計300s$", "指値300s_bps"]].to_string())
    print(f"\n保存: {out}")


if __name__ == "__main__":
    main()
