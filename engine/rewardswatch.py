"""始まったばかりの報酬を15分ごとに見て、決めた条件で紙の出入りを自動で記録する（相談/020）。読むだけ。何も送らない。
使い方: python -m engine.rewardswatch [回数。省略で 14日分]   状態: results/rewards/watch_state.json  記録: results/rewards/watch.jsonl
条件（測る前に決めた。2026-12-12）:
  候補: 1日に配る額50ドル以上／最新の開始から36時間以内／最初の開始が7日以内（毎週の出し直しを落とす）／残り3日以上／売れる報酬（値段あり、ve・ポイントでない）
  入る: 数え直した300ドルの1日が20ドル以上かつ往復ガスの見積もり4ドル以下、または10〜20ドルかつ2ドル以下。入る時刻は発見＋1時間
  出る: 1日3ドル未満／入って72時間／配布の終わり
  純額 = 報酬の積分 − 往復ガス − 0.35ドル
数え直し（"台帳"）: 持つだけの型（ERC20LOGPROCESSOR）と、預かり証が targetToken の貸し出し供給型（AAVE_SUPPLY / MORPHOVAULT / EULER。相談/022）。
  targetToken の発行数 − 対象外の持ち分 を、一覧の targetToken の値段で掛ける。ほかの型は一覧の額で "一覧" と印を付ける。
  一覧は分母を小さく見せることもある（XLayer の件）ので、"一覧" で入った紙は判定の合計に入れない（相談/022）。判定線は台帳分だけで見る。
上限つきの配り方（MAX_APR / AAVE_NET_APR）は、300ドルの1日を 年率上限×300/365 で頭打ちにする（下げる側だけの補正）。
"""
import json, os, sys, time, urllib.request
from engine.hostgate import wait
from engine import chain as ch
from engine.rewards import get
from engine.ocnewout import info

ST, LOG = "results/rewards/watch_state.json", "results/rewards/watch.jsonl"
CH = {1: "ethereum", 8453: "base", 42161: "arbitrum", 10: "optimism", 100: "gnosis", 59144: "linea", 130: "unichain", 137: "polygon", 56: "bsc", 43114: "avalanche", 146: "sonic", 5000: "mantle", 57073: "ink", 999: "hyperevm", 747474: "katana", 9745: "plasma", 1868: "soneium", 534352: "scroll", 80094: "berachain", 42220: "celo", 143: "monad", 480: "worldchain"}
GAS_L2 = 0.3  # L2 の往復＋受け取りの見積もり（ドル）。Ethereum だけ実際の値段で数える


def log(x):
    with open(LOG, "a", encoding="utf8") as f: f.write(json.dumps(x, ensure_ascii=False) + "\n")


LEDGER = ("ERC20LOGPROCESSOR", "AAVE_SUPPLY", "MORPHOVAULT", "EULER")


def recount(o, p):
    """対象のドルを数え直す。返り値 (ドル, 方法)"""
    c, tt, bl = CH.get(o["chainId"]), p.get("targetToken"), p.get("blacklist") or []
    tk = o.get("tokens") or [{}]
    px = next((t.get("price") for t in tk if tt and str(t.get("address", "")).lower() == tt.lower()), None)
    if px is None and o["type"] == "ERC20LOGPROCESSOR": px = tk[0].get("price")
    if o["type"] in LEDGER and c and tt and px:
        C = lambda d: int(ch.call(c, "eth_call", [{"to": tt, "data": d}, "latest"]), 16)
        dec = p.get("decimalsTargetToken") or 18
        return (C("0x18160ddd") - sum(C("0x70a08231" + a[2:].lower().zfill(64)) for a in bl)) / 10 ** dec * px, "台帳"
    if o["type"] in ("MORPHOCOLLATERAL", "MORPHOSUPPLY") and p.get("market"):
        # Morpho の市場の担保／貸し出しの総額（12-13。XLayer の PT 担保は一覧0、実際は2,240万ドルだった）。
        # 除外の住所は引かない＝分母が大きめ＝率は低めに出る（入る側には倒れない）
        try:
            f = "collateralAssetsUsd" if o["type"] == "MORPHOCOLLATERAL" else "supplyAssetsUsd"
            q = '{ markets(first:1, where:{uniqueKey_in:["%s"], chainId_in:[%d]}){ items{ state{ %s } } } }' % (p["market"].lower(), o["chainId"], f)
            wait("api.morpho.org")
            r = json.loads(urllib.request.urlopen(urllib.request.Request("https://api.morpho.org/graphql", json.dumps({"query": q}).encode(),
                            {"Content-Type": "application/json", "User-Agent": "research-bot"}), timeout=60).read())
            v = r["data"]["markets"]["items"][0]["state"][f]
            if v is not None: return float(v), "台帳"
        except Exception:
            pass
    return float(o.get("tvl") or 0), "一覧"


