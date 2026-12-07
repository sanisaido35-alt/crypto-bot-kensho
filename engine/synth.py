"""スキャナーの試運転: 偽物の歪みを仕込んだデータで、見つけられるか・偶然を通さないかを確かめる。

  python -m engine.synth

仕込むもの（planted）:
  A. 国内の仲値は海外の値動きを3秒遅れで8割なぞる → 「国内の出遅れ」系の条件で成行が勝つはず
  B. UTC5時台だけ、攻めてくる相手が素直（情報なし）で、仲値から3bps不利な値段でも成行を出す
     → その時間だけ指値が勝つはず（0.5bpsでは10日分のデータでは検出できなかった。検出力の限界）
     それ以外の時間は、攻めてくる相手が10秒後の値動きを知っている → 指値は負ける
何も仕込まないもの（null）:
  国内と海外は無関係、攻めてくる相手は完全にランダム、約定は仲値ちょうど → 生存は0個のはず
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .dataset import Market
from .scan import scan_market

DAYS = 20
START = pd.Timestamp("2030-01-01", tz="UTC")


def make(planted: bool, seed: int) -> Market:
    rng = np.random.default_rng(seed)
    n = DAYS * 86400
    sec = int(START.timestamp()) + np.arange(n)
    ref_r = rng.normal(0, 3.0, n)  # bps/秒
    ref = 100 * np.exp(np.cumsum(ref_r) / 1e4)
    if planted:
        dom_r = 0.8 * np.roll(ref_r, 3) + rng.normal(0, 1.5, n)
    else:
        dom_r = rng.normal(0, np.sqrt(0.64 * 9 + 2.25), n)
    mid = 100 * np.exp(np.cumsum(dom_r) / 1e4)
    hour = (sec // 3600) % 24

    # 約定: 平均5秒に1件
    k = rng.random(n) < 0.2
    ts_sec = sec[k]
    i = np.nonzero(k)[0]
    fut = np.log(mid[np.minimum(i + 10, n - 1)] / mid[i])
    informed = ~(hour[i] == 5) if planted else np.zeros(len(i), bool)
    side = np.where(informed & (rng.random(len(i)) < 0.7), np.sign(fut), rng.choice([-1, 1], len(i))).astype(int)
    side[side == 0] = 1
    # 5時台の素直な相手は不利な値段（仲値から3bps）でも成行を出してくる
    # null では仲値ちょうどで約定させる（指値側にも成行側にも儲けの源がない）
    half = np.where(hour[i] == 5, 3.0, 0.5) if planted else np.zeros(len(i))
    price = mid[i] * (1 + side * half / 1e4)
    size = rng.exponential(1.0, len(i))
    trades = pd.DataFrame({"ts": ts_sec * 1000, "price": price, "size": size, "side": side, "sec": ts_sec})
    trades["day"] = pd.to_datetime(trades["sec"], unit="s", utc=True).dt.strftime("%Y%m%d")

    g = pd.DataFrame(index=sec)
    notional = price * size
    pos = i
    g["n"] = np.bincount(pos, minlength=n)
    g["buy_jpy"] = np.bincount(pos, weights=notional * (side > 0), minlength=n)
    g["sell_jpy"] = np.bincount(pos, weights=notional * (side < 0), minlength=n)
    g["last"] = mid
    g["mid"] = mid
    g["day"] = pd.to_datetime(g.index, unit="s", utc=True).strftime("%Y%m%d")
    g["ref_close"] = ref
    g["ref_vol"] = rng.exponential(1.0, n)
    g["ref_buy"] = g["ref_vol"] * rng.random(n)
    name = "planted" if planted else "null"
    return Market("synth", name, g, trades, {"maker": 0.0, "taker": 1.0}, 0.5)


def main() -> None:
    for planted, seed in ((True, 1), (False, 2), (False, 3)):
        m = make(planted, seed)
        res = scan_market(m, "synth", persist_ledger=False)
        s = res["summary"]
        c = res["cands"]
        surv = c[c["survived"]] if len(c) else c
        print(f"\n■ {m.symbol}（seed={seed}）: 試した {s['n_tested']} / 候補 {s['n_candidates']} / 生存 {s['n_survived']}  必要t {s['z_threshold']}")
        if len(surv):
            kinds = surv.assign(feat=surv["cond"].str.extract(r"^([a-z_0-9]+)")[0])
            print(kinds.groupby(["feat"]).size().sort_values(ascending=False).head(12).to_string())
            print(surv.sort_values("val_t", ascending=False).head(8)[["cond", "outcome", "disc_mean", "disc_t", "val_mean", "val_t"]].to_string(index=False))


if __name__ == "__main__":
    main()
