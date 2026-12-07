"""疑似マーケット。

1区間（segment）ぶんの「市場の動き」を先に乱数で作って保存しておく。
同じ区間に対して違うパラメータの戦略を何度でも再生できるので、
heartbeat が「もしこの設定だったら」を公平に比べられる。

モデル:
- 仲値は毎ステップ ret_bps だけ動く（ボラは regime で変化）
- 素直な成行注文（uninformed）: 確率 lam で買い／売りが来る。
  それぞれ「何bpsまでなら払う」という我慢幅を持ち、こちらの気配がその内側なら約定
- 情報を持った成行注文（informed）: 確率 lam_inf で来る。次の値動きを知っていて、
  動きがこちらのスプレッドより大きいときだけ、動く方向に約定させてくる（=逆選択）
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass
class Regime:
    vol_bps: float = 2.0       # 1ステップの値動きの標準偏差 (bps)
    lam: float = 0.30          # 素直な買い・売りそれぞれの到着確率 / step
    patience_bps: float = 3.0  # 素直な注文の我慢幅の平均 (bps)
    lam_inf: float = 0.05      # 情報トレーダーの到着確率 / step
    jump_prob: float = 0.01    # 大きく跳ぶ確率
    jump_bps: float = 15.0


@dataclass
class Segment:
    regime: Regime
    start_mid: float
    ret_bps: list[float] = field(default_factory=list)
    buy_tol: list[float | None] = field(default_factory=list)   # None = 来ない
    sell_tol: list[float | None] = field(default_factory=list)
    informed: list[bool] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.ret_bps)


def make_segment(regime: Regime, steps: int, start_mid: float, rng: random.Random) -> Segment:
    seg = Segment(regime=regime, start_mid=start_mid)
    for _ in range(steps):
        r = rng.gauss(0.0, regime.vol_bps)
        if rng.random() < regime.jump_prob:
            r += rng.choice((-1, 1)) * regime.jump_bps
        seg.ret_bps.append(r)
        seg.buy_tol.append(rng.expovariate(1 / regime.patience_bps) if rng.random() < regime.lam else None)
        seg.sell_tol.append(rng.expovariate(1 / regime.patience_bps) if rng.random() < regime.lam else None)
        seg.informed.append(rng.random() < regime.lam_inf)
    return seg


def end_mid(seg: Segment) -> float:
    m = seg.start_mid
    for r in seg.ret_bps:
        m *= 1 + r / 1e4
    return m


def regime_schedule(n: int, rng: random.Random) -> list[Regime]:
    """相場の性格が少しずつ変わる（たまに急変する）スケジュール。"""
    out = []
    reg = Regime()
    for i in range(n):
        reg = Regime(
            vol_bps=min(8.0, max(0.8, reg.vol_bps * rng.lognormvariate(0, 0.15))),
            lam=min(0.6, max(0.1, reg.lam + rng.gauss(0, 0.03))),
            patience_bps=min(8.0, max(1.0, reg.patience_bps * rng.lognormvariate(0, 0.1))),
            lam_inf=min(0.25, max(0.0, reg.lam_inf + rng.gauss(0, 0.01))),
            jump_prob=reg.jump_prob,
            jump_bps=reg.jump_bps,
        )
        if rng.random() < 0.08:  # 急変
            reg.vol_bps = min(8.0, reg.vol_bps * 2.5)
            reg.lam_inf = min(0.25, reg.lam_inf + 0.06)
        out.append(reg)
    return out
