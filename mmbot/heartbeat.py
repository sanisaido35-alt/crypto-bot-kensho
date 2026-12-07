"""heartbeat による自己改善ループ。

1回の heartbeat でやること:
  1. 本番（ここではシミュ）の直近区間の成績を記録する
  2. 同じ区間を「前の設定のまま」でも再生して比べる（影の比較）
     → 変更後に2回続けて影に負けたら、前の設定へ自動で戻す
  3. 候補パラメータを作る（変更幅は1回あたり上限つき、値域も固定）
  4. ウォークフォワード: 1つ前の区間で候補を選び、直近の区間（選ぶのに使っていない）で検証
     → 両方で現行より margin 以上良いときだけ採用
  5. キルスイッチ: 累積損益のドローダウンが上限を超えたら発注停止

自己改善の層が触れるのは Params の数値だけ。上限・停止条件はここに固定で、
自分で緩めることはできない。
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, replace
from pathlib import Path

from .strategy import Params, Costs, Result, run
from .sim import Segment

# ---- 固定のガードレール（自己改善の対象外） ----
BOUNDS = {
    "half_spread_bps": (0.5, 20.0),
    "skew_bps": (0.0, 3.0),
    "max_inv": (1, 30),
    "vol_widen": (0.0, 3.0),
}
MAX_STEP = {  # 1回の heartbeat で動かせる最大幅
    "half_spread_bps": 1.5,
    "skew_bps": 0.4,
    "max_inv": 4,
    "vol_widen": 0.4,
}


@dataclass
class Guard:
    kill_dd_bps: float = 3000.0   # 累積ドローダウンがこれを超えたら停止
    adopt_margin_bps: float = 5.0 # 採用に必要な改善幅
    n_candidates: int = 24
    rollback_after: int = 2       # 変更後、影に何回続けて負けたら戻すか


def clip(p: Params) -> Params:
    d = p.to_dict()
    for k, (lo, hi) in BOUNDS.items():
        d[k] = min(hi, max(lo, d[k]))
    d["max_inv"] = int(round(d["max_inv"]))
    return Params(**d)


def perturb(p: Params, rng: random.Random) -> Params:
    d = p.to_dict()
    for k, step in MAX_STEP.items():
        if rng.random() < 0.6:
            d[k] = d[k] + rng.uniform(-step, step)
    return clip(Params(**d))


class Heartbeat:
    def __init__(self, params: Params, costs: Costs, guard: Guard, log_path: Path, seed: int = 0):
        self.params = params
        self.prev_params: Params | None = None
        self.costs = costs
        self.guard = guard
        self.rng = random.Random(seed)
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.write_text("", encoding="utf-8")
        self.cum_pnl = 0.0
        self.peak = 0.0
        self.halted = False
        self.losses_vs_shadow = 0
        self.prev_seg: Segment | None = None
        self.beat_no = 0

    def _log(self, rec: dict) -> None:
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _eval(self, seg: Segment, p: Params) -> Result:
        return run(seg, p, self.costs)

    def beat(self, live_seg: Segment) -> dict:
        """live_seg = 直近で実際に動かした区間。"""
        self.beat_no += 1
        rec: dict = {"beat": self.beat_no, "regime": live_seg.regime.__dict__}

        if self.halted:
            rec["event"] = "halted"
            self._log(rec)
            return rec

        # 1. 本番の成績
        live = self._eval(live_seg, self.params)
        self.cum_pnl += live.pnl_bps
        self.peak = max(self.peak, self.cum_pnl)
        rec["params"] = self.params.to_dict()
        rec["live"] = live.to_dict()
        rec["cum_pnl_bps"] = round(self.cum_pnl, 1)
        events = []

        # 5. キルスイッチ
        if self.peak - self.cum_pnl > self.guard.kill_dd_bps:
            self.halted = True
            events.append("KILL_SWITCH")
            rec["events"] = events
            self._log(rec)
            return rec

        # 2. 影の比較とロールバック
        if self.prev_params is not None:
            shadow = self._eval(live_seg, self.prev_params)
            rec["shadow_prev"] = shadow.to_dict()
            if shadow.score > live.score:
                self.losses_vs_shadow += 1
            else:
                self.losses_vs_shadow = 0
            if self.losses_vs_shadow >= self.guard.rollback_after:
                events.append("ROLLBACK")
                self.params, self.prev_params = self.prev_params, None
                self.losses_vs_shadow = 0

        # 3-4. 候補を作ってウォークフォワードで検証
        if self.prev_seg is not None and "ROLLBACK" not in events:
            train, valid = self.prev_seg, live_seg
            cands = [perturb(self.params, self.rng) for _ in range(self.guard.n_candidates)]
            cur_train = self._eval(train, self.params).score
            scored = sorted(((self._eval(train, c).score, c) for c in cands), key=lambda x: -x[0])
            best_train, best = scored[0]
            cur_valid = self._eval(valid, self.params).score
            best_valid = self._eval(valid, best).score
            rec["tune"] = {
                "best": best.to_dict(),
                "train_gain": round(best_train - cur_train, 1),
                "valid_gain": round(best_valid - cur_valid, 1),
            }
            m = self.guard.adopt_margin_bps
            if best_train - cur_train > m and best_valid - cur_valid > m:
                events.append("ADOPT")
                self.prev_params, self.params = self.params, best
                self.losses_vs_shadow = 0

        self.prev_seg = live_seg
        rec["events"] = events
        self._log(rec)
        return rec
