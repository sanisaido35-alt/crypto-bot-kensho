"""3取引所の板と約定履歴を集め続ける（公開API・口座不要・標準ライブラリのみ）。

  python collect.py              # Ctrl+C で止まるまで
  python collect.py --minutes 60 # 60分で止まる

BANされないための作り:
  - 取引所ごとにリクエストは 1秒0.5回まで（GMO は 0.25回）
    bitFlyer の公式上限は 5分500回 = 1.67回/秒 なので、その3分の1以下
  - エラー時は待ち時間を倍々に延ばす（最大10分）。429/403 が3回続いたら1時間休む
  - Retry-After ヘッダが来たらそれに従う

保存先: data/<取引所>/<銘柄>/<日付>_book.jsonl, _trades.jsonl
  book  : 1行 = 1スナップショット（上位20段）
  trades: 1行 = 1約定（重複は除く）
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = {"User-Agent": "mmbot-research/0.1"}
# GMO は 0.5回/秒でも ERR-5003（多すぎ）が10時間で105回出たので半分にした
REQ_PER_SEC = {"bitbank": 0.5, "gmo": 0.25, "bitflyer": 0.5}
DEPTH = 20
DATA = Path("data")


def now_ms() -> int:
    return int(time.time() * 1000)


class ApiError(Exception):
    """HTTP 200 だが中身がエラー（GMO は status!=0 で返してくる）。"""

    def __init__(self, body, rate_limited: bool):
        super().__init__(json.dumps(body, ensure_ascii=False)[:200])
        self.rate_limited = rate_limited


def http_get(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def gmo_get(url: str):
    d = http_get(url)
    if d.get("status") != 0:
        text = json.dumps(d, ensure_ascii=False).lower()
        raise ApiError(d, rate_limited=("5003" in text or "too many" in text))
    return d


def save(exchange: str, symbol: str, kind: str, rows: list[dict]) -> None:
    if not rows:
        return
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    d = DATA / exchange / symbol
    d.mkdir(parents=True, exist_ok=True)
    with (d / f"{day}_{kind}.jsonl").open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def top(levels, depth=DEPTH):
    return [[float(p), float(q)] for p, q in levels[:depth]]


# ---------- 取引所ごとの取得と整形 ----------
# book:   {"t": 受信ms, "bids": [[価格, 数量],...高い順], "asks": [...安い順]}
# trades: {"id": 一意キー, "t": 約定時刻(取引所の表記), "side": "buy"/"sell", "price", "size"}

def bitbank_book(sym):
    d = http_get(f"https://public.bitbank.cc/{sym}/depth")["data"]
    return {"t": now_ms(), "bids": top(d["bids"]), "asks": top(d["asks"])}


def bitbank_trades(sym):
    d = http_get(f"https://public.bitbank.cc/{sym}/transactions")["data"]["transactions"]
    return [{"id": str(x["transaction_id"]), "t": x["executed_at"], "side": x["side"],
             "price": float(x["price"]), "size": float(x["amount"])} for x in d]


def gmo_book(sym):
    d = gmo_get(f"https://api.coin.z.com/public/v1/orderbooks?symbol={sym}")["data"]
    return {"t": now_ms(),
            "bids": top([(x["price"], x["size"]) for x in d["bids"]]),
            "asks": top([(x["price"], x["size"]) for x in d["asks"]])}


def gmo_trades(sym):
    d = gmo_get(f"https://api.coin.z.com/public/v1/trades?symbol={sym}&page=1&count=100")["data"]["list"]
    # GMO は約定IDが無いので 時刻+価格+数量+方向 で重複判定
    return [{"id": f'{x["timestamp"]}|{x["price"]}|{x["size"]}|{x["side"]}', "t": x["timestamp"],
             "side": x["side"].lower(), "price": float(x["price"]), "size": float(x["size"])} for x in d]


def bitflyer_book(sym):
    d = http_get(f"https://api.bitflyer.com/v1/getboard?product_code={sym}")
    return {"t": now_ms(),
            "bids": top([(x["price"], x["size"]) for x in d["bids"]]),
            "asks": top([(x["price"], x["size"]) for x in d["asks"]])}


def bitflyer_trades(sym):
    d = http_get(f"https://api.bitflyer.com/v1/getexecutions?product_code={sym}&count=200")
    return [{"id": str(x["id"]), "t": x["exec_date"], "side": x["side"].lower(),
             "price": float(x["price"]), "size": float(x["size"])} for x in d]


EXCHANGES = {
    "bitbank": (bitbank_book, bitbank_trades, ["xrp_jpy", "eth_jpy", "btc_jpy"]),
    "gmo": (gmo_book, gmo_trades, ["BTC", "XRP"]),
    "bitflyer": (bitflyer_book, bitflyer_trades, ["FX_BTC_JPY"]),
}


class Worker(threading.Thread):
    def __init__(self, name: str, stop_at: float | None, stop_evt: threading.Event):
        super().__init__(daemon=True)
        self.ex = name
        self.book_fn, self.trades_fn, self.symbols = EXCHANGES[name]
        self.stop_at = stop_at
        self.stop_evt = stop_evt
        self.seen: dict[str, set[str]] = {s: set() for s in self.symbols}
        self.stats = {"req": 0, "err": 0, "books": 0, "trades": 0, "gaps": 0}
        self.backoff = 0.0
        self.strikes = 0
        self.last_new = time.time()

    def _sleep(self, sec: float) -> None:
        self.stop_evt.wait(sec)

    def _call(self, fn, sym):
        self._sleep(1 / REQ_PER_SEC[self.ex])  # レート制限: 1リクエストごとに必ず間を空ける
        if self.stop_evt.is_set():
            return None
        self.stats["req"] += 1
        try:
            out = fn(sym)
            self.backoff = 0.0
            self.strikes = 0
            return out
        except (urllib.error.HTTPError, ApiError) as e:
            self.stats["err"] += 1
            limited = e.rate_limited if isinstance(e, ApiError) else e.code in (429, 403)
            code = "API制限" if isinstance(e, ApiError) else f"HTTP {e.code}"
            if isinstance(e, ApiError):
                log(f"[{self.ex}] エラー応答: {e}")
            if limited:
                self.strikes += 1
                ra = e.headers.get("Retry-After") if isinstance(e, urllib.error.HTTPError) else None
                wait = float(ra) if ra and ra.isdigit() else 0
                if self.strikes >= 3:
                    wait = max(wait, 3600)
                    log(f"[{self.ex}] {code} が3回続いたので1時間休みます")
                else:
                    self.backoff = min(600, max(10, self.backoff * 2))
                    wait = max(wait, self.backoff)
                    log(f"[{self.ex}] {code} → {wait:.0f}秒待ちます")
                self._sleep(wait)
            else:
                self._err(code)
        except Exception as e:  # 通信エラー・JSON崩れなど
            self.stats["err"] += 1
            self._err(repr(e)[:120])
        return None

    def _err(self, msg: str) -> None:
        self.backoff = min(600, max(5, self.backoff * 2))
        log(f"[{self.ex}] {msg} → {self.backoff:.0f}秒待ちます")
        self._sleep(self.backoff)

    def run(self) -> None:
        while not self.stop_evt.is_set():
            if self.stop_at and time.time() >= self.stop_at:
                return
            for sym in self.symbols:
                book = self._call(self.book_fn, sym)
                if book:
                    save(self.ex, sym, "book", [book])
                    self.stats["books"] += 1
                trades = self._call(self.trades_fn, sym)
                if trades:
                    seen = self.seen[sym]
                    new = [t for t in trades if t["id"] not in seen]
                    # 取ってきた分が全部新しい = 間に取りこぼしがあった可能性
                    if seen and len(new) == len(trades):
                        self.stats["gaps"] += 1
                    for t in new:
                        t["recv"] = now_ms()
                        seen.add(t["id"])
                    if len(seen) > 20000:  # メモリが膨らまないように
                        self.seen[sym] = {t["id"] for t in trades}
                    save(self.ex, sym, "trades", new)
                    self.stats["trades"] += len(new)
                    if new:
                        self.last_new = time.time()


_lock = threading.Lock()


def log(msg: str) -> None:
    with _lock:
        print(f"{datetime.now():%H:%M:%S} {msg}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=0, help="0 = Ctrl+Cまで")
    ap.add_argument("--only", nargs="*", choices=list(EXCHANGES), help="一部の取引所だけ")
    args = ap.parse_args()

    stop_at = time.time() + args.minutes * 60 if args.minutes else None
    stop_evt = threading.Event()
    workers = [Worker(n, stop_at, stop_evt) for n in (args.only or EXCHANGES)]
    for w in workers:
        w.start()
    log(f"収集開始: {', '.join(w.ex for w in workers)}（回/秒の上限: {REQ_PER_SEC}）")
    try:
        while any(w.is_alive() for w in workers):
            time.sleep(30)
            log(" | ".join(f"{w.ex}: 板{w.stats['books']} 約定{w.stats['trades']} "
                           f"エラー{w.stats['err']} 取りこぼし疑い{w.stats['gaps']} "
                           f"新着なし{time.time() - w.last_new:.0f}秒" for w in workers))
    except KeyboardInterrupt:
        log("止めています…")
        stop_evt.set()
        for w in workers:
            w.join(timeout=15)
    log("終了")


if __name__ == "__main__":
    main()
