"""Across の公開インデックスから、届け先・出し元の組ごとに新しい預け入れ（最大2000件）を集める（相談/040 問1）。
独占期間が切れたあとに独占者以外が運んだ件の、遅れ・差額・運び手の偏りを見る。
  python -m engine.acrossx collect      # results/across/<origin>_<dest>.json
  python -m engine.acrossx report
インデックスは skip が千数百件で打ち切られるので、組ごとに新しい分だけを取り、組ごとの期間で1日あたりに直す。
"""
import glob, json, os, statistics as st, sys, urllib.request
from collections import Counter
from datetime import datetime
from . import hostgate

API = "https://indexer.api.across.to/deposits"
OUT = "results/across"


def get(q):
    hostgate.wait("indexer.api.across.to", 2.0)
    req = urllib.request.Request(API + "?" + q, headers={"User-Agent": "research/0.1"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def collect():
    os.makedirs(OUT, exist_ok=True)
    chains = Counter()
    for d in get("limit=1000"):
        chains[d["originChainId"]] += 1; chains[d["destinationChainId"]] += 1
    ids = sorted(chains)
    print("chains", ids, flush=True)
    for o in ids:
        for t in ids:
            if o == t or os.path.exists(f"{OUT}/{o}_{t}.json"):
                continue
            rows = []
            for skip in (0, 1000):
                try:
                    page = get(f"limit=1000&skip={skip}&originChainId={o}&destinationChainId={t}")
                except Exception as ex:
                    print("err", o, t, str(ex)[:60], flush=True); page = []
                rows += page
                if len(page) < 1000:
                    break
            json.dump(rows, open(f"{OUT}/{o}_{t}.json", "w"))
            print(o, t, len(rows), flush=True)


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else None


def usd(r):
    p = float(r.get("outputPriceUsd") or 0)
    if p <= 0:
        return None
    if 0.9 < p < 1.1:
        d = 18 if r["destinationChainId"] == 56 else 6
    elif 1000 < p < 10000:
        d = 18
    elif p > 10000:
        d = 8
    else:
        return None
    return int(r["outputAmount"]) / 10 ** d * p


def report():
    per_day, delays, relayers, n_q, n_zero, n_exp, n_all = 0.0, [], Counter(), 0, 0, 0, 0
    routes = []
    for p in glob.glob(f"{OUT}/*.json"):
        rows = json.load(open(p))
        if len(rows) < 2:
            continue
        t = [ts(r["depositBlockTimestamp"]) for r in rows if r.get("depositBlockTimestamp")]
        span = max((max(t) - min(t)) / 86400, 1 / 24)
        take = 0.0
        for r in rows:
            n_all += 1
            if r["status"] == "expired":
                n_exp += 1
            if r["status"] != "filled" or not r.get("fillBlockTimestamp"):
                continue
            out_usd = usd(r)
            # 入口と出口が同じ種類（価格がほぼ同じ）の件だけ。届ける額が300ドルを超える件は、元手で立て替えられないので数えない
            if out_usd is None or out_usd > 300 or abs(float(r.get("inputPriceUsd") or 0) - float(r.get("outputPriceUsd") or 0)) > 0.01 * float(r.get("outputPriceUsd") or 1):
                continue
            fee = float(r.get("bridgeFeeUsd") or 0); gas = float(r.get("fillGasFeeUsd") or 0)
            ex = (r.get("exclusiveRelayer") or "0x0").lower()
            zero = set(ex.replace("0x", "")) <= {"0"}
            dl = ts(r.get("exclusivityDeadline")); ft = ts(r["fillBlockTimestamp"])
            if zero:
                n_zero += 1
                continue
            if r["relayer"].lower() == ex or dl is None or ft <= dl:
                continue
            n_q += 1
            delays.append(ft - dl); relayers[r["relayer"].lower()] += 1
            take += max(fee - gas, 0)
        routes.append((p, len(rows), round(span, 2), round(take / span, 2)))
        per_day += take / span
    print("全件", n_all, "期限切れ", n_exp, "独占者なしで運ばれた", n_zero, "独占切れのあと独占者以外が運んだ", n_q)
    if delays:
        print("遅れ中央値(分)", round(st.median(delays) / 60, 2), "上位1者の割合", round(relayers.most_common(1)[0][1] / n_q, 2))
    print("取り分の上限(差額-ガス) 1日", round(per_day, 2))
    for r in sorted(routes, key=lambda x: -x[3])[:10]:
        print(r)


if __name__ == "__main__":
    collect() if sys.argv[1] == "collect" else report()
