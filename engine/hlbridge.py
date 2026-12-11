"""HyperEVM の bot が板側（HyperCore）へ送ったトークンの、実際の送り主と、板側での動きを見る（タスク18。読むだけ）。
使い方: python -m engine.hlbridge
"""
import collections, json
from engine import chain as ch
from engine.ocnewout import info

TR = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


def main():
    g = {"t": json.load(open("results/ocflow/hyperevm_run4/progress.json"))["t_start"] * 1000}
    # 問い合わせが正しいかの確認: 今の約定に出た住所なら約定が返るはず
    tr = info({"type": "recentTrades", "coin": "@107"})
    u = tr[0]["users"][0]
    print("確認", u, len(info({"type": "userFillsByTime", "user": u, "startTime": g["t"]})))
    by = collections.defaultdict(list)
    for l in open("results/ocflow/hyperevm_run4/dests.jsonl"):
        r = json.loads(l)
        if any(d.startswith("0x20000000") for d in r["dests"]):
            by[r["to"]].append(r)
    accts = collections.Counter()
    for bot in sorted(by, key=lambda x: -len(by[x]))[:3]:
        rs = by[bot]
        for r in rs[:: max(1, len(rs) // 5)][:5]:
            try:
                rc = ch.call("hyperevm", "eth_getTransactionReceipt", [r["h"]])
            except Exception as e:
                print("ERR", e); continue
            for lg in rc["logs"]:
                if lg["topics"][0] == TR and len(lg["topics"]) == 3 and lg["topics"][2][26:].startswith("20000000"):
                    a = "0x" + lg["topics"][1][-40:]
                    accts[a] += 1
                    print("送り", bot[:8], r["h"][:12], "from", a, "tok", lg["address"], "amt", int(lg["data"], 16), "送り主=bot" if a == bot else "送り主=tx.from" if a == r["from"] else "別")
    for a, n in accts.most_common(8):
        f = info({"type": "userFillsByTime", "user": a, "startTime": g["t"]})
        lu = info({"type": "userNonFundingLedgerUpdates", "user": a, "startTime": g["t"], "endTime": g["t"] + 5400000})
        st = info({"type": "spotClearinghouseState", "user": a})
        kinds = collections.Counter((x["delta"]["type"], x["delta"].get("user", "")[:10], x["delta"].get("destination", "")) for x in lu)
        print("板", a, n, "約定", len(f), collections.Counter(x["coin"] for x in f).most_common(4), "台帳", len(lu), kinds.most_common(6),
              "残高", [(b["coin"], b["total"]) for b in st.get("balances", [])][:6], flush=True)


if __name__ == "__main__":
    main()
