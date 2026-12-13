"""相談/032 問1: 過去28日に生まれた報酬21件を「上限のふるい」としてさかのぼって回す（読むだけ。何も送らない）。

後から見た数字なので実物より必ず良く出る。届かなければ強い結論、届いても E020 が通ったことにはしない。
- 分母: 過去のブロックで「発行量 − 対象外の住所の残高」（Morpho は API の過去の値）。値段は当時の値段（DefiLlama の過去値）
- 入る: 生まれて1時間後の率に見張りと同じ線（20ドル以上でガス4ドル以下、10〜20ドルはガス2ドル以下）
- 出る: 率3ドル未満／72時間／配布の終わり。間は低い方の率で数える。費用はガス＋出入りの損0.35ドル
- 重なり: 率の高い順に300ドルを割り当て、持つ時間が重なる件は0
使い方: python -m engine.rewardsbt check（E019 で再現の確かめ） / run（21件）
"""
import json, sys, time, urllib.request
from engine import chain as ch
from engine.rewards import get
from engine.hostgate import wait
from engine.rewardswatch import CH, apr_cap

D = "results/rewards/back"
CH = {**CH, 196: "xlayer", 1672: "pharos"}
LL = {1: "ethereum", 8453: "base", 143: "monad", 480: "wc", 196: "xlayer", 1672: "pharos", 100: "xdai", 42161: "arbitrum"}
W = lambda a: a[2:].lower().zfill(64)
HRS = [1, 2, 3, 4, 6, 8, 12, 18, 24, 36, 48, 60, 72]
_head = {}


def blk_at(c, ts):
    """その時刻の直前のブロック番号（だいたい。1分以内）"""
    if c not in _head:
        b1 = ch.block_number(c); t1 = ch.block_time(c, b1); b0 = max(1, b1 - 20000); t0 = ch.block_time(c, b0)
        _head[c] = (b1, t1, (t1 - t0) / (b1 - b0))
    b1, t1, bt = _head[c]
    b = int(b1 - (t1 - ts) / bt)
    for _ in range(8):
        t = ch.block_time(c, b)
        if abs(t - ts) <= 60: return b
        b = max(1, int(b - (t - ts) / bt))
    return b


def price(chainid, addr, ts):
    k = f"{LL.get(chainid, '?')}:{addr.lower()}"
    try:
        r = get(f"https://coins.llama.fi/prices/historical/{int(ts)}/{k}?searchWidth=6h")["coins"].get(k)
        return r and r.get("price")
    except Exception: return None


def morpho_hist(mkt, cid, f, t0, t1):
    q = '{ markets(first:1, where:{uniqueKey_in:["%s"], chainId_in:[%d]}){ items{ historicalState{ %s(options:{startTimestamp:%d,endTimestamp:%d,interval:HOUR}){x y} } } } }' % (mkt.lower(), cid, f, t0, t1)
    wait("api.morpho.org")
    r = json.loads(urllib.request.urlopen(urllib.request.Request("https://api.morpho.org/graphql", json.dumps({"query": q}).encode(),
                    {"Content-Type": "application/json", "User-Agent": "research-bot"}), timeout=60).read())
    return [(int(p["x"]), float(p["y"])) for p in r["data"]["markets"]["items"][0]["historicalState"][f] if p["y"] is not None]


def denom(o, p, ts_list, px):
    """各時刻の対象のドル。返り値 [(時刻, ドル)] と方法"""
    cid = o["chain"]
    if o["type"] in ("MORPHOSUPPLY", "MORPHOCOLLATERAL"):
        f = "collateralAssetsUsd" if o["type"] == "MORPHOCOLLATERAL" else "supplyAssetsUsd"
        h = morpho_hist(p["market"], cid, f, ts_list[0] - 3600, ts_list[-1] + 3600)
        if not h: raise RuntimeError("Morpho の過去の値なし")
        return [(t, min(h, key=lambda q: abs(q[0] - t))[1]) for t in ts_list], "Morpho の過去の値"
    c, tt = CH.get(cid), p.get("targetToken")
    if not (c and tt): raise RuntimeError("チェーンか対象のトークンが不明")
    if px is None: raise RuntimeError("対象のトークンの当時の値段なし")
    dec = p.get("decimalsTargetToken") or 18; out = []
    bl = p.get("blacklist") or []
    for t in ts_list:
        b = hex(blk_at(c, t)); C = lambda d: int(ch.call(c, "eth_call", [{"to": tt, "data": d}, b]), 16)
        out.append((t, (C("0x18160ddd") - sum(C("0x70a08231" + W(a)) for a in bl)) / 10 ** dec * px))
    return out, "発行量−対象外"


