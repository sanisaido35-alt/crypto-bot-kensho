"""E019 紙の試作: 報酬つきの置き場2つに300ドルずつ置いたことにして、定期の自走のたび（約4時間ごと）に記録する（読むだけ。何も送らない）。
あわせて報酬の一覧も残し、新しい報酬が薄まるまでの時間を測る（相談/014）。
使い方: python -m engine.rewardspaper [report で集計、back で開始時からのさかのぼり]   記録: results/rewards/paper.jsonl、results/rewards/hist/list.jsonl
"""
import json, sys, time
from engine import chain as ch
from engine.ocnewout import info
from engine.rewards import get

BL = "0x6A7D612835DdbcaBe16680b84E6B2eCBBb1C9239"  # 報酬の対象外と書かれた大口
END = 1798117200
P = {"sUSDrf-USDrf": ("0xFd1A7b704f5283Cc187Cd408fb57Da630B3a3AC8", 3880 / 14, "16764379571220005425"),
     "USDrf-USDC": ("0x78D792eA0c1e125839ce12163c4D1FDf0158fAc8", 8536 / 14, "14762905946026409631")}
HOLD = ["0x6533B5FcB6C16E0753BFD50A0114DF72499944a4", "0xAF09b751806Be118D385Cad6047bEDe20f45fa60"]  # 実際の保有者（出る試し計算の差出人）
W = lambda x: (x[2:].lower() if isinstance(x, str) else hex(x)[2:]).zfill(64)


def once():
    t = time.time(); row = {"t": round(t)}
    ms = []
    for p in range(30):
        x = get(f"https://api.merkl.xyz/v4/opportunities?status=LIVE&items=100&page={p}")
        ms += x
        if len(x) < 100: break
    by = {o["id"]: o for o in ms}
    json.dump(ms, open("results/rewards/merkl.json", "w"))
    with open("results/rewards/hist/list.jsonl", "a", encoding="utf8") as f:
        f.write(json.dumps({"t": round(t), "o": [[o["id"], round(float(o.get("tvl") or 0)), round(float(o.get("dailyRewards") or 0), 1), o.get("latestCampaignStart"), o.get("earliestCampaignStart")] for o in ms]}) + "\n")
    row["eth"] = float(info({"type": "allMids"})["ETH"])
    row["gwei"] = int(ch.call("ethereum", "eth_gasPrice", []), 16) / 1e9
    b = hex(ch.block_number("ethereum")); row["block"] = int(b, 16)
    C = lambda a, d, frm=None: ch.call("ethereum", "eth_call", [{"to": a, "data": d, **({"from": frm} if frm else {})}, b])
    # 相談/016 の見張り: 元のコインの値段（2か所）、発行量、大口の残高、貸し出しの使われ具合、契約の差し替え
    U, SU = "0xd75647217206052f6090678905026aa374431563", "0x8f4507d315acf966fe21f9f4fee4f7e1a6d4c400"
    g = {}
    try:
        lp = get("https://coins.llama.fi/prices/current/ethereum:" + U + ",ethereum:" + SU)["coins"]
        g["llama_USDrf"] = (lp.get("ethereum:" + U) or {}).get("price"); g["llama_sUSDrf"] = (lp.get("ethereum:" + SU) or {}).get("price")
    except Exception as e: g["llama_err"] = repr(e)[:80]
    g["merkl_tokens"] = {t.get("symbol"): t.get("price") for o in ms for t in o.get("tokens", []) if t.get("symbol") in ("USDrf", "sUSDrf")}
    g["USDrf_supply"] = int(C(U, "0x18160ddd"), 16) / 1e6
    g["sUSDrf_rate"] = int(C(SU, "0x01e1d114"), 16) / max(1, int(C(SU, "0x18160ddd"), 16))
    g["BL_lp"] = {n: int(C(a, "0x70a08231" + W(BL)), 16) / 1e6 for n, (a, _, _) in P.items()}
    for n, a in (("eUSDrf-1", "0x0f4e2af3042fdecc3a10707252e8d617db3b35c3"), ("eUSDrf-2", "0xef240d6f1f2373be393153f3125a3b514b204775")):
        bo, ta = int(C(a, "0x47bd3718"), 16), int(C(a, "0x01e1d114"), 16); g["util_" + n] = round(bo / max(1, ta), 4)
    g["impl"] = {n: ch.call("ethereum", "eth_getStorageAt", [a, "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc", b])[-40:] for n, a in (("lpS", P["sUSDrf-USDrf"][0]), ("lpU", P["USDrf-USDC"][0]), ("USDrf", U), ("sUSDrf", SU))}
    row["watch"] = g
    for n, (a, daily, oid) in P.items():
        sup, bl = int(C(a, "0x18160ddd"), 16) / 1e6, int(C(a, "0x70a08231" + W(BL)), 16) / 1e6
        o = by.get(oid) or {}; tk = (o.get("tokens") or [{}])[0]; px = tk.get("price") or (row.get(n) or {}).get("px")
        r = {"sup": sup, "elig": sup - bl, "px": px, "listed_daily": o.get("dailyRewards"), "live": bool(o)}
        if px:
            mine = 300 / px; r["perday"] = daily * mine / (r["elig"] + mine)
            for h in HOLD:  # 実際の保有者になりすました試し計算。300ドル分を戻すと何が返るか
                if int(C(a, "0x70a08231" + W(h)), 16) < mine * 1e6: continue
                try:  # 戻り値は無いので、「最低これだけ受け取る」の条件を動かして、通る上限を探す
                    v = []
                    for k in (0, 1):
                        lo, hi = 0.0, 320.0
                        for _ in range(11):
                            m = (lo + hi) / 2; mn = [0, 0]; mn[k] = int(m * 1e6)
                            try: C(a, "0xf88bf15a" + W(int(mine * 1e6)) + W(mn[0]) + W(mn[1]) + W(int(time.time()) + 3600), h); lo = m
                            except ch.RpcError: hi = m
                        v.append(round(lo, 2))
                    r["exit"] = v; r["exit_usd"] = round(v[0] * (g["sUSDrf_rate"] if n.startswith("sUSDrf") else 1) + v[1], 2)
                except Exception as e: r["exit_err"] = repr(e)[:100]
                break
        row[n] = r
    with open("results/rewards/paper.jsonl", "a", encoding="utf8") as f: f.write(json.dumps(row) + "\n")
    print(time.strftime("%m-%d %H:%M", time.localtime(t)), json.dumps(row), flush=True)


