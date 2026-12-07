"""シミュ上で heartbeat 自己改善を回して、固定パラメータと比べる。

  python run_sim.py --beats 60 --seed 1
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

from mmbot.sim import make_segment, regime_schedule, end_mid
from mmbot.strategy import Params, Costs, run
from mmbot.heartbeat import Heartbeat, Guard


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--beats", type=int, default=60)
    ap.add_argument("--steps", type=int, default=3000, help="1区間のステップ数")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--maker-fee", type=float, default=0.0, help="bps。マイナスはリベート")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    costs = Costs(maker_fee_bps=args.maker_fee)
    start = Params()
    hb = Heartbeat(start, costs, Guard(), Path("logs/heartbeat.jsonl"), seed=args.seed)

    mid = 100.0
    fixed_cum = 0.0
    print(f"{'beat':>4} {'vol':>5} {'inf':>5} | {'half':>5} {'skew':>5} {'inv':>3} {'vw':>4} |"
          f" {'live':>8} {'fixed':>8} | {'cum':>9} {'fixedcum':>9}  events")
    for i, reg in enumerate(regime_schedule(args.beats, rng)):
        seg = make_segment(reg, args.steps, mid, rng)
        mid = end_mid(seg)
        p = hb.params
        rec = hb.beat(seg)
        fixed = run(seg, start, costs)
        fixed_cum += fixed.pnl_bps
        if "live" not in rec:
            print(f"{i+1:>4} halted")
            continue
        print(f"{i+1:>4} {reg.vol_bps:5.2f} {reg.lam_inf:5.2f} | {p.half_spread_bps:5.2f} {p.skew_bps:5.2f}"
              f" {p.max_inv:>3} {p.vol_widen:4.2f} | {rec['live']['pnl_bps']:8.1f} {fixed.pnl_bps:8.1f} |"
              f" {rec['cum_pnl_bps']:9.1f} {fixed_cum:9.1f}  {' '.join(rec['events'])}")

    print()
    print(f"自己改善あり 累積: {hb.cum_pnl:10.1f} bps")
    print(f"固定パラメータ 累積: {fixed_cum:10.1f} bps")
    print(f"最終パラメータ: {hb.params}")
    print("詳細ログ: logs/heartbeat.jsonl")


if __name__ == "__main__":
    main()
