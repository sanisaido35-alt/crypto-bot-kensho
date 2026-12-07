"""清算の競争の一覧表: チェーンごとに清算イベントを総ざらいし、出したコントラクトごとに「清算した人の数」を数える。

  python -m engine.liqmap                    # 既定の時間幅で全チェーン
  python -m engine.liqmap --chains gnosis --hours 72

拾うイベント（型が同じなら、どのフォーク・どのチェーンでも同じ形）:
  Aave 型     LiquidationCall(address indexed collateral, address indexed debt, address indexed user,
                              uint256 debtToCover, uint256 liquidatedCollateralAmount, address liquidator, bool receiveAToken)
  Compound2 型 LiquidateBorrow(address liquidator, address borrower, uint256 repayAmount, address cTokenCollateral, uint256 seizeTokens)

競争が薄い = 清算が起きているのに、清算している人（liquidator）が1〜2人しかいない場所。
liquidator はボットのコントラクトのことが多い（運営者の財布ではない）。
保存: lake/onchain/<chain>/liq_<実行時刻>.parquet、results/liqmap/<実行時刻>/by_contract.csv
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .chain import MAX_RANGE, RpcError, block_number, block_time, get_logs

AAVE = "0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286"
COMP = "0x298637f684da70674f26509b10f07ec2fbc77a335ab1e7d6215a4b2484d8bb52"
# 0.5回/秒・1回100ブロックで回る時間に収まるよう、ブロックの速いチェーンほど短く
HOURS = {"ethereum": 72, "gnosis": 72, "base": 24, "optimism": 24, "polygon": 24,
         "avalanche": 24, "bsc": 6, "arbitrum": 6}


def addr(word: str) -> str:
    return "0x" + word[-40:]


def parse(log: dict, chain: str) -> dict | None:
    """indexed の付け方が違うフォークもあるので、topics[1:] + data を宣言順の値の並びとして読む（indexed が先頭に寄っている前提）。"""
    t, d = log["topics"], log["data"][2:]
    v = [x[2:] for x in t[1:]] + [d[i:i + 64] for i in range(0, len(d), 64)]
    base = {"chain": chain, "block": int(log["blockNumber"], 16), "tx": log["transactionHash"],
            "contract": log["address"].lower()}
    try:
        if t[0] == AAVE:  # collateral, debt, user, debtToCover, liquidatedCollateral, liquidator, receiveAToken
            return base | {"kind": "aave", "collateral": addr(v[0]), "debt": addr(v[1]), "user": addr(v[2]),
                           "liquidator": addr(v[5]), "debt_amount_raw": int(v[3], 16)}
        # liquidator, borrower, repayAmount, cTokenCollateral, seizeTokens
        return base | {"kind": "comp2", "liquidator": addr(v[0]), "user": addr(v[1]), "collateral": addr(v[3]),
                       "debt": log["address"].lower(), "debt_amount_raw": int(v[2], 16)}
    except (IndexError, ValueError):
        return None


def scan_chain(chain: str, hours: float, run: str, log=print) -> pd.DataFrame:
    n = block_number(chain)
    t1, t0 = block_time(chain, n), block_time(chain, n - 2000)
    bt = (t1 - t0) / 2000
    start = max(0, n - int(hours * 3600 / bt))
    log(f"[{chain}] ブロック間隔 {bt:.2f}秒、{n - start:,} ブロック（{hours}時間）、約{(n - start) / MAX_RANGE * 2 / 60:.0f}分")
    logs, _ = get_logs(chain, [AAVE, COMP], start, n, MAX_RANGE, log)
    rows = [parse(x, chain) for x in logs]
    bad = sum(r is None for r in rows)
    if bad:
        log(f"[{chain}] 形の違うイベント {bad}件は飛ばした")
    df = pd.DataFrame([r for r in rows if r])
    if not df.empty:
        df["debt_amount_raw"] = df["debt_amount_raw"].astype(str)
        out = Path("lake") / "onchain" / chain / f"liq_{run}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out, index=False)
    df.attrs.update(hours=hours, start=start, end=n)
    log(f"[{chain}] 清算 {len(df)}件")
    return df


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (chain, kind, c), g in df.groupby(["chain", "kind", "contract"]):
        vc = g["liquidator"].value_counts()
        rows.append({"chain": chain, "型": kind, "コントラクト": c, "清算数": len(g), "清算した人": len(vc),
                     "1位の占有率": round(vc.iloc[0] / len(g), 2), "1位": vc.index[0],
                     "清算された人": g["user"].nunique(), "最後のブロック": g["block"].max()})
    return pd.DataFrame(rows).sort_values(["清算した人", "清算数"], ascending=[True, False])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chains", nargs="+", default=list(HOURS))
    ap.add_argument("--hours", type=float, default=None)
    a = ap.parse_args()
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    outdir = Path("results") / "liqmap" / run
    outdir.mkdir(parents=True, exist_ok=True)
    frames, spans = [], []
    for ch in a.chains:
        h = a.hours or HOURS[ch]
        try:
            df = scan_chain(ch, h, run, lambda m: print(m, flush=True))
        except RpcError as e:
            print(f"[{ch}] 取得できず: {e}", flush=True)
            continue
        spans.append({"chain": ch, "時間": h, "清算数": len(df)})
        if not df.empty:
            frames.append(df)
            summarize(pd.concat(frames)).to_csv(outdir / "by_contract.csv", index=False, encoding="utf-8-sig")
        pd.DataFrame(spans).to_csv(outdir / "chains.csv", index=False, encoding="utf-8-sig")
    if frames:
        s = summarize(pd.concat(frames))
        print("\n" + s.drop(columns=["1位"]).to_string(index=False))
    print(f"\n保存: {outdir}")


if __name__ == "__main__":
    main()
