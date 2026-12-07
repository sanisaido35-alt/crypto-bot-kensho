"""集めた板・約定から「MMとして指値で約定したら儲かったか」を銘柄ごとに出す。

  python analyze.py            # 20261122 のデータ
  python analyze.py 20261123

考え方:
  約定1件 = 誰かの成行（攻めた側）と、板に並んでいた指値（MM側）がぶつかったもの。
  MM側の1約定あたりの損益（bps） ≒ 攻めた側の向き × (約定価格 − h秒後の仲値) ÷ 価格 + リベート
    - 約定価格が仲値から離れているほど得（スプレッドを取れた）
    - その後、攻めた側の向きに値段が動くほど損（狩られた）
  これがプラスの場所なら、「普通に板に並んでいるだけ」で平均的には勝てていたことになる。

注意:
  - 板は数秒〜十数秒おきにしか取れていないので、h秒後の仲値はその近くのスナップショットで代用
  - 自分の指値が実際に約定する順番（板の並び順）は考えていない。並びが後ろだと、
    ここで出る数字より悪くなりやすい（大きい成行でまとめて食われたときにだけ約定するため）
  - GMO は同じ約定が買い・売り両方で載っていることがあるので、そういう組は外している
"""
from __future__ import annotations

import bisect
import json
import statistics as st
import sys
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data")
HORIZONS = [15, 60, 300]  # 秒

# maker手数料（bps、マイナス=リベート）。調べた時点の値。公式で要確認
MAKER_FEE = {
    ("bitbank", "xrp_jpy"): -2.0,
    ("bitbank", "eth_jpy"): -2.0,
    ("bitbank", "btc_jpy"): 0.0,
    ("gmo", "BTC"): -1.0,
    ("gmo", "XRP"): -1.0,
    ("bitflyer", "FX_BTC_JPY"): 0.0,
}


def to_ms(t) -> int:
    if isinstance(t, (int, float)):
        return int(t)
    s = t.replace("Z", "")
    dt = datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def load(path: Path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def analyze(ex: str, sym: str, day: str, h_from: float = 0, h_to: float = 24) -> dict | None:
    """h_from, h_to: その日のUTC何時から何時までを使うか。"""
    books = load(DATA / ex / sym / f"{day}_book.jsonl")
    trades = load(DATA / ex / sym / f"{day}_trades.jsonl")
    books = [b for b in books if b["bids"] and b["asks"]
             and h_from <= (b["t"] % 86_400_000) / 3.6e6 < h_to]
    if len(books) < 10 or not trades:
        return None
    for b in books:
        b["bids"].sort(key=lambda x: -x[0]); b["asks"].sort(key=lambda x: x[0])
    bt = [b["t"] for b in books]
    mids = [(b["bids"][0][0] + b["asks"][0][0]) / 2 for b in books]
    spreads = [(b["asks"][0][0] - b["bids"][0][0]) / m * 1e4 for b, m in zip(books, mids)]
    depth_jpy = [(b["bids"][0][0] * b["bids"][0][1] + b["asks"][0][0] * b["asks"][0][1]) / 2 for b in books]
    t0, t1 = bt[0], bt[-1]
    hours = (t1 - t0) / 3.6e6

    # GMO の買い売り両方載っている組を外す
    if ex == "gmo":
        from collections import Counter
        c = Counter((x["t"], x["price"], x["size"]) for x in trades)
        trades = [x for x in trades if c[(x["t"], x["price"], x["size"])] == 1]

    trades = [dict(x, ms=to_ms(x["t"])) for x in trades]
    trades = [x for x in trades if t0 <= x["ms"] <= t1]
    fee = MAKER_FEE.get((ex, sym), 0.0)

    res = {}
    for h in HORIZONS:
        num = den = 0.0
        n = 0
        for x in trades:
            i = bisect.bisect_left(bt, x["ms"] + h * 1000)
            if i >= len(bt):
                continue
            s = 1 if x["side"] == "buy" else -1
            edge = s * (x["price"] - mids[i]) / x["price"] * 1e4 - fee
            w = x["price"] * x["size"]
            num += edge * w; den += w; n += 1
        res[h] = num / den if den else float("nan")

    vol_jpy = sum(x["price"] * x["size"] for x in trades)
    return {
        "name": f"{ex} {sym}",
        "hours": hours,
        "book_gap_s": st.median([(b - a) / 1000 for a, b in zip(bt, bt[1:])]),
        "spread_med": st.median(spreads),
        "spread_p90": pct(spreads, 0.9),
        "depth_med": st.median(depth_jpy),
        "trades_h": len(trades) / hours,
        "vol_h": vol_jpy / hours,
        "fee": fee,
        "edge": res,
    }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("day", nargs="?", default="20261122", help="UTCの日付 YYYYMMDD")
    ap.add_argument("--from-h", type=float, default=0, help="UTC何時から")
    ap.add_argument("--to-h", type=float, default=24, help="UTC何時まで")
    a = ap.parse_args()
    day = a.day
    rows = [r for (ex, sym) in MAKER_FEE if (r := analyze(ex, sym, day, a.from_h, a.to_h))]
    print(f"データ日: {day} UTC {a.from_h:g}時〜{a.to_h:g}時\n")
    print(f"{'銘柄':<20}{'時間':>5}{'板間隔s':>7}{'spread中央':>10}{'spread90%':>10}"
          f"{'最良気配の厚み':>14}{'約定/時':>8}{'出来高/時':>12}")
    for r in rows:
        print(f"{r['name']:<20}{r['hours']:>5.1f}{r['book_gap_s']:>7.0f}{r['spread_med']:>10.2f}"
              f"{r['spread_p90']:>10.2f}{r['depth_med']:>14,.0f}{r['trades_h']:>8.0f}{r['vol_h']:>12,.0f}")
    print("\nMM側の1約定あたり損益（bps、出来高加重、リベート込み）")
    print(f"{'銘柄':<20}{'maker手数料':>10}" + "".join(f"{f'{h}秒後':>10}" for h in HORIZONS))
    for r in rows:
        print(f"{r['name']:<20}{r['fee']:>10.1f}" + "".join(f"{r['edge'][h]:>10.2f}" for h in HORIZONS))


if __name__ == "__main__":
    main()
