"""始まったばかりの報酬を、一覧の取り分に頼らずに拾う（相談/018 の道B）。読むだけ。
条件: 1日に配る額50ドル以上、最新の開始から36時間以内、報酬に値段がある（ve・ポイントは落とす）、残り3日以上。
該当したら、チェーンで対象の量と上位の持ち主の割合を数え直す（Ethereum の ERC20 型だけ）。使い方: python -m engine.rewardspaper のあとに python -m engine.rewardsnew
"""
import json, time
from engine import chain as ch
from engine.rewards import get
N = time.time()
ms = json.load(open("results/rewards/merkl.json"))
CH = {1: "ethereum", 8453: "base", 42161: "arbitrum", 10: "optimism", 100: "gnosis", 59144: "linea", 130: "unichain"}
hit = []
for o in ms:
    B = float(o.get("dailyRewards") or 0); s = int(o.get("latestCampaignStart") or 0); e = int(o.get("latestCampaignEnd") or 0)
    if B >= 50 and 0 <= N - s <= 36 * 3600 and e - N >= 3 * 86400: hit.append(o)
print("道Bの候補", len(hit), "/", len(ms))
# 毎週の出し直しで大きく置かれているものは、対象外の住所が無ければ後回し（数え直しの枠を使わない）
hit = sorted(hit, key=lambda o: -float(o["dailyRewards"]) * 300 / (float(o.get("tvl") or 0) + 300))
print("うち一覧で置かれた額が100万ドル未満", sum(float(o.get("tvl") or 0) < 1e6 for o in hit))
for o in [o for o in hit if float(o.get("tvl") or 0) < 1e6][:20]:
    T = float(o.get("tvl") or 0); B = float(o["dailyRewards"])
    d = get("https://api.merkl.xyz/v4/opportunities/" + o["id"] + "/campaigns")
    cs = [c for c in d.get("campaigns", []) if int(c["endTimestamp"]) > N]
    rw = [((c.get("rewardToken") or {}).get("symbol"), (c.get("rewardToken") or {}).get("price"), (c.get("rewardToken") or {}).get("isPoint")) for c in cs]
    sell = [r for r in rw if r[1] and not r[2] and not str(r[0]).lower().startswith("ve")]
    p = (cs[0]["params"] if cs else {}); bl = p.get("blacklist") or []
    print("\n#", round(B), "ドル/日 一覧の置かれた額", round(T), "一覧の300ドル1日", round(B * 300 / (T + 300), 2), o["chain"]["name"], o["type"], o["name"][:70], "開始から", round((N - int(o["latestCampaignStart"])) / 3600, 1), "h", "報酬", rw, "対象外", len(bl), "白名簿", len(p.get("whitelist") or []))
    if not sell: print("  売れる報酬なし → 落とす"); continue
    c = CH.get(o["chainId"]); tt = p.get("targetToken")
    if c and tt and o["type"] == "ERC20LOGPROCESSOR":
        try:
            C = lambda dd: int(ch.call(c, "eth_call", [{"to": tt, "data": dd}, "latest"]), 16)
            sup = C("0x18160ddd"); ex = sum(C("0x70a08231" + a[2:].lower().zfill(64)) for a in bl)
            px = (o.get("tokens") or [{}])[0].get("price") or 0; dec = p.get("decimalsTargetToken") or 18
            el = (sup - ex) / 10 ** dec * px
            print("  チェーンで: 発行", sup / 10 ** dec, "対象外の分", ex / 10 ** dec, "対象のドル", round(el), "→ 300ドル1日", round(B * 300 / (el + 300), 2) if px else "値段なし")
        except Exception as e: print("  数え直し失敗", str(e)[:100])
    else: print("  自動の数え直しは未対応の型", o["type"], o["chainId"])
