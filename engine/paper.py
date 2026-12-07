"""ペーパートレード（仮想売買のみ。取引所には一切注文を出さない）。

  python -m engine.paper                 # Ctrl+C で止まるまで
  python -m engine.paper --minutes 10

同じ時間・同じ市場データの上で、複数の戦略を並べて動かし、成績を比べる。
市場: bitbank ETH/JPY（指値を出す場所）、Binance ETHUSDT（見るだけ）

## 約定の判定（厳しめ）
- 注文は出してから LATENCY_MS たってから板に並んだとみなす
- 並んだ時点で、同じ値段にすでに並んでいた数量を「自分より前」とする（キャンセルで前が減ることは考えない）
- 自分の値段より不利な値段で約定が出た（突き抜けた）→ 約定
- 自分と同じ値段の約定 → まず「自分より前」を減らし、食い尽くした分だけ約定
- 注文の値段を変えたら、並び直し（前にいた数量を取り直す）

## 記録（paper/ 以下、UTC日付ごと）
- fills_<日付>.csv : 約定1件ずつ（時刻、戦略、売買、価格、数量、手数料、約定後の在庫・現金、仲値、海外の偏り、待った時間）
- snap_<日付>.csv  : 60秒ごとの各戦略の在庫・現金・時価評価の損益
- mid_<日付>.csv   : 1秒ごとの仲値と海外の偏り（あとで約定後の値動きを測るため）
- health_<日付>.csv: 受信の遅れ・切断
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import math
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .live import Book, binance_stream, bitbank_stream, now_ms

PAIR, REF = "eth_jpy", "ETHUSDT"
TICK = 1.0                # bitbank ETH/JPY の呼び値（円）
SIZE = 0.01               # 1注文の数量（ETH）
INV_CAP = 0.05            # 在庫の上限（ETH、片側）
MAKER_FEE_BPS = -2.0      # bitbank アルトの maker 手数料（リベート）。E003、公式未確認
LATENCY_MS = 300          # 注文を出してから板に並ぶまで
STALE_MS = 10_000         # これ以上受信がなければ全戦略の注文を引っ込める
# F006 のしきい値（E008 の探す日 2026-10-23〜11-07 の分位点）
OFI_HI, OFI_LO = 0.893, -0.899
OUT = Path("paper")


def day() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d")


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds")


class Csv:
    def __init__(self, kind: str, header: list[str]):
        self.kind, self.header, self.day, self.f, self.w = kind, header, None, None, None

    def row(self, r: list) -> None:
        d = day()
        if d != self.day:
            if self.f:
                self.f.close()
            OUT.mkdir(exist_ok=True)
            p = OUT / f"{self.kind}_{d}.csv"
            new = not p.exists()
            self.f = p.open("a", newline="", encoding="utf-8")
            self.w = csv.writer(self.f)
            if new:
                self.w.writerow(self.header)
            self.day = d
        self.w.writerow(r)
        self.f.flush()


FILLS = Csv("fills", ["ts", "strategy", "side", "price", "size", "fee_jpy", "inventory", "cash", "mid",
                      "ref_ofi_5s", "queue_at_place", "wait_ms", "reason"])
SNAP = Csv("snap", ["ts", "strategy", "inventory", "cash", "mtm_jpy", "mid", "n_fills", "volume_jpy",
                    "bid", "ask"])
MID = Csv("mid", ["ts", "mid", "best_bid", "best_ask", "ref_ofi_5s", "vol_60s_bps"])
HEALTH = Csv("health", ["ts", "event", "detail"])


@dataclass
class Order:
    side: str          # "bid" / "ask"
    price: float
    size: float
    queue: float       # 自分より前にいる数量
    placed_ms: int
    reason: str

    def active_for(self, exec_ms: int, lag_ms: float) -> bool:
        """取引所の約定時刻 exec_ms に、この注文はもう板に並んでいたか。
        手元の時計 = 取引所の時計 + c、片道の遅れ d（送り・受け同じと仮定）、
        観測した受信の遅れ L = d + c とすると、注文が取引所に届くのは取引所の時計で placed + d − c
        = placed + 2d − L。それ以降の約定だけ自分のものと数える。"""
        return exec_ms >= self.placed_ms + 2 * LATENCY_MS - lag_ms


@dataclass
class Strategy:
    name: str
    inventory: float = 0.0
    cash: float = 0.0
    n_fills: int = 0
    volume: float = 0.0
    orders: dict[str, Order] = field(default_factory=dict)

    def desired(self, m: "Market") -> dict[str, tuple[float, str] | None]:
        raise NotImplementedError

    def can_buy(self) -> bool:
        return self.inventory + SIZE <= INV_CAP + 1e-12

    def can_sell(self) -> bool:
        return self.inventory - SIZE >= -INV_CAP - 1e-12


class PlainMM(Strategy):
    """資料の素直なMM（比べる相手）。
    適正価格 = 直近の約定価格。その少し下に買い、少し上に売り。
    荒れたら（直近60秒のボラ）離す。在庫上限で片側を止める。
    ただし最良気配より内側には出さない（スプレッドが1ティックなので、出すと即約定してしまう）"""

    def __init__(self, name: str, base_bps: float, vol_k: float):
        super().__init__(name)
        self.base_bps, self.vol_k = base_bps, vol_k

    def desired(self, m):
        if m.last is None:
            return {"bid": None, "ask": None}
        off = self.base_bps + self.vol_k * m.vol_60s()
        bid = min(m.book.best_bid(), math.floor(m.last * (1 - off / 1e4) / TICK) * TICK)
        ask = max(m.book.best_ask(), math.ceil(m.last * (1 + off / 1e4) / TICK) * TICK)
        return {"bid": (bid, "plain") if self.can_buy() else None,
                "ask": (ask, "plain") if self.can_sell() else None}


class F006(Strategy):
    """F006: 海外で直近5秒の攻め買いが偏っている（上位25%）ときだけ最良の買い気配に並ぶ。
    売りに偏っている（下位25%）ときだけ最良の売り気配に並ぶ。
    在庫を持っているときは、減らす側を常に最良気配に出しておく（指値で決済）"""

    def desired(self, m):
        ofi = m.ref_ofi_5s()
        bb, ba = m.book.best_bid(), m.book.best_ask()
        want = {"bid": None, "ask": None}
        if ofi is not None and ofi >= OFI_HI and self.can_buy():
            want["bid"] = (bb, "signal")
        if ofi is not None and ofi <= OFI_LO and self.can_sell():
            want["ask"] = (ba, "signal")
        if self.inventory > 1e-12 and want["ask"] is None:
            want["ask"] = (ba, "exit")
        if self.inventory < -1e-12 and want["bid"] is None:
            want["bid"] = (bb, "exit")
        return want


class Market:
    def __init__(self):
        self.book = Book()
        self.last: float | None = None
        self.ref_sec: dict[int, list[float]] = {}  # 秒 → [攻め買い量, 攻め売り量]
        self.mids: deque = deque(maxlen=61)         # 1秒ごとの仲値
        self.last_bb_ms = 0
        self.last_ref_ms = 0

    def mid(self) -> float | None:
        bb, ba = self.book.best_bid(), self.book.best_ask()
        return (bb + ba) / 2 if bb and ba else None

    def ref_ofi_5s(self) -> float | None:
        """直近の完了した5秒（今の秒は含めない）の攻め買い−攻め売りの偏り。E008 と同じ作り"""
        s = now_ms() // 1000
        b = sum(self.ref_sec.get(k, [0, 0])[0] for k in range(s - 5, s))
        a = sum(self.ref_sec.get(k, [0, 0])[1] for k in range(s - 5, s))
        return (b - a) / (b + a) if b + a > 0 else None

    def vol_60s(self) -> float:
        xs = list(self.mids)
        if len(xs) < 3:
            return 0.0
        r = [abs(math.log(b / a)) * 1e4 for a, b in zip(xs, xs[1:])]
        return sum(r) / len(r)


class Engine:
    def __init__(self, strategies: list[Strategy], log):
        self.m = Market()
        self.st = strategies
        self.log = log
        self.halted = False
        self.lags: deque = deque(maxlen=200)  # bitbank 約定の受信の遅れ（手元 − 取引所、ms）

    # ---- 注文の出し直し ----
    def requote(self) -> None:
        t = now_ms()
        if not self.m.book.ready or self.m.book.best_bid() is None or self.m.book.best_ask() is None:
            return
        stale = (t - self.m.last_bb_ms > STALE_MS and self.m.last_bb_ms) or (t - self.m.last_ref_ms > STALE_MS and self.m.last_ref_ms)
        if stale and not self.halted:
            self.halted = True
            HEALTH.row([iso(t), "halt", "受信が止まったので全戦略の注文を引っ込めた"])
        if self.halted and not stale:
            self.halted = False
            HEALTH.row([iso(t), "resume", ""])
        for s in self.st:
            want = {"bid": None, "ask": None} if self.halted else s.desired(self.m)
            for side in ("bid", "ask"):
                w, cur = want[side], s.orders.get(side)
                if w is None:
                    s.orders.pop(side, None)
                elif cur is None or cur.price != w[0]:
                    s.orders[side] = Order(side, w[0], SIZE, self.m.book.size_at(side, w[0]), t, w[1])
                else:
                    cur.reason = w[1]

    # ---- 約定の判定 ----
    def on_trades(self, lst: list[dict]) -> None:
        t = now_ms()
        self.m.last_bb_ms = t
        for x in lst:
            self.lags.append(t - int(x["executed_at"]))
        lag = sorted(self.lags)[len(self.lags) // 2] if self.lags else 0
        for x in sorted(lst, key=lambda x: x["executed_at"]):
            px, q, aggr = float(x["price"]), float(x["amount"]), x["side"]
            self.m.last = px
            side = "bid" if aggr == "sell" else "ask"  # 売りが攻めた → 買い指値が当たる
            for s in self.st:
                o = s.orders.get(side)
                if o is None or not o.active_for(int(x["executed_at"]), lag):
                    continue
                through = px < o.price if side == "bid" else px > o.price
                filled = 0.0
                if through:
                    filled = o.size
                elif px == o.price:
                    o.queue -= q
                    if o.queue < 0:
                        filled = min(o.size, -o.queue)
                        o.queue = 0
                if filled <= 0:
                    continue
                sign = 1 if side == "bid" else -1
                fee = o.price * filled * MAKER_FEE_BPS / 1e4
                s.inventory += sign * filled
                s.cash -= sign * o.price * filled + fee
                s.n_fills += 1
                s.volume += o.price * filled
                o.size -= filled
                FILLS.row([iso(t), s.name, "buy" if sign > 0 else "sell", o.price, round(filled, 8), round(fee, 4),
                           round(s.inventory, 8), round(s.cash, 2), self.m.mid(), self._ofi(), round(o.queue, 6),
                           t - o.placed_ms, o.reason])
                if o.size <= 1e-12:
                    s.orders.pop(side, None)
        self.requote()

    def on_book(self) -> None:
        self.m.last_bb_ms = now_ms()
        self.requote()

    def on_ref(self, d: dict) -> None:
        self.m.last_ref_ms = now_ms()
        b = self.m.ref_sec.setdefault(d["t"] // 1000, [0.0, 0.0])
        b[0 if d["buy"] else 1] += d["q"]

    def _ofi(self):
        v = self.m.ref_ofi_5s()
        return None if v is None else round(v, 4)

    def on_event(self, kind: str, d: dict) -> None:
        if kind == "trades":
            self.on_trades(d["list"])
        elif kind == "book":
            self.on_book()
        else:
            self.on_ref(d)

    # ---- 定期処理 ----
    async def ticker(self) -> None:
        n = 0
        while True:
            await asyncio.sleep(1)
            n += 1
            t = now_ms()
            mid = self.m.mid()
            if mid:
                self.m.mids.append(mid)
            for k in [k for k in self.m.ref_sec if k < t // 1000 - 30]:
                del self.m.ref_sec[k]
            MID.row([iso(t), mid, self.m.book.best_bid(), self.m.book.best_ask(), self._ofi(), round(self.m.vol_60s(), 3)])
            self.requote()  # 海外の偏りは時間で変わるので、約定がなくても毎秒見直す
            if n % 60 == 0:
                for s in self.st:
                    mtm = s.cash + s.inventory * (mid or 0)
                    SNAP.row([iso(t), s.name, round(s.inventory, 8), round(s.cash, 2), round(mtm, 2), mid,
                              s.n_fills, round(s.volume), *(s.orders[k].price if k in s.orders else "" for k in ("bid", "ask"))])
                lag = sorted(self.lags)[len(self.lags) // 2] if self.lags else None
                HEALTH.row([iso(t), "alive", f"bitbank最終受信 {t - self.m.last_bb_ms}ms前 / binance {t - self.m.last_ref_ms}ms前 / "
                                             f"板seq {self.m.book.seq} / bitbank約定の受信遅れ中央値 {lag}ms"])
                self.log(" | ".join(f"{s.name}: 在庫{s.inventory:+.2f} 損益{s.cash + s.inventory * (mid or 0):+.0f}円 約定{s.n_fills}" for s in self.st))


def make_strategies() -> list[Strategy]:
    return [
        PlainMM("plain_touch", base_bps=0.0, vol_k=1.0),  # 資料の形。普段は最良気配、荒れたら離れる
        PlainMM("plain_wide", base_bps=2.0, vol_k=1.0),   # 少し離して並ぶ版
        F006("f006"),
    ]


async def main_async(minutes: float) -> None:
    def log(msg):
        print(f"{datetime.now():%m/%d %H:%M:%S} {msg}", flush=True)
        HEALTH.row([iso(now_ms()), "log", msg])

    eng = Engine(make_strategies(), log)
    log(f"ペーパートレード開始: {', '.join(s.name for s in eng.st)}（注文は出さない）")
    tasks = [asyncio.create_task(bitbank_stream(PAIR, eng.m.book, eng.on_event, log)),
             asyncio.create_task(binance_stream(REF, eng.on_event, log)),
             asyncio.create_task(eng.ticker())]
    if minutes:
        await asyncio.sleep(minutes * 60)
        for t in tasks:
            t.cancel()
    else:
        await asyncio.gather(*tasks)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=0)
    a = ap.parse_args()
    try:
        asyncio.run(main_async(a.minutes))
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass


if __name__ == "__main__":
    main()
