"""報酬つきの置き場を公開の一覧（Merkl、DefiLlama）から読む（読むだけ、鍵なし）。使い方: python -m engine.rewards"""
import json, time, urllib.request
OUT = "results/rewards/"


def get(u):
    from urllib.parse import urlparse
    from engine import hostgate
    hostgate.wait(".".join(urlparse(u).netloc.split(".")[-2:]), 2.1)
    r = urllib.request.Request(u, headers={"User-Agent": "mmbot-research/0.1", "Accept": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=90).read())


def main():
    try:
        ms = []
        for p in range(30):
            x = get(f"https://api.merkl.xyz/v4/opportunities?status=LIVE&items=100&page={p}")
            ms += x
            if len(x) < 100: break
        json.dump(ms, open(OUT + "merkl.json", "w"))
        print("merkl", len(ms), list(ms[0])[:40])
        for o in sorted(ms, key=lambda o: -(o.get("apr") or 0))[:40]:
            print(round(o.get("apr") or 0), "%", "TVL", round(o.get("tvl") or 0), "日額", round(o.get("dailyRewards") or 0, 1), (o.get("chain") or {}).get("name"), o.get("type"), (o.get("name") or "")[:60])
    except Exception as e:
        print("merkl ERR", repr(e)[:200])
    try:
        d = get("https://yields.llama.fi/pools")["data"]
        json.dump(d, open(OUT + "llama.json", "w"))
        print("llama", len(d))
        for o in sorted([o for o in d if (o["apy"] or 0) >= 300 and o["ilRisk"] == "no"], key=lambda o: -o["apy"])[:25]:
            print(round(o["apy"]), "%", "報酬", round(o["apyReward"] or 0), "TVL", o["tvlUsd"], o["chain"], o["project"], o["symbol"], o["exposure"])
    except Exception as e:
        print("llama ERR", repr(e)[:200])


if __name__ == "__main__":
    main()
