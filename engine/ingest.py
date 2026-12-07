"""データレイクへの取り込み（無料データのみ）。

  python -m engine.ingest bitbank --days 30
  python -m engine.ingest binance --days 30
  python -m engine.ingest collected        # 自前で集めた data/ の bitFlyer 約定

置き場所: lake/trades/<venue>/<symbol>/<YYYYMMDD>.parquet   列: ts(ms), price, size, side(+1=買いが攻めた, -1=売り)
         lake/bars1s/binance/<symbol>/<YYYYMMDD>.parquet  Binance は1秒足（攻めた側の買い出来高つき）
日付はすべて UTC。取り込み済みの日は飛ばす。
"""
from __future__ import annotations

import argparse
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

LAKE = Path("lake")
UA = {"User-Agent": "mmbot-research/0.1"}

BITBANK_PAIRS = ["btc_jpy", "xrp_jpy", "eth_jpy"]
BINANCE_SYMBOLS = ["BTCUSDT", "XRPUSDT", "ETHUSDT"]
REQ_INTERVAL = {"bitbank": 2.0, "binance": 1.0}  # 秒。ops/rules.md の 0.5回/秒以下


def days_back(n: int, end: datetime | None = None) -> list[str]:
    end = end or (datetime.now(timezone.utc) - timedelta(days=1))  # 昨日まで（今日は未確定）
    return [(end - timedelta(days=i)).strftime("%Y%m%d") for i in range(n)][::-1]


def http(url: str, tries: int = 4) -> bytes | None:
    wait = 5.0
    for _ in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            print(f"  HTTP {e.code} → {wait:.0f}秒待ち", flush=True)
        except Exception as e:
            print(f"  {e!r} → {wait:.0f}秒待ち", flush=True)
        time.sleep(wait)
        wait = min(600, wait * 2)
    return None


def ingest_bitbank(days: list[str]) -> None:
    for pair in BITBANK_PAIRS:
        for day in days:
            out = LAKE / "trades" / "bitbank" / pair / f"{day}.parquet"
            if out.exists():
                continue
            time.sleep(REQ_INTERVAL["bitbank"])
            b = http(f"https://public.bitbank.cc/{pair}/transactions/{day}")
            if not b:
                print(f"bitbank {pair} {day}: 取得できず", flush=True)
                continue
            tx = json.loads(b)["data"]["transactions"]
            df = pd.DataFrame({
                "ts": [int(t["executed_at"]) for t in tx],
                "price": [float(t["price"]) for t in tx],
                "size": [float(t["amount"]) for t in tx],
                "side": [1 if t["side"] == "buy" else -1 for t in tx],
            }).sort_values("ts", kind="stable")
            out.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(out, index=False)
            print(f"bitbank {pair} {day}: {len(df)}件", flush=True)


def ingest_binance(days: list[str]) -> None:
    """data.binance.vision の現物1秒足。zip はメモリ上で開き、CSV として読むだけ（中のものは実行しない）。"""
    for sym in BINANCE_SYMBOLS:
        for day in days:
            out = LAKE / "bars1s" / "binance" / sym / f"{day}.parquet"
            if out.exists():
                continue
            d = f"{day[:4]}-{day[4:6]}-{day[6:]}"
            time.sleep(REQ_INTERVAL["binance"])
            b = http(f"https://data.binance.vision/data/spot/daily/klines/{sym}/1s/{sym}-1s-{d}.zip")
            if not b:
                print(f"binance {sym} {day}: 取得できず（未公開の可能性）", flush=True)
                continue
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                name = [n for n in z.namelist() if n.endswith(".csv")][0]
                raw = pd.read_csv(z.open(name), header=None)
            if not str(raw.iloc[0, 0]).isdigit():  # ヘッダ付きのファイル
                raw = raw.iloc[1:]
            t = raw[0].astype("int64")
            t = (t // 1000).where(t > 10**14, t)  # 2025年以降はマイクロ秒
            df = pd.DataFrame({
                "ts": t.astype("int64"),
                "open": raw[1].astype(float), "high": raw[2].astype(float),
                "low": raw[3].astype(float), "close": raw[4].astype(float),
                "vol": raw[5].astype(float), "n": raw[8].astype("int64"),
                "buy_vol": raw[9].astype(float),
            })
            out.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(out, index=False)
            print(f"binance {sym} {day}: {len(df)}本", flush=True)


def ingest_collected() -> None:
    """自前収集の bitFlyer 約定を取り込む（bitbank は公式の過去データの方が完全なので使わない）。"""
    base = Path("data") / "bitflyer" / "FX_BTC_JPY"
    rows: dict[str, list] = {}
    for f in sorted(base.glob("*_trades.jsonl")):
        for line in f.open(encoding="utf-8"):
            x = json.loads(line)
            ts = int(datetime.fromisoformat(x["t"].replace("Z", "")).replace(tzinfo=timezone.utc).timestamp() * 1000)
            day = datetime.fromtimestamp(ts / 1000, timezone.utc).strftime("%Y%m%d")
            rows.setdefault(day, []).append((int(x["id"]), ts, x["price"], x["size"], 1 if x["side"] == "buy" else -1))
    for day, r in rows.items():
        df = pd.DataFrame(r, columns=["id", "ts", "price", "size", "side"]).drop_duplicates("id")
        df = df.sort_values(["ts", "id"]).drop(columns="id")
        out = LAKE / "trades" / "bitflyer" / "FX_BTC_JPY" / f"{day}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out, index=False)
        print(f"bitflyer FX_BTC_JPY {day}: {len(df)}件（自前収集。途中に空白あり）")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", choices=["bitbank", "binance", "collected"])
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args()
    if a.source == "bitbank":
        ingest_bitbank(days_back(a.days))
    elif a.source == "binance":
        ingest_binance(days_back(a.days))
    else:
        ingest_collected()


if __name__ == "__main__":
    main()
