"""E020 の早い判定（相談/030 問2）: 過去28日に「生まれた」報酬の候補を、Merkl の配布の記録でさかのぼって数える。

生まれた = その報酬（opportunity）で初めて1日50ドル以上の売れる配布が始まった時。延長は数えない。
候補 = 見張りと同じ: 1日の予算50ドル以上、開始時点で残り3日以上、報酬が売れる（値段あり・ポイントでない・ve で始まらない）。
台帳で数え直せる型（見張りの LEDGER と Morpho 担保・貸し出し）を分けて数える。
使い方: python -m engine.rewardsback [日数=28]"""
import json, os, sys, time, collections
from engine.rewards import get
from engine.rewardswatch import LEDGER

D = "results/rewards/back"
CNT = set(LEDGER) | {"MORPHOCOLLATERAL", "MORPHOSUPPLY"}


def main(days=28):
    os.makedirs(D, exist_ok=True); N = time.time(); t0 = int(N - days * 86400)
    p = D + "/campaigns.json"
    if os.path.exists(p): cs = json.load(open(p, encoding="utf8"))
    else:
        cs = []
        for pg in range(200):
            x = get(f"https://api.merkl.xyz/v4/campaigns?items=100&page={pg}&startTimestamp={t0 - 120 * 86400}")
            cs += x; print(pg, len(x), flush=True)
            if not x: break
        json.dump(cs, open(p, "w", encoding="utf8"))
    def sellable(c):
        r = c.get("rewardToken") or {}
        return bool(r.get("price")) and not r.get("isPoint") and not str(r.get("symbol", "")).lower().startswith("ve")
    # 生まれた = 初めて「1日50ドル以上の売れる配布」が始まった時（12-13。E019 は12-04に1日0ドルのお試しの配布が先にあった）
    first = collections.defaultdict(lambda: 1e18); first_any = collections.defaultdict(lambda: 1e18)
    for c in cs: first_any[c["opportunityId"]] = min(first_any[c["opportunityId"]], int(c["startTimestamp"]))
    for c in cs:
        if sellable(c) and float(c.get("dailyRewards") or 0) >= 50:
            first[c["opportunityId"]] = min(first[c["opportunityId"]], int(c["startTimestamp"]))
    rows = []
    for c in cs:
        s, e = int(c["startTimestamp"]), int(c["endTimestamp"])
        if not (t0 <= s <= N) or s != first[c["opportunityId"]] or s - first_any[c["opportunityId"]] > 7 * 86400: continue  # 見張りと同じ「最初の配布から7日以内」
        r = c.get("rewardToken") or {}
        sell = bool(r.get("price")) and not r.get("isPoint") and not str(r.get("symbol", "")).lower().startswith("ve")
        rows.append({"opp": c["opportunityId"], "type": c.get("type"), "start": s, "days": (e - s) / 86400,
                     "daily": float(c.get("dailyRewards") or 0), "sell": sell, "chain": c.get("computeChainId"), "sym": r.get("symbol")})
    # 同じ報酬の最初の配布が複数あるときは1件にまとめる（予算は足す）
    by = {}
    for r in rows:
        b = by.setdefault(r["opp"], dict(r, daily=0.0, sell=False, days=0))
        b["daily"] += r["daily"] if r["sell"] else 0; b["sell"] |= r["sell"]; b["days"] = max(b["days"], r["days"])
    opps = list(by.values())
    cand = [o for o in opps if o["sell"] and o["daily"] >= 50 and o["days"] >= 3]
    led = [o for o in cand if o["type"] in CNT]
    print("配布の記録", len(cs), "／過去%d日に生まれた報酬" % days, len(opps), "／候補", len(cand), "／うち数え直せる型", len(led))
    wk = collections.Counter(time.strftime("%m-%d週", time.localtime(o["start"] - (time.localtime(o["start"]).tm_wday) * 86400)) for o in led)
    print("数え直せる候補の週ごと", sorted(wk.items()))
    print("型の内訳（候補）", collections.Counter(o["type"] for o in cand).most_common(12))
    for o in sorted(led, key=lambda o: o["start"]):
        print(time.strftime("%m-%d %H:%M", time.localtime(o["start"])), o["opp"], o["type"], "ch%s" % o["chain"], "1日%.0fドル" % o["daily"], "%.1f日" % o["days"], o["sym"])
    json.dump({"opps": opps, "cand": cand, "led": led}, open(D + "/back.json", "w", encoding="utf8"), ensure_ascii=False)


def batches():
    """相談/032 問2: 運営（配布を作ったアドレス）ごと、開始24時間以内を1まとめとして数え直す。"""
    d = json.load(open(D + "/back.json", encoding="utf8")); cs = json.load(open(D + "/campaigns.json", encoding="utf8"))
    led = {o["opp"]: o for o in d["led"]}; who = collections.defaultdict(set)
    for c in cs:
        o = led.get(c["opportunityId"])
        if o and int(c["startTimestamp"]) == o["start"]: who[o["opp"]].add(c["creatorAddress"].lower())
    bs = []  # [運営の集合, 最初の開始, 件数]
    for o in sorted(led.values(), key=lambda o: o["start"]):
        for b in bs:
            if b[0] & who[o["opp"]] and o["start"] - b[1] <= 86400: b[0] |= who[o["opp"]]; b[2] += 1; break
        else: bs.append([set(who[o["opp"]]), o["start"], 1])
    wk = lambda t: time.strftime("%m-%d週", time.localtime(t - time.localtime(t).tm_wday * 86400))
    print("件数", len(led), "／まとめ数", len(bs), "／運営の数", len(set().union(*who.values())))
    print("まとめ数の週ごと", sorted(collections.Counter(wk(b[1]) for b in bs).items()))
    for b in bs: print(time.strftime("%m-%d %H:%M", time.localtime(b[1])), b[2], "件", sorted(x[:6] for x in b[0]))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "batch": batches()
    else: main(int(sys.argv[1]) if len(sys.argv) > 1 else 28)
