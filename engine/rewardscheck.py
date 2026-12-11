"""300ドル置いたら1日いくらか（Merkl の一覧から）。配る額×300/(置かれている額+300)。使い方: python -m engine.rewardscheck"""
import json, time
from engine.rewards import get
ms = json.load(open("results/rewards/merkl.json"))
N = time.time()
L = sorted([(float(o.get("dailyRewards") or 0) * 300 / (float(o.get("tvl") or 0) + 300), o) for o in ms], key=lambda x: -x[0])
print("300ドルで1日5ドル以上", sum(v >= 5 for v, _ in L), "2ドル以上", sum(v >= 2 for v, _ in L), "/", len(L))
for v, o in L[:26]:
    s, e = o.get("latestCampaignStart"), o.get("latestCampaignEnd")
    f = lambda x: time.strftime("%m-%d %H:%M", time.gmtime(int(x))) if x else "-"
    print(round(v, 1), "TVL", round(o["tvl"] or 0), "日額", round(o["dailyRewards"]), o["chain"]["name"], o["type"], o["name"][:55], f(s), "→", f(e), o["id"])
for v, o in L[:9]:
    d = get("https://api.merkl.xyz/v4/opportunities/" + o["id"] + "/campaigns")
    print("\n##", o["name"], o["chain"]["name"], "id", o["identifier"], "tokens", [(t.get("symbol"), t.get("price"), t.get("verified")) for t in o.get("tokens", [])], "tags", o.get("tags"), (o.get("description") or "")[:250].replace("\n", " "))
    for c in [c for c in d.get("campaigns", []) if int(c["endTimestamp"]) > N][:3]:
        t = c.get("rewardToken") or {}; p = c.get("params") or {}
        days = (int(c["endTimestamp"]) - int(c["startTimestamp"])) / 86400
        print("  期間", round(days, 1), "開始から", round((N - int(c["startTimestamp"])) / 86400, 1), "日 報酬", t.get("symbol"), "値段", t.get("price"), "isTest", t.get("isTest"), "isPoint", t.get("isPoint"), "総量", c.get("amount"), t.get("decimals"),
              "白名簿", len(p.get("whitelist") or []), "黒", len(p.get("blacklist") or []), "配り方", json.dumps(p.get("distributionMethodParameters"))[:260], "作った人", (c.get("creator") or {}).get("address") if isinstance(c.get("creator"), dict) else c.get("creatorAddress"), str(p.get("targetToken")), str(p.get("eligibility") or p.get("hooks") or "")[:250])
