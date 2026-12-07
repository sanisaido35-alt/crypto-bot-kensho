"""スキャン対象の市場データを1秒刻みにそろえる。

Market:
  grid   : 1秒ごとの表（index = UTC秒）。自市場の仲値の代わり・出来高・参照市場（海外）の値
  trades : 約定1件ずつ（MM側の損益を測るため）
  day    : grid の各行が何日目か（YYYYMMDD）

仲値: 約定履歴しかない日もあるので、「直近の約定価格」で代用する（E008 で本物の板と比較して決めた）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

LAKE = Path("lake")

# 手数料（bps）。maker はマイナスがリベート。notebook/experiments/E003 の値
FEES = {
    ("bitbank", "btc_jpy"): {"maker": 0.0, "taker": 10.0},
    ("bitbank", "xrp_jpy"): {"maker": -2.0, "taker": 12.0},
    ("bitbank", "eth_jpy"): {"maker": -2.0, "taker": 12.0},
    ("bitflyer", "FX_BTC_JPY"): {"maker": 0.0, "taker": 0.0},
}
# 成行で入って出るときに払うスプレッド（bps）。自前収集の板の中央値（E006）
SPREAD = {
    ("bitbank", "btc_jpy"): 0.5, ("bitbank", "xrp_jpy"): 0.07,
    ("bitbank", "eth_jpy"): 0.04, ("bitflyer", "FX_BTC_JPY"): 2.3,
}
# 参照する海外市場
REF = {"btc_jpy": "BTCUSDT", "xrp_jpy": "XRPUSDT", "eth_jpy": "ETHUSDT", "FX_BTC_JPY": "BTCUSDT"}


@dataclass
class Market:
    venue: str
    symbol: str
    grid: pd.DataFrame
    trades: pd.DataFrame
    fees: dict
    spread_bps: float
    notes: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{self.venue}:{self.symbol}"

    @property
    def days(self) -> list[str]:
        return sorted(self.grid["day"].unique())


def available_days(venue: str, symbol: str) -> list[str]:
    return sorted(p.stem for p in (LAKE / "trades" / venue / symbol).glob("*.parquet"))


def _grid_from_trades(tr: pd.DataFrame, days: list[str]) -> pd.DataFrame:
    start = int(pd.Timestamp(days[0], tz="UTC").timestamp())
    end = int(pd.Timestamp(days[-1], tz="UTC").timestamp()) + 86400
    sec = np.arange(start, end, dtype=np.int64)
    g = pd.DataFrame(index=sec)
    s = tr["ts"].to_numpy() // 1000
    notional = tr["price"].to_numpy() * tr["size"].to_numpy()
    buy = tr["side"].to_numpy() > 0
    idx = s - start
    n = len(sec)
    g["n"] = np.bincount(idx, minlength=n)[:n]
    g["buy_jpy"] = np.bincount(idx, weights=notional * buy, minlength=n)[:n]
    g["sell_jpy"] = np.bincount(idx, weights=notional * ~buy, minlength=n)[:n]
    last = tr.groupby(s)["price"].last()
    lb = tr[buy].groupby(s[buy])["price"].last()
    ls = tr[~buy].groupby(s[~buy])["price"].last()
    g["last"] = last.reindex(sec).ffill()
    lbp = lb.reindex(sec).ffill()
    lsp = ls.reindex(sec).ffill()
    # 旧: 買い攻め・売り攻めの直近価格の平均。約定の少ない市場で古い値段を引きずり、
    #     MM側の損益が本物の板より 1.2〜2.1bps 甘く出た（E008）。比較用に残すだけ
    g["mid_proxy_old"] = ((lbp + lsp) / 2).fillna(g["last"])
    # 現: 直近の約定価格。本物の板との差は60秒後で0.4bps以内（bitbank、E008）
    g["mid"] = g["last"]
    g["day"] = pd.to_datetime(g.index, unit="s", utc=True).strftime("%Y%m%d")
    return g


def _attach_ref(g: pd.DataFrame, ref_sym: str, prefix: str) -> list[str]:
    files = sorted((LAKE / "bars1s" / "binance" / ref_sym).glob("*.parquet"))
    if not files:
        return [f"参照 {ref_sym} のデータなし"]
    r = pd.concat([pd.read_parquet(f) for f in files])
    r["sec"] = r["ts"] // 1000
    r = r.set_index("sec").reindex(g.index)
    covered = r["close"].notna().groupby(g["day"]).mean()
    g[f"{prefix}_close"] = r["close"].ffill()
    g[f"{prefix}_vol"] = r["vol"].fillna(0)
    g[f"{prefix}_buy"] = r["buy_vol"].fillna(0)
    missing = [d for d, c in covered.items() if c < 0.5]
    return [f"参照 {ref_sym} が無い日: {', '.join(missing)}"] if missing else []


def load_market(venue: str, symbol: str, days: list[str] | None = None) -> Market:
    days = days or available_days(venue, symbol)
    tr = pd.concat([pd.read_parquet(LAKE / "trades" / venue / symbol / f"{d}.parquet") for d in days])
    tr = tr.sort_values("ts", kind="stable").reset_index(drop=True)
    g = _grid_from_trades(tr, days)
    notes = _attach_ref(g, REF[symbol], "ref")
    if REF[symbol] != "BTCUSDT":
        notes += _attach_ref(g, "BTCUSDT", "rbtc")
    tr["sec"] = tr["ts"] // 1000
    tr["day"] = pd.to_datetime(tr["sec"], unit="s", utc=True).dt.strftime("%Y%m%d")
    return Market(venue, symbol, g, tr, FEES[(venue, symbol)], SPREAD[(venue, symbol)], notes)
