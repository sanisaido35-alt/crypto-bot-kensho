"""リアルタイムの公開データ（口座不要・受信のみ。注文は一切出さない）。

bitbank : wss://stream.bitbank.cc（socket.io 4 / Engine.io v4 を手で話す）
          部屋: transactions_<pair>, depth_whole_<pair>, depth_diff_<pair>
          板の組み立ては公式の手順どおり: whole で置き換え → sequenceId より大きい diff だけ順に当てる
Binance : wss://data-stream.binance.vision/ws/<sym>@trade（市場データ専用のドメイン）

どちらも切れたら倍々で待って（最大5分）つなぎ直す。
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable

import websockets


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class Book:
    bids: dict[float, float] = field(default_factory=dict)
    asks: dict[float, float] = field(default_factory=dict)
    seq: int = -1
    ready: bool = False
    updated_ms: int = 0
    pending: list = field(default_factory=list)  # whole が来る前の diff

    def best_bid(self) -> float | None:
        return max(self.bids) if self.bids else None

    def best_ask(self) -> float | None:
        return min(self.asks) if self.asks else None

    def size_at(self, side: str, price: float) -> float:
        return (self.bids if side == "bid" else self.asks).get(price, 0.0)

    def _apply(self, a, b):
        for p, q in a:
            p, q = float(p), float(q)
            if q == 0:
                self.asks.pop(p, None)
            else:
                self.asks[p] = q
        for p, q in b:
            p, q = float(p), float(q)
            if q == 0:
                self.bids.pop(p, None)
            else:
                self.bids[p] = q

    def on_diff(self, d: dict) -> None:
        s = int(d["s"])
        if not self.ready:
            self.pending.append((s, d))
            return
        if s <= self.seq:
            return
        self._apply(d.get("a", []), d.get("b", []))
        self.seq = s
        self.updated_ms = now_ms()

    def on_whole(self, d: dict) -> None:
        self.asks = {float(p): float(q) for p, q in d["asks"]}
        self.bids = {float(p): float(q) for p, q in d["bids"]}
        self.seq = int(d["sequenceId"])
        for s, pd_ in sorted(self.pending, key=lambda x: x[0]):
            if s > self.seq:
                self._apply(pd_.get("a", []), pd_.get("b", []))
                self.seq = s
        self.pending.clear()
        self.ready = True
        self.updated_ms = now_ms()


Handler = Callable[[str, dict], Awaitable[None] | None]


async def _backoff_loop(name: str, run: Callable[[], Awaitable[None]], log) -> None:
    wait = 2.0
    while True:
        t0 = time.time()
        try:
            await run()
            log(f"[{name}] 切断されました")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log(f"[{name}] エラー: {e!r}"[:200])
        if time.time() - t0 > 60:
            wait = 2.0
        log(f"[{name}] {wait:.0f}秒後につなぎ直します")
        await asyncio.sleep(wait)
        wait = min(300.0, wait * 2)


async def bitbank_stream(pair: str, book: Book, on_event: Handler, log) -> None:
    url = "wss://stream.bitbank.cc/socket.io/?EIO=4&transport=websocket"
    rooms = [f"transactions_{pair}", f"depth_diff_{pair}", f"depth_whole_{pair}"]

    async def run():
        async with websockets.connect(url, ping_interval=None, max_size=2**23, open_timeout=20) as ws:
            book.ready = False
            book.pending.clear()
            log(f"[bitbank] 接続 {pair}")
            async for raw in ws:
                if raw.startswith("0"):
                    await ws.send("40")
                elif raw.startswith("40"):
                    for r in rooms:
                        await ws.send("42" + json.dumps(["join-room", r]))
                elif raw == "2":
                    await ws.send("3")  # Engine.io の ping に pong で返す
                elif raw.startswith("42"):
                    ev, body = json.loads(raw[2:])
                    if ev != "message":
                        continue
                    room, msg = body["room_name"], body["message"]
                    if room.startswith("depth_diff"):
                        book.on_diff(msg["data"])
                        r = on_event("book", {})
                    elif room.startswith("depth_whole"):
                        book.on_whole(msg["data"])
                        r = on_event("book", {})
                    elif room.startswith("transactions"):
                        r = on_event("trades", {"list": msg["data"]["transactions"]})
                    else:
                        continue
                    if asyncio.iscoroutine(r):
                        await r

    await _backoff_loop("bitbank", run, log)


async def binance_stream(symbol: str, on_event: Handler, log) -> None:
    url = f"wss://data-stream.binance.vision/ws/{symbol.lower()}@trade"

    async def run():
        async with websockets.connect(url, open_timeout=20, max_size=2**22) as ws:
            log(f"[binance] 接続 {symbol}")
            async for raw in ws:
                m = json.loads(raw)
                if m.get("e") != "trade":
                    continue
                # m=True は買い手が指値側 = 売りが攻めた
                r = on_event("ref_trade", {"t": int(m["T"]), "q": float(m["q"]), "buy": not m["m"], "p": float(m["p"])})
                if asyncio.iscoroutine(r):
                    await r

    await _backoff_loop("binance", run, log)
