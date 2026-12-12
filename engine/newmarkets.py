"""E022: 新しく生まれた貸し借り市場（Morpho）の最初の72時間の金利を、さかのぼって数える（相談/026 問2）。

使い方:
  python -m engine.newmarkets list     # 全市場を一覧（生まれた時刻つき）→ results/newmkt/all.json
  python -m engine.newmarkets hist     # 過去60日に生まれた対象の市場の 0〜72時間の記録 → hist.jsonl（続きから）
  python -m engine.newmarkets judge    # 300ドルを置いた後の取り分で、線（相談/026）に当てる

取り分（上限）: 借り手が払う総額は増えない前提で、1日 = 金利 × 置かれた額 × 300/(置かれた額+300) / 365。
入るのは生まれてから2時間後。出るのは1日の取り分が3ドルを割った時か72時間後。
出るときに「借りられていない分」が300ドル未満なら、出られなかった市場として数える。
金利は借り手が払う分だけ（supplyApy。報酬トークン分は入れない＝E020 の型）。
公開 API（api.morpho.org、2027-01-31 に廃止予定）を 0.5回/秒以下で読む。"""
import json, os, sys, time, urllib.request, statistics
from .hostgate import wait

H = "api.morpho.org"; URL = "https://" + H + "/graphql"
D = "results/newmkt"
LOAN = {"USDC", "USDT", "USDT0", "DAI", "USDS", "PYUSD", "RLUSD", "GHO", "USDC.E", "USD₮0", "WETH", "ETH", "AUSD", "FRXUSD", "USDE", "USDG"}
MAJOR = {"USDC", "USDT", "USDT0", "USD₮0", "DAI", "USDS", "PYUSD", "RLUSD", "GHO", "USDC.E", "WETH", "ETH"}
LINE = 3.0; CAP = 300.0


def gql(q):
    wait(H)
    req = urllib.request.Request(URL, json.dumps({"query": q}).encode(), {"Content-Type": "application/json", "User-Agent": "research-bot"})
    for i in range(3):
        try:
            r = json.loads(urllib.request.urlopen(req, timeout=60).read())
            if "errors" in r and not r.get("data"): raise RuntimeError(r["errors"][0]["message"])
            return r["data"]
        except Exception as e:
            print("  再試行", e); time.sleep(5); wait(H)
    raise RuntimeError("読めない")


def cmd_list():
    os.makedirs(D, exist_ok=True); out = []; skip = 0
    while True:
        d = gql('{ markets(first: 500, skip: %d) { items { marketId creationTimestamp lltv morphoBlue{chain{id}} '
                'loanAsset{symbol address} collateralAsset{symbol address} state{supplyAssetsUsd borrowAssetsUsd supplyApy} } } }' % skip)
        it = d["markets"]["items"]; out += it; print(skip, len(it))
        if len(it) < 500: break
        skip += 500
    json.dump(out, open(D + "/all.json", "w")); print("市場", len(out))


def targets(days=60):
    a = json.load(open(D + "/all.json")); t0 = time.time() - days * 86400
    return [m for m in a if m["creationTimestamp"] >= t0]


def cmd_hist():
    done = set()
    p = D + "/hist.jsonl"
    if os.path.exists(p): done = {json.loads(l)["id"] for l in open(p)}
    ts = [m for m in targets() if (m["loanAsset"] or {}).get("symbol", "").upper() in LOAN and m["marketId"] not in done]
    print("読む", len(ts))
    f = open(p, "a")
    for i, m in enumerate(ts):
        c = m["creationTimestamp"]; e = min(c + 73 * 3600, int(time.time()))
        o = '(options:{startTimestamp:%d,endTimestamp:%d,interval:HOUR})' % (c, e)
        try:
            d = gql('{ markets(first:1, where:{uniqueKey_in:["%s"], chainId_in:[%d]}){ items{ historicalState{ supplyApy%s{x y} supplyAssetsUsd%s{x y} borrowAssetsUsd%s{x y} } } } }'
                    % (m["marketId"], m["morphoBlue"]["chain"]["id"], o, o, o))
            hs = d["markets"]["items"][0]["historicalState"]
        except Exception as ex:
            hs = {"err": str(ex)}
        f.write(json.dumps({"id": m["marketId"], "m": m, "h": hs}) + "\n"); f.flush()
        if i % 20 == 0: print(i, "/", len(ts))


def series(h, k):
    return {int(p["x"]): (p["y"] or 0) for p in (h.get(k) or [])}


def run(r):
    """1市場を紙で回す。返り値: 取り分の合計, 線の上にいた時間, 出られたか, 読めたか"""
    h = r["h"]; c = r["m"]["creationTimestamp"]
    if "err" in h: return None
    ap, sa, ba = series(h, "supplyApy"), series(h, "supplyAssetsUsd"), series(h, "borrowAssetsUsd")
    xs = sorted(x for x in ap if x >= c + 2 * 3600 - 1800)
    if not xs: return None
    got = 0.0; above = 0; exit_x = None; peak = 0.0
    for x in xs:
        if x > c + 72 * 3600 + 1800: break
        S = sa.get(x, 0); day = ap[x] * S * CAP / (S + CAP) / 365 if S > 0 else 0
        peak = max(peak, day)
        if day >= LINE:
            got += day / 24; above += 1; exit_x = x
        elif above:  # 線を割ったら出る
            exit_x = x; break
    if not above: return {"got": 0, "hours": 0, "stuck": False, "peak": peak}
    S = sa.get(exit_x, 0); B = ba.get(exit_x, 0)
    return {"got": got, "hours": above, "stuck": (S + CAP - B) < CAP, "peak": peak}


def cmd_judge():
    rs = [json.loads(l) for l in open(D + "/hist.jsonl")]
    t30 = time.time() - 30 * 86400
    n60 = len(targets(60)); n60l = len(rs)
    unread = 0; hits = []
    for r in rs:
        o = run(r)
        if o is None: unread += 1; continue
        r["o"] = o
        if o["got"] > 0: hits.append(r)
    h30 = [r for r in hits if r["m"]["creationTimestamp"] >= t30]
    maj = [r for r in h30 if r["m"]["loanAsset"]["symbol"].upper() in MAJOR]
    print("60日に生まれた市場（全部）", n60, "／貸す側が対象", n60l, "／読めない", unread)
    print("30日で線を超えた市場", len(h30), "（主要な安定通貨・ETH だけ", len(maj), "）")
    for grp, name in ((h30, "全部"), (maj, "主要だけ")):
        tot = sum(r["o"]["got"] for r in grp)
        print("--", name, "合計 %.1f ドル" % tot)
        if not grp: continue
        mx = max(r["o"]["got"] for r in grp)
        st = sum(1 for r in grp if r["o"]["stuck"])
        print("   一番大きい市場の割合 %.0f%%  出られない %d/%d  線の上の時間の真ん中 %s 時間"
              % (100 * mx / tot if tot else 0, st, len(grp), statistics.median(r["o"]["hours"] for r in grp)))
        for r in sorted(grp, key=lambda r: -r["o"]["got"])[:15]:
            m = r["m"]
            print("   %8.2f ドル %3d時間 %s ch%d %s/%s 最大1日%.1f" % (r["o"]["got"], r["o"]["hours"], "出られない" if r["o"]["stuck"] else "", m["morphoBlue"]["chain"]["id"],
                  m["collateralAsset"]["symbol"] if m["collateralAsset"] else "-", m["loanAsset"]["symbol"], r["o"]["peak"]))


if __name__ == "__main__":
    {"list": cmd_list, "hist": cmd_hist, "judge": cmd_judge}[sys.argv[1]]()
