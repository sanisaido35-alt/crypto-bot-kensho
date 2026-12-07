"""どこに鞘があるかの一覧表（取引所 × 銘柄ごとの「指値側の取り分」）。公開の約定データだけを使う。

  python -m engine.venuemap --days 20261120 20261122

指値側の取り分（bps） = 攻めた側の向き × (約定価格 − h秒後の価格) / 約定価格 × 1e4
  - h秒後の価格 = その時点までの最後の約定価格（11-22 の bitbank で本物の仲値と照合済み、E008）
  - 金額の重みつき平均。t値は 5分ごとのまとまりで計算（F005 の方法）
  - 正味 = 取り分 − 指値の手数料（一般の最下位ランク。公式では未確認）
  - 1日の取り分の総額 = 約定金額 × 正味 の合計。「その場所の指値側全体が1日にいくら取ったか」

選ぶ銘柄: Binance 先物の24時間出来高の順位で決め、同じ銘柄を各取引所で比べる。
保存: lake/trades/<取引所>/<銘柄>/<日付>.parquet（ts ms, price, size, side +1=買いが攻めた）
結果: results/venuemap/<実行時刻>/table.csv と notebook/experiments/auto/VENUEMAP-<実行時刻>.md
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .ingest import LAKE, http
from .scan import stat

HORIZONS = (10, 60, 300)
BLOCK_MS = 300_000
RANKS = (1, 2, 3, 5, 8, 12, 20, 30, 50, 80, 120, 200)
STABLE = {"USDC", "FDUSD", "TUSD", "USDP", "DAI", "BUSD", "USDE", "USD1", "EUR", "PYUSD", "RLUSD"}
# 指値・成行の手数料（bps）。一般の最下位ランク。どれも公式ページでの確認がまだ
FEES = {
    "binance_spot": (10.0, 10.0),
    "binance_um": (2.0, 5.0),
    "bybit_linear": (2.0, 5.5),
    "bitbank": None,  # 銘柄ごと。dataset.FEES を使う
}
PAUSE_S = 1.5  # 取得の間隔（0.5回/秒以下）


def pick_symbols() -> list[tuple[int, str]]:
    b = http("https://fapi.binance.com/fapi/v1/ticker/24hr")
    rows = [r for r in json.loads(b) if r["symbol"].endswith("USDT") and r["symbol"][:-4] not in STABLE]
    rows.sort(key=lambda r: -float(r["quoteVolume"]))
    return [(k, rows[k - 1]["symbol"]) for k in RANKS if k <= len(rows)]


def _save(df: pd.DataFrame, venue: str, sym: str, day: str) -> pd.DataFrame:
    out = LAKE / "trades" / venue / sym / f"{day}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    df = df.sort_values("ts", kind="stable").reset_index(drop=True)
    df.to_parquet(out, index=False)
    return df


def _binance(kind: str, sym: str, day: str) -> pd.DataFrame | None:
    d = f"{day[:4]}-{day[4:6]}-{day[6:]}"
    path = "spot/daily" if kind == "spot" else "futures/um/daily"
    b = http(f"https://data.binance.vision/data/{path}/aggTrades/{sym}/{sym}-aggTrades-{d}.zip")
    if not b:
        return None
    with zipfile.ZipFile(io.BytesIO(b)) as z:  # 中身は CSV として読むだけ
        name = [n for n in z.namelist() if n.endswith(".csv")][0]
        raw = pd.read_csv(z.open(name), header=None, usecols=[1, 2, 5, 6], dtype=str)
    if not raw.iloc[0, 0][0].isdigit():
        raw = raw.iloc[1:]
    t = raw[5].astype("int64")
    t = (t // 1000).where(t > 10**14, t)
    maker_buy = raw[6].str.lower() == "true"  # 買い手が指値 = 売りが攻めた
    return pd.DataFrame({"ts": t, "price": raw[1].astype(float), "size": raw[2].astype(float),
                         "side": np.where(maker_buy, -1, 1)})


def _bybit(sym: str, day: str) -> pd.DataFrame | None:
    d = f"{day[:4]}-{day[4:6]}-{day[6:]}"
    b = http(f"https://public.bybit.com/trading/{sym}/{sym}{d}.csv.gz")
    if not b:
        return None
    raw = pd.read_csv(io.BytesIO(gzip.decompress(b)), usecols=["timestamp", "side", "size", "price"])
    return pd.DataFrame({"ts": (raw["timestamp"] * 1000).round().astype("int64"), "price": raw["price"].astype(float),
                         "size": raw["size"].astype(float), "side": np.where(raw["side"] == "Buy", 1, -1)})


def load(venue: str, sym: str, day: str) -> pd.DataFrame | None:
    p = LAKE / "trades" / venue / sym / f"{day}.parquet"
    if p.exists():
        return pd.read_parquet(p)
    if venue == "bitbank":
        return None
    time.sleep(PAUSE_S)
    if venue == "binance_spot":
        df = _binance("spot", sym, day)
    elif venue == "binance_um":
        df = _binance("um", sym, day)
    else:
        df = _bybit(sym, day)
    return None if df is None or df.empty else _save(df, venue, sym, day)


def tick_of(price: np.ndarray) -> float:
    u = np.unique(price)
    d = np.diff(u)
    d = d[d > 0]
    return float(np.round(d.min(), 12)) if len(d) else np.nan


def measure(df: pd.DataFrame, maker_fee: float, usd_per_unit: float = 1.0) -> dict:
    ts, px, side = df["ts"].to_numpy(), df["price"].to_numpy(), df["side"].to_numpy()
    notional = df["price"].to_numpy() * df["size"].to_numpy() * usd_per_unit
    block = ts // BLOCK_MS
    r = {"約定数": len(df), "金額$M": round(notional.sum() / 1e6, 2),
         "tick_bps": float(f"{tick_of(px) / np.median(px) * 1e4:.3g}"),
         "約定間隔中央値s": round(float(np.median(np.diff(ts))) / 1000, 2) if len(ts) > 1 else np.nan}
    for h in HORIZONS:
        j = np.searchsorted(ts, ts + h * 1000, side="right") - 1
        ok = ts + h * 1000 <= ts[-1]
        fut = px[j]
        gross = side * (px - fut) / px * 1e4
        s = stat(gross, notional, block, ok)
        r[f"取り分{h}s"] = round(s["mean"], 2)
        r[f"t{h}s"] = round(s["t"], 1) if s["t"] == s["t"] else np.nan
        r[f"正味{h}s"] = round(s["mean"] - maker_fee, 2)
        if h == 60:
            r["1日の総額$"] = round(float((notional[ok] * (gross[ok] - maker_fee)).sum() / 1e4))
            r["動きなし率60s"] = round(float((ts[j] <= ts)[ok].mean()), 2)
    return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", nargs="+", required=True, help="UTC の YYYYMMDD")
    a = ap.parse_args()
    from .dataset import FEES as BB_FEES

    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    syms = pick_symbols()
    print("銘柄（Binance 先物の出来高順位）:", ", ".join(f"{k}:{s}" for k, s in syms), flush=True)
    jobs = [(v, s, k) for k, s in syms for v in ("binance_um", "bybit_linear", "binance_spot")]
    usdjpy = {}
    for day in a.days:  # bitbank は円建て。その日の BTC の円/ドルで換算
        bj, bu = load("bitbank", "btc_jpy", day), load("binance_spot", "BTCUSDT", day)
        if bj is not None and bu is not None:
            usdjpy[day] = float(bj["price"].median() / bu["price"].median())
    jobs += [("bitbank", p, 0) for p in ("btc_jpy", "eth_jpy", "xrp_jpy")]

    rows = []
    for venue, sym, rank in jobs:
        for day in a.days:
            try:
                df = load(venue, sym, day)
            except Exception as e:
                print(f"{venue} {sym} {day}: エラー {e!r}"[:200], flush=True)
                continue
            if df is None or len(df) < 100:
                print(f"{venue} {sym} {day}: データなし", flush=True)
                continue
            if venue == "bitbank":
                fee = BB_FEES[("bitbank", sym)]["maker"]
                conv = 1 / usdjpy[day] if day in usdjpy else np.nan
            else:
                fee, conv = FEES[venue][0], 1.0
            r = {"取引所": venue, "銘柄": sym, "順位": rank, "日": day, "指値手数料": fee}
            r.update(measure(df, fee, conv))
            rows.append(r)
            print(f"{venue:13s} {sym:14s} {day} 約定{r['約定数']:>9,} 取り分60s {r['取り分60s']:+6.2f} 正味 {r['正味60s']:+6.2f} (t {r['t60s']})", flush=True)

    out = Path("results") / "venuemap" / run
    out.mkdir(parents=True, exist_ok=True)
    tab = pd.DataFrame(rows)
    tab.to_csv(out / "table.csv", index=False, encoding="utf-8-sig")
    print(f"\n保存: {out / 'table.csv'}")


if __name__ == "__main__":
    main()
