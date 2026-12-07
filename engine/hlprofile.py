"""稼いでいる口座のやり方を、公開の記録から読み解く（読むだけ）。

  python -m engine.hlprofile 0xabc... 0xdef... --days 7
  python -m engine.hlprofile --from results/hlwho/<run>/accounts.csv --top 20

1口座あたりの取得（すべて公開の info エンドポイント、0.5回/秒）:
  userFillsByTime（約定の全履歴。1回2000件まで、最近の1万件まで）
  userFees（手数料の段階。指値がリベートかどうか）
  clearinghouseState（資金と持ち高）、frontendOpenOrders（今出している注文）
出力: results/hlprofile/<実行時刻>/profiles.csv（1行1口座）と fills_<口座>.parquet
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

INFO = "https://api.hyperliquid.xyz/info"
_last = 0.0


def info(p: dict):
    global _last
    wait = 5.0
    for _ in range(6):
        dt = time.time() - _last
        if dt < 2.0:
            time.sleep(2.0 - dt)
        _last = time.time()
        r = urllib.request.Request(INFO, json.dumps(p).encode(),
                                   {"Content-Type": "application/json", "User-Agent": "mmbot-research/0.1"})
        try:
            return json.loads(urllib.request.urlopen(r, timeout=60).read())
        except urllib.error.HTTPError as e:
            if e.code not in (422, 429):  # 重い取得が続くと 422 で断られる（2026-11-24）
                raise
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(wait)
        wait = min(600, wait * 2)
    raise RuntimeError("再試行の上限")


def fills(user: str, days: float) -> pd.DataFrame:
    start, end, out = int((time.time() - days * 86400) * 1000), int(time.time() * 1000), []
    while True:
        f = info({"type": "userFillsByTime", "user": user, "startTime": start, "endTime": end})
        if not f:
            break
        out += f
        time.sleep(len(f) / 2000 * 6)  # 返った件数ぶん重みが増えるので、1ページ6秒あける
        if len(f) < 2000 or len(out) >= 20000:  # 2万件で打ち切り（期間は取れた分で計算）
            break
        start = max(x["time"] for x in f) + 1
    if not out:
        return pd.DataFrame()
    df = pd.DataFrame(out).drop_duplicates("tid")
    for c in ("px", "sz", "startPosition", "closedPnl", "fee"):
        df[c] = df[c].astype(float)
    return df.sort_values("time").reset_index(drop=True)


def profile(user: str, days: float, mids: dict) -> tuple[dict, pd.DataFrame]:
    f = fills(user, days)
    fee = info({"type": "userFees", "user": user})
    st = info({"type": "clearinghouseState", "user": user})
    oo = info({"type": "frontendOpenOrders", "user": user})
    r = {"口座": user, "資金$": round(float(st["marginSummary"]["accountValue"])),
         "持ち高$": round(float(st["marginSummary"]["totalNtlPos"])), "持ち銘柄": len(st["assetPositions"]),
         "攻めの手数料": fee.get("userCrossRate"), "指値の手数料": fee.get("userAddRate"),
         "出している注文": len(oo), "注文の銘柄": len({o["coin"] for o in oo}),
         "postonly割合": round(np.mean([o.get("tif") == "Alo" for o in oo]), 2) if oo else np.nan}
    if oo:
        d = [abs(float(o["limitPx"]) / float(mids[o["coin"]]) - 1) * 1e4 for o in oo if o["coin"] in mids]
        r["注文の中値からの距離bps_中央"] = round(float(np.median(d)), 1) if d else np.nan
    if f.empty:
        return r, f
    f["notional"] = f["px"] * f["sz"]
    span_h = max((f["time"].iloc[-1] - f["time"].iloc[0]) / 3.6e6, 1e-9)
    pos = (f["startPosition"].abs() * f["px"])
    vol_per_h = f["notional"].sum() / span_h
    r |= {"取れた期間h": round(span_h, 1), "約定数": len(f), "出来高$": round(f["notional"].sum()),
          "1時間の出来高$": round(vol_per_h), "指値の割合": round((~f["crossed"]).mean(), 3),
          "銘柄数": f["coin"].nunique(),
          "主な銘柄": " ".join(f.groupby("coin")["notional"].sum().nlargest(5).index),
          "確定損益$": round(f["closedPnl"].sum(), 2), "手数料$": round(f["fee"].sum(), 2),
          "確定損益-手数料$": round(f["closedPnl"].sum() - f["fee"].sum(), 2),
          "出来高あたりbps": round((f["closedPnl"].sum() - f["fee"].sum()) / f["notional"].sum() * 1e4, 2),
          # 平均の持ち高 ÷ 片道の回転 ≒ 1回持つ時間のめやす
          "持つ時間の目安分": round(pos.mean() / (vol_per_h / 2) * 60, 1) if vol_per_h else np.nan,
          "注文IDつき割合": round(f["cloid"].notna().mean(), 2) if "cloid" in f else np.nan,
          "TWAP割合": round(f["twapId"].notna().mean(), 2) if "twapId" in f else np.nan,
          "よく動く時間UTC": " ".join(str(h) for h in pd.to_datetime(f["time"], unit="ms").dt.hour
                                    .value_counts().nlargest(3).index)}
    return r, f


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("users", nargs="*")
    ap.add_argument("--from", dest="src")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--days", type=float, default=7)
    a = ap.parse_args()
    users = [u.strip() for u in a.users if u.strip()]  # Windowsの改行コードが混ざると 422 になる
    if a.src:
        acc = pd.read_csv(a.src, index_col=0)
        users += [u for u in acc.index[: a.top] if isinstance(u, str) and u.startswith("0x")]
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    out = Path("results") / "hlprofile" / run
    out.mkdir(parents=True, exist_ok=True)
    mids = {k: float(v) for k, v in info({"type": "allMids"}).items()}
    rows = []
    for i, u in enumerate(users, 1):
        try:
            r, f = profile(u, a.days, mids)
        except Exception as e:  # noqa: BLE001
            print(f"[{i}/{len(users)}] {u} 取得できず: {e!r}", flush=True)
            continue
        rows.append(r)
        if not f.empty:
            f.to_parquet(out / f"fills_{u[:12]}.parquet", index=False)
        pd.DataFrame(rows).to_csv(out / "profiles.csv", index=False, encoding="utf-8-sig")
        print(f"[{i}/{len(users)}] {u[:10]} 約定{r.get('約定数', 0)} 指値{r.get('指値の割合')} "
              f"損益-手数料 {r.get('確定損益-手数料$')}$ 持つ{r.get('持つ時間の目安分')}分", flush=True)
    print(f"保存: {out}")


if __name__ == "__main__":
    main()
