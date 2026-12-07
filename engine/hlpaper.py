"""Hyperliquid の薄い銘柄で、小口MM（種類C、E012）をペーパーで回す。注文は出さない（読むだけ）。

  python -m engine.hlpaper --coins TNSR CFX ... --hours 24

まねしているやり方（E012 で読み解いた種類Cの口座）:
  - 一番良い買い値・売り値に、小さく（既定15ドル）両側に並ぶ
  - 1銘柄の持ち高が上限（既定75ドル）に届いたら、その側は出さない
  - 一番良い値が動いたら並び直す（並び順は最後尾から）
約定の判定（甘くならないように）:
  - 注文が有効になるのは出してから latency 秒後
  - 自分の値段での約定は、自分より前に並んでいた量を食い切ってから自分に当たる
  - 自分の値段より不利な値での約定（突き抜け）が出たら、全部約定
  - 手数料は指値 1.5bps（基本の段階）
損益 = 現金 + 持ち高 × 中値。記録: results/hlpaper/<実行時刻>/fills.csv, summary.csv（10分ごと）
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import websockets

WS = "wss://api.hyperliquid.xyz/ws"


@dataclass
class Quote:
    px: float = 0.0
    sz: float = 0.0          # 残り数量（枚）
    ahead: float = 0.0       # 自分より前の量
    active_at: float = 0.0   # 有効になる時刻


@dataclass
class Book:
    coin: str
    bid: float = 0.0
    ask: float = 0.0
    bid_sz: float = 0.0
    ask_sz: float = 0.0
    pos: float = 0.0
    cash: float = 0.0
    fees: float = 0.0
    n_fills: int = 0
    vol: float = 0.0
    last_px: float = 0.0
    q: dict = field(default_factory=lambda: {"B": Quote(), "A": Quote()})

    def mid(self) -> float:
        return (self.bid + self.ask) / 2 if self.bid and self.ask else 0.0

    def pnl(self) -> float:
        return self.cash + self.pos * self.mid() - self.fees


class Paper:
    def __init__(self, coins, size_usd, cap_usd, latency, fee_bps, out: Path):
        self.b = {c: Book(c) for c in coins}
        self.size, self.cap, self.lat, self.fee = size_usd, cap_usd, latency, fee_bps / 1e4
        self.out = out
        self.fills: list[dict] = []

    def requote(self, bk: Book, now: float) -> None:
        if not bk.bid or not bk.ask:
            return
        for side, px, lvl in (("B", bk.bid, bk.bid_sz), ("A", bk.ask, bk.ask_sz)):
            q = bk.q[side]
            room = self.cap - (bk.pos * bk.mid() if side == "B" else -bk.pos * bk.mid())
            want = min(self.size, max(0.0, room)) / px
            if want * px < 1:  # 上限に届いた側は出さない
                q.sz = 0.0
                continue
            if q.px != px or q.sz <= 0:
                # post-only: 直近の約定値より不利な側（買いなら上）に食い込む値段は出せない
                if bk.last_px and (px > bk.last_px if side == "B" else px < bk.last_px):
                    q.sz = 0.0
                    continue
                bk.q[side] = Quote(px=px, sz=want, ahead=lvl, active_at=now + self.lat)
            else:  # 前の人が取り消したら、前の量は板の量より多くはならない
                q.ahead = min(q.ahead, lvl)

    def on_book(self, coin: str, levels, now: float) -> None:
        bk = self.b[coin]
        if not levels[0] or not levels[1]:
            return
        bk.bid, bk.bid_sz = float(levels[0][0]["px"]), float(levels[0][0]["sz"])
        bk.ask, bk.ask_sz = float(levels[1][0]["px"]), float(levels[1][0]["sz"])
        self.requote(bk, now)

    def on_trade(self, t: dict, now: float) -> None:
        bk = self.b[t["coin"]]
        px, sz = float(t["px"]), float(t["sz"])
        # 攻めが売り（side=A）なら買い指値に当たる
        side = "B" if t["side"] == "A" else "A"
        q = bk.q[side]
        if q.sz <= 0 or now < q.active_at:
            return
        through = px < q.px if side == "B" else px > q.px
        bk.last_px = px
        if px != q.px and not through:
            return
        if through:
            got = q.sz
        else:
            left = sz - q.ahead
            q.ahead = max(0.0, q.ahead - sz)
            if left <= 0:
                return
            got = min(q.sz, left)
        q.sz -= got
        sgn = 1 if side == "B" else -1
        bk.pos += sgn * got
        bk.cash -= sgn * got * q.px
        bk.fees += got * q.px * self.fee
        bk.n_fills += 1
        bk.vol += got * q.px
        self.fills.append({"time": t["time"], "coin": bk.coin, "side": side, "px": q.px, "sz": got,
                           "through": through, "pos_after": bk.pos, "mid": bk.mid()})
        # 約定したあとは、新しい板が届くまで出し直さない。
        # 古い板の値で出し直すと、もう値が飛んだ後の値段で何度も約定してしまう（2026-11-25 BIGTIME で発覚）。
        # 実際の post-only 注文なら、反対側に食い込む値段は取引所に断られる

    def snapshot(self) -> None:
        now = datetime.now(timezone.utc)
        rows = [{"utc": now.isoformat(timespec="seconds"), "coin": c, "pnl$": round(bk.pnl(), 4),
                 "fees$": round(bk.fees, 4), "fills": bk.n_fills, "vol$": round(bk.vol, 2),
                 "pos$": round(bk.pos * bk.mid(), 2)} for c, bk in self.b.items()]
        df = pd.DataFrame(rows)
        f = self.out / "summary.csv"
        df.to_csv(f, mode="a", header=not f.exists(), index=False, encoding="utf-8-sig")
        if self.fills:
            ff = self.out / "fills.csv"
            pd.DataFrame(self.fills).to_csv(ff, mode="a", header=not ff.exists(), index=False)
            self.fills = []
        tot = df["pnl$"].sum()
        print(f"{now:%H:%M} 合計 {tot:+.2f}$  約定 {df.fills.sum()}  出来高 {df['vol$'].sum():,.0f}$", flush=True)


async def run(p: Paper, until: float) -> None:
    wait, last_snap = 5.0, time.time()
    while time.time() < until:
        try:
            async with websockets.connect(WS, ping_interval=None, max_size=2**24) as ws:
                for c in p.b:
                    for typ in ("l2Book", "trades"):
                        await ws.send(json.dumps({"method": "subscribe", "subscription": {"type": typ, "coin": c}}))
                        await asyncio.sleep(1.0)
                for bk in p.b.values():  # 繋ぎ直したら並び順は最後尾から
                    bk.q = {"B": Quote(), "A": Quote()}
                print(f"{len(p.b)}銘柄を購読", flush=True)
                wait, last_ping = 5.0, time.time()
                while time.time() < until:
                    try:
                        m = json.loads(await asyncio.wait_for(ws.recv(), timeout=30))
                        now = time.time()
                        ch = m.get("channel")
                        if ch == "l2Book":
                            p.on_book(m["data"]["coin"], m["data"]["levels"], now)
                        elif ch == "trades":
                            for t in m["data"]:
                                if t["time"] / 1000 >= now - 5:  # 購読直後の過去分は使わない
                                    p.on_trade(t, now)
                    except asyncio.TimeoutError:
                        pass
                    if time.time() - last_ping > 50:
                        await ws.send(json.dumps({"method": "ping"}))
                        last_ping = time.time()
                    if time.time() - last_snap > 600:
                        p.snapshot()
                        last_snap = time.time()
        except Exception as e:  # noqa: BLE001
            print(f"切断: {e!r} → {wait:.0f}秒待ち", flush=True)
            await asyncio.sleep(wait)
            wait = min(600, wait * 2)
    p.snapshot()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coins", nargs="+", required=True)
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--size", type=float, default=15)
    ap.add_argument("--cap", type=float, default=75)
    ap.add_argument("--latency", type=float, default=0.3)
    ap.add_argument("--fee-bps", type=float, default=1.5)
    a = ap.parse_args()
    out = Path("results") / "hlpaper" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    out.mkdir(parents=True, exist_ok=True)
    (out / "params.json").write_text(json.dumps(vars(a), ensure_ascii=False))
    asyncio.run(run(Paper(a.coins, a.size, a.cap, a.latency, a.fee_bps, out), time.time() + a.hours * 3600))


if __name__ == "__main__":
    main()
