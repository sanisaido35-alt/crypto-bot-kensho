"""HyperEVM で買って板へ運んだ取引の、1回あたりの大きさと取り分（タスク18の2段目。読むだけ）。
使い方: python -m engine.hlcycle [1つの bot あたりの件数]
取り分 = EVM で受け取ったトークンを板の値段で評価した額 − 払ったトークンの額。
板の値段は (1) その口座の前後60秒の売りの平均（手数料込み）、無ければ (2) その1分の1分足の終値。EVM のガスは別に引く。
"""
import collections, json, statistics as st, sys, time
from engine import chain as ch
from engine.ocnewout import info
from engine.hlbridge import TR

ACC = {"0x2a9c69862968a765da371934a5f57fd0f861fef9": "0xb857bba151f78fdc3db45c833043259932d76b8d",
       "0xb5e3e7751210b9c2caca5baaaabdca04913c0a24": "0x5a69a60ca8a4d189855b33bd9f1bbe71095c1039",
       "0xcfa976c096a007ba98092c46be0ef9400cfac245": "0x98561a4047fc83795fc52aad2d309566335df284"}
WHYPE = "0x5555555555555555555555555555555555555555"
USDS = {"0xb88339cb7199b77e23db6e890353e22632ba630f": 6, "0xb8ce59fc3717ada4c02eadf9682a9e934f625ebb": 6}  # USDC, USDT0


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 25
    pg = json.load(open("results/ocflow/hyperevm_run4/progress.json"))
    T = lambda b: pg["t_start"] + (b - pg["start"]) * pg["hours"] * 3600 / (pg["end"] - pg["start"])
    by = collections.defaultdict(list)
    for l in open("results/ocflow/hyperevm_run4/dests.jsonl"):
        r = json.loads(l)
        if r["to"] in ACC and any(d.startswith("0x20000000") for d in r["dests"]):
            by[r["to"]].append(r)
    rc = {}
    for bot, rs in by.items():
        for r in rs[:: max(1, len(rs) // n)][:n]:
            try:
                rc[r["h"]] = (bot, r, ch.call("hyperevm", "eth_getTransactionReceipt", [r["h"]]))
            except Exception as e:
                print("ERR", e)
    time.sleep(3)
    meta = info({"type": "spotMeta"})
    coin, dec = {}, {}
    usdc = 0
    pair = {u["tokens"][0]: u["name"] for u in meta["universe"] if u["tokens"][1] == usdc}
    for t in meta["tokens"]:
        e = t.get("evmContract")
        if e and t["index"] in pair:
            coin[e["address"].lower()] = pair[t["index"]]
            dec[e["address"].lower()] = t["weiDecimals"] + e["evm_extra_wei_decimals"]
    hype = [t["index"] for t in meta["tokens"] if t["name"] == "HYPE"][0]
    coin[WHYPE] = pair[hype]; dec[WHYPE] = 18
    fills = {}
    t0, t1 = int(pg["t_start"] * 1000) - 60000, int(T(pg["end"]) * 1000) + 120000
    for a in ACC.values():
        out, s = [], t0
        for _ in range(8):
            f = info({"type": "userFillsByTime", "user": a, "startTime": s, "endTime": t1})
            out += f
            if len(f) < 2000: break
            s = f[-1]["time"] + 1
        fills[a] = out
        print("約定", a, len(out), "範囲(窓の始めからの分)", [(round((x["time"] - t0) / 60000)) for x in (out[:1] + out[-1:])])
    cache = {}
    def px(c, t):
        if c not in cache:
            k, s = [], t0
            k = info({"type": "candleSnapshot", "req": {"coin": c, "interval": "1m", "startTime": t0, "endTime": t1}})
            cache[c] = {x["t"] // 60000: float(x["c"]) for x in k}
        m = int(t // 60)
        for d in (0, -1, -2, -3):
            if m + d in cache[c]: return cache[c][m + d]
    rows, skip = [], collections.Counter()
    for h, (bot, r, q) in rc.items():
        a = ACC[bot]; mine = {a, bot, r["from"]}
        net = collections.Counter()
        for lg in q["logs"]:
            if lg["topics"][0] != TR or len(lg["topics"]) != 3: continue
            f, t = "0x" + lg["topics"][1][-40:], "0x" + lg["topics"][2][-40:]
            if t.startswith("0x20000000") or t == "0x" + "2" * 40: continue  # 板への送りは自分の手元のまま
            v = int(lg["data"], 16); tok = lg["address"].lower()
            if t in mine and f not in mine: net[tok] += v
            if f in mine and t not in mine: net[tok] -= v
        t = T(r["b"]); gain = paid = got = 0; ok = True; src = set()
        for tok, v in net.items():
            if not v: continue
            if tok in USDS: p, d = 1.0, USDS[tok]
            elif tok in coin:
                d = dec[tok]; p = None
                if v > 0:
                    s = [x for x in fills[a] if x["coin"] == coin[tok] and x["side"] == "A" and abs(x["time"] / 1000 - t) <= 60]
                    if s:
                        z = sum(float(x["sz"]) for x in s)
                        p = sum(float(x["px"]) * float(x["sz"]) - (float(x["fee"]) if x["feeToken"] == "USDC" else 0) for x in s) / z; src.add("約定")
                if p is None: p = px(coin[tok], t); src.add("足")
                if p is None: ok = False; skip["値段なし"] += 1; break
            else: ok = False; skip["知らないトークン " + tok] += 1; break
            x = v / 10 ** d * p
            got += max(0, x); paid += max(0, -x)
        if not ok: continue
        if not got or not paid: skip["片側だけ"] += 1; continue
        gas = r["gas"] / 1e18 * (px(coin[WHYPE], t) or 0)
        rows.append({"h": h, "bot": bot, "paid": paid, "gross": got - paid, "pct": (got / paid - 1) * 100, "gas": gas, "src": "+".join(sorted(src))})
    json.dump(rows, open("results/hlcycle.json", "w"), ensure_ascii=False, indent=0)
    print("除外", skip.most_common(8))
    for bot in ACC:
        for src in (None, "約定"):
            g = [x for x in rows if x["bot"] == bot and (src is None or src in x["src"])]
            if not g: continue
            q = sorted(x["pct"] for x in g); nets = [x["gross"] - x["gas"] for x in g]
            print(bot[:8], src or "全部", "件", len(g), "/", len(by[bot]), "大きさ中央値", round(st.median(x["paid"] for x in g)), "最大", round(max(x["paid"] for x in g)),
                  "取り分% 中央値", round(st.median(q), 3), "平均", round(st.mean(q), 3), "最小最大", round(q[0], 2), round(q[-1], 2),
                  "純額 中央値", round(st.median(nets), 3), "平均", round(st.mean(nets), 3), "合計", round(sum(nets), 2), "ガス中央値", round(st.median(x["gas"] for x in g), 4),
                  "1.67%以上", sum(x >= 1.67 for x in q))


if __name__ == "__main__":
    main()