def report():
    L = [json.loads(x) for x in open("results/rewards/paper.jsonl", encoding="utf8")]
    for n, (a, daily, _) in P.items():
        g = [x for x in L if n in x and x[n].get("px")]
        m0 = 300 / g[0][n]["px"]; tot = 0
        for x, y in zip(g, g[1:]):  # 間は、増えた側（取り分が少ない側）で数える
            tot += daily * (min(y["t"], END) - min(x["t"], END)) / 86400 * m0 / (max(x[n]["elig"], y[n]["elig"]) + m0)
        gas = 4.3e6 * 1e-9 * (g[0]["gwei"] * .5 + g[-1]["gwei"] * .5) * g[-1]["eth"]
        print(n, "記録", len(g), "時間", round((g[-1]["t"] - g[0]["t"]) / 3600, 1), "報酬の合計", round(tot, 2), "ガス", round(gas, 2), "出入りの損(仮)0.35 純額", round(tot - gas - .35, 2), "今の1日", round(g[-1][n]["perday"], 2), "最初の1日", round(g[0][n]["perday"], 2))


def back():
    """報酬の開始から、1時間ごとの「対象になる量」を台帳からさかのぼって読む"""
    b1 = ch.block_number("ethereum"); t1 = ch.block_time("ethereum", b1); st = 1796907600
    for n, (a, daily, _) in P.items():
        px = {"sUSDrf-USDrf": 2.405, "USDrf-USDC": 5.6227}[n]; m = 300 / px; tot = 0; out = []
        for k in range(0, (t1 - st) // 3600, 2):
            b = hex(b1 - (t1 - st - k * 3600) // 12)
            C = lambda d: int(ch.call("ethereum", "eth_call", [{"to": a, "data": d}, b]), 16) / 1e6
            e = C("0x18160ddd") - C("0x70a08231" + W(BL)); pay = daily / 12 * m / (e + m); tot += pay
            out.append((k, round(e * px), round(pay * 12, 2)))
        print(n, "(開始から時間, 置かれたドル, 300ドルの1日)", out, " 今までの合計", round(tot, 2), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["back"]: back(); sys.exit()
    if sys.argv[1:] == ["report"]: report()
    else: once()
