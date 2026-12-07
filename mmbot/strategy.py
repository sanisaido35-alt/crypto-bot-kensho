"""MMエンジン（ロジック固定）と成績の評価。

heartbeat が触れるのは Params の数値だけ。ロジック自体は書き換えない。
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

from .sim import Segment


@dataclass(frozen=True)
class Params:
    half_spread_bps: float = 3.0   # 仲値から気配までの距離
    skew_bps: float = 0.5          # 持ち高1単位あたり気配をずらす量（持ち高を減らす方向へ）
    max_inv: int = 10              # これ以上は片側の気配を出さない
    vol_widen: float = 0.0         # 直近ボラに比例してスプレッドを広げる係数

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Costs:
    maker_fee_bps: float = 0.0     # マイナスならリベート
    taker_fee_bps: float = 2.0     # 区間の終わりに持ち高を成行で閉じるときに使う
    flatten_slip_bps: float = 1.0


@dataclass
class Result:
    pnl_bps: float          # 純損益（1単位の想定元本に対するbps換算の合計）
    fills: int
    adverse_bps: float      # 約定後10ステップでの平均逆行幅（大きいほど狩られている）
    max_abs_inv: int
    max_dd_bps: float
    score: float

    def to_dict(self) -> dict:
        return {k: round(v, 3) if isinstance(v, float) else v for k, v in self.__dict__.items()}


HORIZON = 10


def run(seg: Segment, p: Params, costs: Costs = Costs(), dd_penalty: float = 0.5, latency: int = 0) -> Result:
    """latency: 何ステップ前の仲値を見て気配を出すか（0 = 遅延なし）。"""
    mid = seg.start_mid
    mids = [mid]
    inv = 0
    cash = 0.0
    fills: list[tuple[int, int, float]] = []  # (step, side +1買い/-1売り, 価格)
    equity_peak = 0.0
    max_dd = 0.0
    max_abs_inv = 0
    recent_abs = [seg.regime.vol_bps] * 20
    bps = mid / 1e4

    for t in range(len(seg)):
        realized_vol = sum(recent_abs) / len(recent_abs) * 1.25
        half = p.half_spread_bps + p.vol_widen * realized_vol
        shift = -p.skew_bps * inv
        d_ask = max(0.1, half - shift)   # 仲値からの距離（ask側）
        d_bid = max(0.1, half + shift)
        quote_ask = inv > -p.max_inv
        quote_bid = inv < p.max_inv
        seen = mids[max(0, len(mids) - 1 - latency)]
        ask = seen * (1 + d_ask / 1e4)
        bid = seen * (1 - d_bid / 1e4)
        # 遅延で気配が古いと、実際の仲値からの距離が変わる
        d_ask = (ask / mid - 1) * 1e4
        d_bid = (1 - bid / mid) * 1e4
        r = seg.ret_bps[t]

        # 素直な注文
        bt, st = seg.buy_tol[t], seg.sell_tol[t]
        if quote_ask and bt is not None and d_ask <= bt:
            inv -= 1; cash += ask; fills.append((t, -1, ask))
        if quote_bid and st is not None and d_bid <= st:
            inv += 1; cash -= bid; fills.append((t, +1, bid))
        # 情報トレーダー（次の動きを知っている）
        if seg.informed[t]:
            if r > 0 and quote_ask and r > d_ask:
                inv -= 1; cash += ask; fills.append((t, -1, ask))
            elif r < 0 and quote_bid and -r > d_bid:
                inv += 1; cash -= bid; fills.append((t, +1, bid))

        mid *= 1 + r / 1e4
        mids.append(mid)
        recent_abs.pop(0); recent_abs.append(abs(r))
        max_abs_inv = max(max_abs_inv, abs(inv))

        equity = cash + inv * mid - len(fills) * costs.maker_fee_bps * bps
        equity_peak = max(equity_peak, equity)
        max_dd = max(max_dd, equity_peak - equity)

    # 区間の終わりに持ち高を閉じる
    fee = len(fills) * costs.maker_fee_bps * bps
    flatten = abs(inv) * (costs.taker_fee_bps + costs.flatten_slip_bps) * bps
    pnl = (cash + inv * mid - fee - flatten) / bps

    adv = []
    for t, side, px in fills:
        m_after = mids[min(t + 1 + HORIZON, len(mids) - 1)]
        adv.append(-side * (m_after - mids[t]) / bps)  # 正 = 約定後に仲値が不利な方向へ動いた
    adverse = sum(adv) / len(adv) if adv else 0.0
    max_dd_bps = max_dd / bps
    return Result(
        pnl_bps=pnl, fills=len(fills), adverse_bps=adverse,
        max_abs_inv=max_abs_inv, max_dd_bps=max_dd_bps,
        score=pnl - dd_penalty * max_dd_bps,
    )
