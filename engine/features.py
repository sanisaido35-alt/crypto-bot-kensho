"""状態の部品（特徴量）。

ルール:
  - 各部品は grid（1秒刻み）を受け取り、同じ長さの数値の列を返す
  - 秒 s の値は「秒 s の終わりまでに分かること」だけで作る。使うときは1秒ずらす（scan.py が行う）
  - 新しい部品は @feature で登録するだけでスキャナーの対象になる
  - 部品の名前・意味・追加した日を docstring に書く（heartbeat が読む）
"""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

REGISTRY: dict[str, dict] = {}


def feature(name: str, kind: str = "num", needs: tuple[str, ...] = ()):
    """kind: "num"（大きい・小さいで分ける） / "cat"（値ごとに分ける）。needs: 必要な grid の列。"""
    def deco(fn: Callable[[pd.DataFrame], pd.Series]):
        REGISTRY[name] = {"fn": fn, "kind": kind, "needs": needs, "doc": (fn.__doc__ or "").strip()}
        return fn
    return deco


def _ret(p: pd.Series, k: int) -> pd.Series:
    return (p / p.shift(k) - 1) * 1e4


def _imb(b: pd.Series, s: pd.Series, k: int) -> pd.Series:
    bb, ss = b.rolling(k, min_periods=1).sum(), s.rolling(k, min_periods=1).sum()
    return (bb - ss) / (bb + ss).replace(0, np.nan)


# ---------- 自市場 ----------
for k in (1, 10, 60, 600):
    feature(f"ret_{k}s")(lambda g, k=k: _ret(g["mid"], k))
    REGISTRY[f"ret_{k}s"]["doc"] = f"自市場の仲値の直近{k}秒の変化(bps)"

for k in (10, 60, 600):
    feature(f"ofi_{k}s")(lambda g, k=k: _imb(g["buy_jpy"], g["sell_jpy"], k))
    REGISTRY[f"ofi_{k}s"]["doc"] = f"自市場の直近{k}秒の攻め買い−攻め売りの偏り(-1〜1)"


@feature("vol_ratio")
def vol_ratio(g):
    """自市場の直近60秒の値動きの激しさ ÷ 直近1時間の平均（ボラの急変）"""
    a = _ret(g["mid"], 1).abs()
    return a.rolling(60, min_periods=10).mean() / a.rolling(3600, min_periods=600).mean()


@feature("intensity")
def intensity(g):
    """自市場の直近60秒の約定件数 ÷ 直近1時間の平均（約定の混み具合）"""
    return g["n"].rolling(60, min_periods=1).sum() / (g["n"].rolling(3600, min_periods=600).sum() / 60)


@feature("idle_s")
def idle_s(g):
    """最後の約定から何秒たったか"""
    has = g["n"] > 0
    grp = has.cumsum()
    return grp.groupby(grp).cumcount().astype(float)


@feature("burst_jpy")
def burst_jpy(g):
    """直近10秒の出来高 ÷ 直近1時間の10秒あたり平均（大口・連続約定）"""
    v = g["buy_jpy"] + g["sell_jpy"]
    return v.rolling(10, min_periods=1).sum() / (v.rolling(3600, min_periods=600).sum() / 360)


@feature("hour", kind="cat")
def hour(g):
    """UTCの時（0〜23）"""
    return pd.Series((g.index // 3600) % 24, index=g.index).astype(float)


@feature("dow", kind="cat")
def dow(g):
    """曜日（0=月〜6=日、UTC）"""
    return pd.Series(((g.index // 86400) + 3) % 7, index=g.index).astype(float)


# ---------- 海外（Binance 同じ通貨） ----------
for k in (1, 5, 30, 300):
    feature(f"ref_ret_{k}s", needs=("ref_close",))(lambda g, k=k: _ret(g["ref_close"], k))
    REGISTRY[f"ref_ret_{k}s"]["doc"] = f"海外(Binance)の同じ通貨の直近{k}秒の変化(bps)"

for k in (5, 60):
    feature(f"ref_ofi_{k}s", needs=("ref_close",))(
        lambda g, k=k: _imb(g["ref_buy"], g["ref_vol"] - g["ref_buy"], k))
    REGISTRY[f"ref_ofi_{k}s"]["doc"] = f"海外の直近{k}秒の攻め買い−攻め売りの偏り"

for k in (5, 30, 120):
    feature(f"gap_{k}s", needs=("ref_close",))(lambda g, k=k: _ret(g["ref_close"], k) - _ret(g["mid"], k))
    REGISTRY[f"gap_{k}s"]["doc"] = f"直近{k}秒で海外が動いた分 − 国内が動いた分（国内の出遅れ）"


@feature("basis_dev", needs=("ref_close",))
def basis_dev(g):
    """国内価格 ÷ 海外価格 の、直近1時間平均からのずれ(bps)。為替の影響は1時間平均で吸収"""
    r = np.log(g["mid"] / g["ref_close"])
    return (r - r.rolling(3600, min_periods=600).mean()) * 1e4


# ---------- 海外 BTC（アルトのとき） ----------
for k in (5, 60):
    feature(f"rbtc_ret_{k}s", needs=("rbtc_close",))(lambda g, k=k: _ret(g["rbtc_close"], k))
    REGISTRY[f"rbtc_ret_{k}s"]["doc"] = f"海外BTCの直近{k}秒の変化(bps)（アルトの先行指標候補）"


def compute(g: pd.DataFrame) -> pd.DataFrame:
    out = {}
    for name, spec in REGISTRY.items():
        if all(c in g.columns for c in spec["needs"]):
            out[name] = spec["fn"](g).astype(float)
    return pd.DataFrame(out, index=g.index)
