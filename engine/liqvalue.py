"""清算1件あたりの金額（ドル）を足す。返済額 × 価格。清算の報酬はふつう返済額の 5〜10%（プロトコルごとに違う）。

  python -m engine.liqvalue results/liqmap/<実行時刻>
価格は DefiLlama の無料API（coins.llama.fi、現在値）。桁は各トークンの decimals()。
"""
from __future__ import annotations

import glob
import json
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

from .chain import call

LLAMA = {"ethereum": "ethereum", "optimism": "optimism", "polygon": "polygon", "avalanche": "avax",
         "arbitrum": "arbitrum", "base": "base", "bsc": "bsc", "gnosis": "xdai"}


def word_addr(h: str) -> str:
    return "0x" + h[-40:]


def main() -> None:
    run = Path(sys.argv[1])
    stamp = run.name
    df = pd.concat([pd.read_parquet(f) for f in glob.glob(f"lake/onchain/*/liq_{stamp}.parquet")], ignore_index=True)
    # Compound 型は返済した市場（cToken）の underlying が返済トークン。ETH の市場は underlying() がない
    under, dec = {}, {}
    for (ch, c) in df.loc[df.kind == "comp2", ["chain", "debt"]].drop_duplicates().itertuples(index=False):
        try:
            under[(ch, c)] = word_addr(call(ch, "eth_call", [{"to": c, "data": "0x6f307dc3"}, "latest"]))
        except Exception:
            under[(ch, c)] = "native"
    df["debt_token"] = [under.get((ch, d), d) if k == "comp2" else d for ch, k, d in zip(df.chain, df.kind, df.debt)]
    for (ch, t) in df[["chain", "debt_token"]].drop_duplicates().itertuples(index=False):
        if t == "native":
            dec[(ch, t)] = 18
            continue
        try:
            dec[(ch, t)] = int(call(ch, "eth_call", [{"to": t, "data": "0x313ce567"}, "latest"]), 16)
        except Exception:
            dec[(ch, t)] = None
    keys = sorted({f"{LLAMA[ch]}:{t}" if t != "native" else f"coingecko:{'ethereum' if ch in ('ethereum','optimism','arbitrum','base') else ch}"
                   for ch, t in df[["chain", "debt_token"]].drop_duplicates().itertuples(index=False)})
    price = {}
    for i in range(0, len(keys), 50):
        time.sleep(2)
        url = "https://coins.llama.fi/prices/current/" + ",".join(keys[i:i + 50])
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "mmbot-research/0.1"}), timeout=60) as r:
            price.update({k: v["price"] for k, v in json.loads(r.read())["coins"].items()})

    def usd(row):
        d = dec.get((row.chain, row.debt_token))
        k = f"{LLAMA[row.chain]}:{row.debt_token}" if row.debt_token != "native" else \
            f"coingecko:{'ethereum' if row.chain in ('ethereum','optimism','arbitrum','base') else row.chain}"
        p = price.get(k)
        if d is None or p is None:
            return None
        return int(row.debt_amount_raw) / 10 ** d * p

    df["repay_usd"] = df.apply(usd, axis=1)
    df.to_csv(run / "events_usd.csv", index=False, encoding="utf-8-sig")
    g = df.groupby(["chain", "kind", "contract"]).agg(
        清算数=("tx", "size"), 清算した人=("liquidator", "nunique"), 返済合計usd=("repay_usd", "sum"),
        返済中央値usd=("repay_usd", "median"), 価格なし=("repay_usd", lambda s: int(s.isna().sum()))).reset_index()
    g = g.sort_values("返済合計usd", ascending=False)
    g.to_csv(run / "by_contract_usd.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 250)
    print(g.round(0).to_string(index=False))


if __name__ == "__main__":
    main()