def apr_cap(p):
    """配り方の上限。返り値 ("なし", None) / ("上限", 小数) / ("不明", 生の値)。単位は小数（0.0475 = 4.75%。一覧の apr 4.75 と突き合わせ済み 12-12）"""
    d = p.get("distributionMethodParameters") or {}
    st = d.get("distributionSettings") or {}
    if d.get("distributionMethod") in ("MAX_APR", "AAVE_NET_APR") or st.get("mode") == "MAX_APR":
        a = st.get("apr") or st.get("targetAPR")
        try: return "上限", float(a)
        except (TypeError, ValueError): return "不明", a
    return "なし", None


def rate_parts(parts, el):
    """配布ごとの率を足す（相談/024）。parts = [(1日に配るドル, 上限 or None)]"""
    return sum(min(b * 300 / (el + 300), a * 300 / 365) if a is not None else b * 300 / (el + 300) for b, a in parts)


def gas_usd(o, eth, gwei):
    return 4.3e6 * gwei * 1e-9 * eth if o["chainId"] == 1 else GAS_L2


def once(S):
    N = time.time()
    ms = []
    for pg in range(30):
        x = get(f"https://api.merkl.xyz/v4/opportunities?status=LIVE&items=100&page={pg}"); ms += x
        if len(x) < 100: break
    by = {o["id"]: o for o in ms}
    S.setdefault("shadow", {}); S.setdefault("apr_max", 0.0); S.setdefault("days", {})
    day = time.strftime("%Y-%m-%d", time.localtime(N)); D = S["days"].setdefault(day, {"新しく見た": 0, "候補": 0, "台帳": 0, "上限つき": 0, "比例": 0, "上限不明": 0, "混在": 0})
    for o in ms:  # 初めて見た時刻（発見の遅れを測る）
        k = o["id"] + ":" + str(o.get("latestCampaignStart"))
        if k not in S["seen"]: D["新しく見た"] += 1; S["seen"][k] = {"first_seen": N, "start": int(o.get("latestCampaignStart") or 0), "earliest": int(o.get("earliestCampaignStart") or 0), "daily": float(o.get("dailyRewards") or 0)}
    eth = float(info({"type": "allMids"})["ETH"]); gwei = int(ch.call("ethereum", "eth_gasPrice", []), 16) / 1e9
    # 候補
    for o in ms:
        B, s, e0, e = float(o.get("dailyRewards") or 0), int(o.get("latestCampaignStart") or 0), int(o.get("earliestCampaignStart") or 0), int(o.get("latestCampaignEnd") or 0)
        k = o["id"] + ":" + str(s)
        if B < 50 or not (0 <= N - s <= 36 * 3600) or N - e0 > 7 * 86400 or e - N < 3 * 86400 or k in S["judged"]: continue
        D["候補"] += 1
        try:
            d = get("https://api.merkl.xyz/v4/opportunities/" + o["id"] + "/campaigns")
            cs = [c for c in d.get("campaigns", []) if int(c["endTimestamp"]) > N]
            sell = [c for c in cs if (c.get("rewardToken") or {}).get("price") and not (c.get("rewardToken") or {}).get("isPoint") and not str((c.get("rewardToken") or {}).get("symbol", "")).lower().startswith("ve")]
            if not sell: S["judged"][k] = {"t": N, "why": "売れる報酬なし"}; log({"t": N, "ev": "落とす", "id": o["id"], "name": o["name"], "why": "売れる報酬なし"}); continue
            val = lambda c: float(c["amount"]) / 10 ** (c["rewardToken"].get("decimals") or 18) * (c["rewardToken"].get("price") or 0)
            vt = max(1e-9, sum(val(c) for c in cs))
            caps = [apr_cap(c["params"]) for c in sell]
            parts = [(B * val(c) / vt, a if kd == "上限" else None) for c, (kd, a) in zip(sell, caps)]
            Bs = sum(b for b, _ in parts)
            for kd, a in caps:
                if kd == "上限": S["apr_max"] = max(S["apr_max"], a)
            D["上限つき" if any(kd == "上限" for kd, _ in caps) else "比例"] += 1
            if len({kd for kd, _ in caps}) > 1: D["混在"] += 1
            el, how = recount(o, sell[0]["params"])
            if how == "台帳": D["台帳"] += 1
            rate = rate_parts(parts, el); g = gas_usd(o, eth, gwei)
            ok = (rate >= 20 and g <= 4) or (10 <= rate < 20 and g <= 2)
            if how == "一覧" and el < 1000: ok = False; how = "一覧が0に近く数え直せない（手で見る）"
            # 相談/034: 競り下げ型・秘密残高の置き場は、分母の数え方が実物と合うと確かめるまで「未確認」に分けて入らない
            # （12-14。ZAMA の件で、早い受け取り手は運営側の住所だけ、受取額は計算の17倍で、数え方が合わなかった）
            if any((c["params"].get("distributionMethodParameters") or {}).get("distributionMethod") == "DUTCH_AUCTION" for c in sell) \
                    or "confidential" in str(o.get("name", "")).lower():
                ok = False; how = "未確認（競り下げ・秘密残高）"
            if any(kd == "不明" for kd, _ in caps):
                ok = False; how = "上限が読めない（入らない）"; D["上限不明"] += 1
                log({"t": N, "ev": "上限不明", "id": o["id"], "raw": [str(a)[:30] for kd, a in caps if kd == "不明"]})
            S["judged"][k] = {"t": N, "rate": rate, "gas": g, "how": how, "enter": ok}
            log({"t": N, "ev": "判定", "id": o["id"], "name": o["name"], "chain": o["chain"]["name"], "type": o["type"], "daily_sell": round(Bs, 1), "elig": round(el), "how": how, "rate": round(rate, 2), "gas": round(g, 2), "enter": ok, "caps": [a for _, a in parts], "delay_h": round((N - s) / 3600, 2), "backlog": S.get("runs", 0) == 0})
            P0 = {"id": o["id"], "name": o["name"], "t_in": N + 3600, "t_found": N, "gas": g, "acc": 0.0, "last": N + 3600, "rate": rate, "parts": parts, "end": e, "params": sell[0]["params"], "open": True, "how": how}
            if ok: S["pos"][k] = P0
            elif "読めない" not in how and "手で見る" not in how and g <= 2 and 3 <= rate < 10:  # 影の紙（相談/024）。判定の合計には入れない
                P0["band"] = "5〜10" if rate >= 5 else "3〜5"; S["shadow"][k] = P0
        except Exception as ex:
            log({"t": N, "ev": "失敗", "id": o["id"], "err": repr(ex)[:150]})
    # 持っている分（と影）を進める
    for k, P in list(S["pos"].items()) + list(S["shadow"].items()):
        if not P["open"] or N < P["t_in"]: continue
        o = by.get(P["id"])
        try:
            el, how = recount(o, P["params"]) if o else (0, "消えた")
            parts = P.get("parts") or [(P["daily_sell"], (lambda c: c[1] if c[0] == "上限" else None)(apr_cap(P["params"])))]
            r = rate_parts(parts, el) if o else 0
            t1 = min(N, P["end"]); P["acc"] += min(P["rate"], r) * max(0, t1 - P["last"]) / 86400; P["last"] = t1; P["rate"] = r  # 間は低い方の率で数える
            why = "率3ドル未満" if r < 3 else "72時間" if N - P["t_in"] >= 72 * 3600 else "配布の終わり" if N >= P["end"] else None
            if why:
                P["open"] = False; P["net"] = P["acc"] - P["gas"] - 0.35; P["why"] = why
                log({"t": N, "ev": "出る" if "band" not in P else "影が出る", "band": P.get("band"), "name": P["name"], "why": why, "acc": round(P["acc"], 2), "net": round(P["net"], 2), "hours": round((N - P["t_in"]) / 3600, 1)})
        except Exception as ex:
            log({"t": N, "ev": "失敗", "id": P["id"], "err": repr(ex)[:150]})
    S["runs"] = S.get("runs", 0) + 1
    json.dump(S, open(ST, "w", encoding="utf8"), ensure_ascii=False)


