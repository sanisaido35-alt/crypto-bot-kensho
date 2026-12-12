"""流動性が入った新しい V4 プールを、外の値段と比べる（タスク15の4歩目。読むだけ）。
使い方: python -m engine.ocnewout
外の値段: BTC/ETH/SOL/HYPE/PAXG は Hyperliquid perp の1分足の終値、ETH の預かり証は今の償還レート（市場の値段ではない）。
取り分: 最初に入った流動性1件の範囲で、外の値段まで動かす理論値（プール手数料だけ引く。ガス・外での手数料・寿命は入れない＝上限側）。
"""
import json, math, time, urllib.request
from engine import chain as ch
from engine.ocnewgap import INIT, dec, price
from engine.ocnewact import MODLIQ

Q = lambda *x: None
last = [0.0]


def info(q):
    from engine import hostgate; hostgate.wait("hyperliquid.xyz", 2.1); last[0] = time.time()
    r = urllib.request.Request("https://api.hyperliquid.xyz/info", json.dumps(q).encode(),
                               {"Content-Type": "application/json", "User-Agent": "mmbot-research/0.1"})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())


PERP = {"WETH": "ETH", "NATIVE": "ETH", "WBTC": "BTC", "SOL": "SOL", "HYPE": "HYPE", "PAXG": "PAXG"}
RATE = {"wstETH": ("0x7f39c581f595b53c5cb19bd0b3f8da6c935e2ca0", "0x035faf82"), "rETH": ("0xae78736cd615f374d3085123a210448e74fc6393", "0xe6aa216c"),
        "cbETH": ("0xbe9895146f7af43049ca1c1ae358b0541ea49704", "0x3ba0b9a9"), "weETH": ("0xcd5fe23c85820f7b72d0926fc9b05b43e359b7ee", "0x679aefce")}
rates = {}


def perp(c, t):
    k = info({"type": "candleSnapshot", "req": {"coin": c, "interval": "1m", "startTime": (t - 60) * 1000, "endTime": t * 1000}})
    if not k:  # 1分足が古くて無ければ1時間足
        k = info({"type": "candleSnapshot", "req": {"coin": c, "interval": "1h", "startTime": (t - 3600) * 1000, "endTime": t * 1000}})
    return float(k[-1]["c"]) if k else None


def usd(s, t):
    if s.startswith("USD"):
        return 1.0
    if s in RATE:
        if s not in rates:
            a, sel = RATE[s]
            rates[s] = int(ch.call("ethereum", "eth_call", [{"to": a, "data": sel}, "latest"], Q), 16) / 1e18
        e = perp("ETH", t)
        return rates[s] * e if e else None
    return perp(PERP[s], t)


def sgn(h):
    v = int(h, 16)
    return v - 2 ** 256 if v >> 255 else v


def main():
    out = []
    for c in ["unichain", "ink", "linea"]:
        m = {json.loads(l)["pool"]: json.loads(l) for l in open(f"results/ocnew/{c}.jsonl")}
        for o in json.load(open(f"results/ocnew/{c}_act.json")):
            if o["tier"] != "A" or not o["n_liq"]:
                continue
            r = m[o["pool"]]; s0, s1 = o["pair"].split("/")
            try:
                d0, d1 = dec(c, r["t0"]), dec(c, r["t1"])
                if r["t0"] == "0x" + "0" * 40: d0 = 18
                t = ch.block_time(c, r["b"])
                il, _ = ch.get_logs(c, INIT, r["b"], r["b"], 1, Q, r["factory"], r["pool"])
                w = [il[0]["data"][2 + 64 * i:66 + 64 * i] for i in range(5)]
                fee, hook = int(w[0], 16), int(w[2], 16)
                p0 = price("0x" + w[3], d0, d1)
                ll, _ = ch.get_logs(c, MODLIQ, r["b"], r["b"] + 600, 1000, Q, r["factory"], r["pool"])
                u0, u1 = usd(s0, t), usd(s1, t)
                row = {"chain": c, "pair": o["pair"], "t": t, "t0": r["t0"], "t1": r["t1"], "fee": fee, "hook": bool(hook), "p0": p0,
                       "p_out": u0 / u1 if u0 and u1 else None}
                adds = [x for x in ll if sgn(x["data"][130:194]) > 0]
                row["n_add600"] = len(adds)
                if adds and row["p_out"]:
                    x = adds[0]["data"]; lo, hi = sgn(x[2:66]), sgn(x[66:130]); L = sgn(x[130:194])
                    k = 10 ** (d0 - d1)
                    a, b = 1.0001 ** (lo / 2), 1.0001 ** (hi / 2)
                    cl = lambda s: min(max(s, a), b)
                    sp, sq = math.sqrt(p0 / k), math.sqrt(row["p_out"] / k)
                    amt = lambda s: (L * (1 / cl(s) - 1 / b) / 10 ** d0, L * (cl(s) - a) / 10 ** d1)
                    A, B = amt(sp), amt(sq)
                    row["tvl"] = A[0] * u0 + A[1] * u1
                    g = (A[0] - B[0]) * u0 + (A[1] - B[1]) * u1
                    paid = max(0, (B[0] - A[0]) * u0) + max(0, (B[1] - A[1]) * u1)
                    f = 0 if fee & 0x800000 else fee / 1e6
                    row.update(range=[lo, hi], gross=g, net_fee_ub=g - paid * f, paid=paid)
                row["gap_pct"] = (row["p_out"] / p0 - 1) * 100 if row["p_out"] else None
            except Exception as e:
                row = {"chain": c, "pair": o["pair"], "err": repr(e)[:150]}
            out.append(row); print(json.dumps(row, ensure_ascii=False), flush=True)
    json.dump(out, open("results/ocnew/outside.json", "w"), ensure_ascii=False, indent=0)
    # 住所の正体: Linea の公認 USDT と、Ink/Linea に出てきた 0x8660…
    for c, a in (("ink", "0x8660937b811cd410789c4ef62e6a34637265ab8b"), ("linea", "0x8660937b811cd410789c4ef62e6a34637265ab8b"), ("linea", "0xa219439258ca9da29e9cc4ce5596924745e12b93")):
        print(c, a, "supply", int(ch.call(c, "eth_call", [{"to": a, "data": "0x18160ddd"}, "latest"], Q), 16) / 1e6)
    # 3つの bot の板側の約定
    import collections
    R = [json.loads(l) for l in open("results/ocflow/hyperevm_run4/dests.jsonl")]
    by = collections.defaultdict(collections.Counter)
    for r in R:
        if any(d.startswith("0x20000000") for d in r["dests"]):
            by[r["to"]][r["from"]] += 1
    t0 = json.load(open("results/ocflow/hyperevm_run4/progress.json"))["t_start"] * 1000
    for bot in sorted(by, key=lambda x: -sum(by[x].values()))[:3]:
        for a in [bot] + [x for x, _ in by[bot].most_common(3)]:
            f = info({"type": "userFillsByTime", "user": a, "startTime": t0})
            coins = collections.Counter(); side = collections.Counter(); fees = 0
            for x in f:
                coins[x["coin"]] += 1; side[x["side"] + ("攻" if x["crossed"] else "待")] += float(x["px"]) * float(x["sz"])
            print("FILL", bot[:8], a, len(f), ((f[-1]["time"] - f[0]["time"]) / 3.6e6 if f else 0), coins.most_common(5), dict(side), flush=True)


if __name__ == "__main__":
    main()
