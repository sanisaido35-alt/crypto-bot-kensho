"""シミュが甘いかどうかを数字で見る。

同じ60区間の相場に対して、スプレッド幅を変えた固定戦略を条件別に流し、
・合計損益 ・勝った区間の割合 ・1約定あたり損益 を並べる。

  python diagnose.py
"""
from __future__ import annotations

import random
from dataclasses import replace

from mmbot.sim import make_segment, regime_schedule, end_mid
from mmbot.strategy import Params, Costs, run

N, STEPS, SEED = 60, 3000, 1


def build(mult_inf: float = 1.0):
    rng = random.Random(SEED)
    segs, mid = [], 100.0
    for reg in regime_schedule(N, rng):
        reg = replace(reg, lam_inf=min(1.0, reg.lam_inf * mult_inf))
        s = make_segment(reg, STEPS, mid, rng)
        mid = end_mid(s)
        segs.append(s)
    return segs


SCENARIOS = [
    ("今のシミュ（手数料0・遅延0）", 1.0, Costs(maker_fee_bps=0.0), 0),
    ("moomooアドバンス相当 手数料0.55bps", 1.0, Costs(maker_fee_bps=0.55, taker_fee_bps=0.55), 0),
    ("moomooベーシック 手数料13.2bps", 1.0, Costs(maker_fee_bps=13.2, taker_fee_bps=13.2), 0),
    ("狩り勢×3", 3.0, Costs(), 0),
    ("遅延5ステップ", 1.0, Costs(), 5),
    ("アドバンス+狩り勢×3+遅延5", 3.0, Costs(maker_fee_bps=0.55, taker_fee_bps=0.55), 5),
]
HALVES = [0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0]


def main() -> None:
    cache = {}
    for name, mi, costs, lat in SCENARIOS:
        segs = cache.setdefault(mi, build(mi))
        print(f"\n■ {name}")
        print(f"  {'片側スプレッド':>12} {'合計損益bps':>12} {'勝ち区間':>8} {'約定数':>8} {'1約定bps':>9} {'逆行bps':>8}")
        for h in HALVES:
            p = Params(half_spread_bps=h)
            rs = [run(s, p, costs, latency=lat) for s in segs]
            tot = sum(r.pnl_bps for r in rs)
            wins = sum(r.pnl_bps > 0 for r in rs)
            fills = sum(r.fills for r in rs)
            adv = sum(r.adverse_bps * r.fills for r in rs) / fills if fills else 0
            per = tot / fills if fills else 0
            print(f"  {h:>12.1f} {tot:>12.0f} {wins:>5}/{N} {fills:>8} {per:>9.2f} {adv:>8.2f}")


if __name__ == "__main__":
    main()