def parts_at(cs, ts):
    """配布ごとの (1日に配るドル(当時の値段), 上限)。値段が取れない配布があれば None"""
    out = []
    for c in cs:
        r = c["rewardToken"]; tok = float(c["amount"]) / 10 ** (r.get("decimals") or 18) / ((int(c["endTimestamp"]) - int(c["startTimestamp"])) / 86400)
        px = 1.0 if r.get("symbol") in ("USDC", "USDT", "AUSD", "USDG") else price(r.get("chainId") or c["distributionChainId"], r["address"], ts)
        if px is None: return None
        kd, a = apr_cap(c["params"]); out.append((tok * px, a if kd == "上限" else None))
    return out


def rate(parts, el):
    return sum(min(b * 300 / (el + 300), a * 300 / 365) if a is not None else b * 300 / (el + 300) for b, a in parts)


def gas(cid, ts):
    if cid != 1: return 0.3
    b = ch.call("ethereum", "eth_getBlockByNumber", [hex(blk_at("ethereum", ts)), False])
    return 4.3e6 * int(b["baseFeePerGas"], 16) * 1.1e-18 * (price(1, "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2", ts) or 3000)


def sim(path, parts, g, end, stop=3):
    """path = [(時刻, ドル)]（最初が入る時刻）。返り値 (報酬, 持った時間, 出た理由)"""
    acc, r0 = 0.0, rate(parts, path[0][1])
    for (t0, _), (t1, e1) in zip(path, path[1:]):
        r1 = rate(parts, e1); t1c = min(t1, end); acc += min(r0, r1) * max(0, t1c - t0) / 86400; r0 = r1
        if r1 < stop: return acc, t1c - path[0][0], "率3ドル未満"
        if t1 >= end: return acc, t1c - path[0][0], "配布の終わり"
    return acc, path[-1][0] - path[0][0], "72時間"


def one(o, cs_all):
    cs = [c for c in cs_all if c["opportunityId"] == o["opp"] and int(c["startTimestamp"]) == o["start"]
          and (c.get("rewardToken") or {}).get("price") and not c["rewardToken"].get("isPoint")]
    p = cs[0]["params"]; s = o["start"]; end = max(int(c["endTimestamp"]) for c in cs)
    ts = [s + h * 3600 for h in HRS if s + h * 3600 <= min(end, time.time() - 600)]
    if len(ts) < 2: raise RuntimeError("時間が足りない")
    parts = parts_at(cs, ts[0])
    if parts is None: return {"opp": o["opp"], "ok": False, "why": "報酬の当時の値段なし"}
    tt = p.get("targetToken"); px = None
    if o["type"] not in ("MORPHOSUPPLY", "MORPHOCOLLATERAL") and tt:
        px = 1.0 if str(p.get("symbolTargetToken")) in ("USDC", "USDT", "AUSD") else price(o["chain"], tt, ts[0])
        if px is None:  # 持ち分・預かり証は当時の値段が無いことが多い。今の値段で代える（印を付ける。安定コインの置き場が大半）
            tk = (get("https://api.merkl.xyz/v4/opportunities/" + o["opp"]) or {}).get("tokens") or []
            px = next((t.get("price") for t in tk if str(t.get("address", "")).lower() == tt.lower() and t.get("price")), None); now_px = px is not None
    path, how = denom(o, p, ts, px)
    if locals().get("now_px"): how += "（対象の値段は今の値段）"
    g = gas(o["chain"], ts[0]); r1 = rate(parts, path[0][1])
    enter = (r1 >= 20 and g <= 4) or (10 <= r1 < 20 and g <= 2)
    if o["type"] == "MORPHOCOLLATERAL" and path[0][1] < 1000: enter = False; how += "（担保に値段が付かず0。見張りと同じく入らない）"
    acc, held, why = sim(path, parts, g, end)
    return {"opp": o["opp"], "ok": True, "type": o["type"], "chain": o["chain"], "start": s, "how": how, "daily_usd": round(sum(b for b, _ in parts), 1),
            "el1": round(path[0][1]), "rate1": round(r1, 2), "gas": round(g, 2), "enter": enter, "acc": round(acc, 2), "net": round(acc - g - 0.35, 2),
            "t_in": ts[0], "t_out": ts[0] + held, "why": why, "path": [(round((t - s) / 3600), round(e)) for t, e in path]}