def report():
    S = json.load(open(ST, encoding="utf8"))
    L = [json.loads(x) for x in open(LOG, encoding="utf8")]
    dl = sorted(x["delay_h"] for x in L if x["ev"] == "判定" and not x.get("backlog"))
    print("判定", len(dl), "発見の遅れの中央値(時間)", dl[len(dl) // 2] if dl else None, "入った", sum(1 for x in L if x["ev"] == "判定" and x["enter"]))
    tot = {"台帳": 0.0, "一覧": 0.0}
    for k, P in S["pos"].items():
        net = P.get("net", P["acc"] - P["gas"] - .35); h = "台帳" if P.get("how") == "台帳" else "一覧"; tot[h] += net
        print(P["name"][:50], h, "開いている" if P["open"] else P["why"], "報酬", round(P["acc"], 2), "純額", round(net, 2))
    print("純額の合計 台帳分（判定に使う）", round(tot["台帳"], 2), "／一覧分（参考）", round(tot["一覧"], 2))
    sh = {}
    for k, P in S.get("shadow", {}).items():
        net = P.get("net", P["acc"] - P["gas"] - .35); sh.setdefault(P["band"], []).append(net)
        print("影", P["band"], P["name"][:45], "開いている" if P["open"] else P["why"], "純額", round(net, 2))
    for b, v in sh.items(): print("影の合計", b, "件数", len(v), "純額", round(sum(v), 2), "中央値", round(sorted(v)[len(v) // 2], 2))
    print("見た上限の最大（小数）", S.get("apr_max"), "／日ごとの分母", S.get("days"))
    import collections
    print("判定の型の内訳", dict(collections.Counter((x["type"], x["how"][:2]) for x in L if x["ev"] == "判定")))
    for x in L[-15:]: print(x)


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]: report(); sys.exit()
    S = json.load(open(ST, encoding="utf8")) if os.path.exists(ST) else {"seen": {}, "judged": {}, "pos": {}}
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 14 * 96
    for i in range(n):
        t = time.time()
        try: once(S)
        except Exception as ex: log({"t": t, "ev": "失敗", "err": repr(ex)[:200]})
        if i < n - 1: time.sleep(max(30, 900 - (time.time() - t)))
