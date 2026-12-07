"""Hyperliquid の公開約定を口座つきで集める（読むだけ・鍵なし）。

  python -m engine.hlcollect --top 100 --hours 24

WebSocket の trades チャンネル。1約定 = {coin, side, px, sz, time, tid, users:[買い手, 売り手]}。
side は攻めた側（B = 買いが攻めた → 売り手 users[1] が指値側）。2026-11-24 に userFills の crossed で確認済み。
購読の送信は 0.5回/秒。切れたら倍々で待って繋ぎ直す。10分ごとに lake/trades/hyperliquid/<日付>/<時刻>.parquet へ。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import websockets

WS = "wss://api.hyperliquid.xyz/ws"
INFO = "https://api.hyperliquid.xyz/info"
OUT = Path("lake") / "trades" / "hyperliquid"


def top_coins(n: int, dex: str = "", skip: int = 0, min_vol: float = 0) -> list[str]:
    q = {"type": "metaAndAssetCtxs"} | ({"dex": dex} if dex else {})
    r = urllib.request.Request(INFO, json.dumps(q).encode(),
                               {"Content-Type": "application/json", "User-Agent": "mmbot-research/0.1"})
    meta, ctx = json.loads(urllib.request.urlopen(r, timeout=30).read())
    rows = sorted(((float(c["dayNtlVlm"]), a["name"]) for a, c in zip(meta["universe"], ctx)
                   if not a.get("isDelisted")), reverse=True)
    return [name for v, name in rows[skip:skip + n] if v >= min_vol]


class Sink:
    def __init__(self, tag: str = ""):
        self.tag = tag
        self.buf: list[dict] = []
        self.seen: set[tuple] = set()
        self.total = 0

    def add(self, trades: list[dict]) -> None:
        for t in trades:
            k = (t["coin"], t["tid"], t["time"])
            if k in self.seen:
                continue
            self.seen.add(k)
            u = t.get("users") or ["", ""]
            self.buf.append({"coin": t["coin"], "time": int(t["time"]), "side": t["side"], "px": float(t["px"]),
                             "sz": float(t["sz"]), "tid": int(t["tid"]), "buyer": u[0], "seller": u[1],
                             "hash": t.get("hash", "")})

    def flush(self) -> None:
        if not self.buf:
            return
        now = datetime.now(timezone.utc)
        out = OUT / now.strftime("%Y-%m-%d") / f"{self.tag}{now.strftime('%H%M%S')}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(self.buf).to_parquet(out, index=False)
        self.total += len(self.buf)
        print(f"{now:%H:%M:%S} 保存 {len(self.buf):,}件（累計 {self.total:,}）", flush=True)
        self.buf = []
        if len(self.seen) > 2_000_000:
            self.seen = set(list(self.seen)[-500_000:])


async def run(coins: list[str], until: float, sink: Sink) -> None:
    wait, last_flush = 5.0, time.time()
    while time.time() < until:
        try:
            async with websockets.connect(WS, ping_interval=None, max_size=2**24) as ws:
                for c in coins:
                    await ws.send(json.dumps({"method": "subscribe", "subscription": {"type": "trades", "coin": c}}))
                    await asyncio.sleep(2.0)
                print(f"{len(coins)}銘柄を購読", flush=True)
                wait, last_ping = 5.0, time.time()
                while time.time() < until:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=30)
                        m = json.loads(msg)
                        if m.get("channel") == "trades":
                            sink.add(m["data"])
                    except asyncio.TimeoutError:
                        pass
                    if time.time() - last_ping > 50:
                        await ws.send(json.dumps({"method": "ping"}))
                        last_ping = time.time()
                    if time.time() - last_flush > 600:
                        sink.flush()
                        last_flush = time.time()
        except Exception as e:  # noqa: BLE001  切断は繋ぎ直す
            print(f"切断: {e!r} → {wait:.0f}秒待ち", flush=True)
            sink.flush()
            await asyncio.sleep(wait)
            wait = min(600, wait * 2)
    sink.flush()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=100)
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--skip", type=int, default=0, help="本体の上位をこの数だけ飛ばす")
    ap.add_argument("--dexes", nargs="*", default=[], help="HIP-3 の市場（xyz io para など）も足す")
    ap.add_argument("--dex-top", type=int, default=60)
    ap.add_argument("--min-vol", type=float, default=100_000, help="1日の出来高がこれ未満の銘柄は外す")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    coins = top_coins(a.top, skip=a.skip, min_vol=a.min_vol) if a.top else []
    for d in a.dexes:
        time.sleep(2)
        coins += top_coins(a.dex_top, dex=d, min_vol=a.min_vol)
    print("対象:", " ".join(coins), flush=True)
    asyncio.run(run(coins, time.time() + a.hours * 3600, Sink(a.tag)))


if __name__ == "__main__":
    main()