def run():
    d = json.load(open(D + "/back.json", encoding="utf8")); cs = json.load(open(D + "/campaigns.json", encoding="utf8"))
    out = []
    for o in sorted(d["led"], key=lambda o: o["start"]):
        try: r = one(o, cs)
        except Exception as e: r = {"opp": o["opp"], "ok": False, "type": o["type"], "chain": o["chain"], "why": repr(e)[:160]}
        out.append(r); print(json.dumps({k: v for k, v in r.items() if k != "path"}, ensure_ascii=False), flush=True)
        json.dump(out, open(D + "/bt.json", "w", encoding="utf8"), ensure_ascii=False)
    report()


def report():
    out = json.load(open(D + "/bt.json", encoding="utf8")); ok = [r for r in out if r["ok"]]
    ent = sorted([r for r in ok if r["enter"]], key=lambda r: -r["rate1"]); got = []
    for r in ent:  # 率の高い順に300ドル。持つ時間が重なる件は0
        if all(r["t_out"] <= q["t_in"] or r["t_in"] >= q["t_out"] for q in got): got.append(r)
    nets = sorted(r["net"] for r in got)
    print("再現できた", len(ok), "/", len(out), "／入る線を通った", len(ent), "／重なりを除いて入った", len(got))
    print("純額の合計（線あり・元手を分ける・ガス引き）", round(sum(nets), 2), "／1件の中央値", nets[len(nets) // 2] if nets else None)
    print("参考: 全部入った場合（線なし・重なり無視）", round(sum(r["net"] for r in ok), 2), "／線ありで重なり無視", round(sum(r["net"] for r in ent), 2))
    wk = 1796914800  # 12-07 00:00 JST
    print("12-07の週を除く（線あり・元手を分ける）", round(sum(r["net"] for r in got if not (wk <= r["start"] < wk + 7 * 86400)), 2))
    for r in out: print(r.get("type"), r.get("chain"), r.get("how") or r.get("why"), r.get("el1"), r.get("rate1"), r.get("gas"), r.get("enter"), r.get("net"), r.get("why") if r["ok"] else "")


def check():
    """E019 の2件で、さかのぼりの分母と純額が実測（rewardspaper の記録）と ±30% で合うか"""
    from engine.rewardspaper import P
    L = [json.loads(x) for x in open("results/rewards/paper.jsonl", encoding="utf8")]
    cs = json.load(open(D + "/campaigns.json", encoding="utf8"))
    for n, (a, daily, oid) in P.items():
        g = [x for x in L if n in x and x[n].get("px")]
        p = next(c["params"] for c in cs if c["opportunityId"] == oid and c["params"].get("blacklist"))
        px = g[0][n]["px"]; ts = [x["t"] for x in g]
        path, _ = denom({"chain": 1, "type": "ERC20LOGPROCESSOR"}, p, ts, px)
        parts = [(daily, None)]
        acc, _, _ = sim(path, parts, 0, 1e18, stop=0)  # 確かめは出る線なしで比べる
        m0 = 300 / px; meas = sum(daily * (y["t"] - x["t"]) / 86400 * m0 / (max(x[n]["elig"], y[n]["elig"]) + m0) for x, y in zip(g, g[1:]))
        print(n, "分母 さかのぼり/実測", [(round(e), round(x[n]["elig"] * px)) for (t, e), x in zip(path, g)])
        print(n, "報酬 さかのぼり", round(acc, 2), "実測", round(meas, 2), "比", round(acc / max(meas, 1e-9), 3), flush=True)


if __name__ == "__main__":
    {"check": check, "run": run, "report": report}[sys.argv[1]]()
