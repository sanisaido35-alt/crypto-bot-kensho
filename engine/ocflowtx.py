import sys, json
from collections import Counter, defaultdict
from engine import chain as ch, ocwho
chain, h = sys.argv[1], sys.argv[2]
rc = ch.call(chain, "eth_getTransactionReceipt", [h])
emit = {l["address"].lower() for l in rc["logs"]}
net = defaultdict(Counter); toks=set()
for l in rc["logs"]:
    tp = l["topics"]
    if tp and tp[0].startswith("0xddf252ad") and len(tp)==3 and len(l["data"])>=66:
        s, d, a, t = "0x"+tp[1][-40:], "0x"+tp[2][-40:], int(l["data"][:66],16), l["address"].lower()
        net[s][t]-=a; net[d][t]+=a; toks.add(t)
px = ocwho.prices(ocwho.CH[chain][0], sorted(toks))
tp0 = Counter(l["topics"][0][:10] for l in rc["logs"] if l["topics"])
print(chain, h[:12], "from", rc["from"][:10], "to", rc["to"][:10], "tp0", tp0.most_common(8))
for a, c in net.items():
    usd = sum(v/10**px[t][1]*px[t][0] for t,v in c.items() if t in px)
    unk = sum(1 for t,v in c.items() if t not in px and v)
    if abs(usd) > 0.01 or unk:
        tag = "ZERO" if a=="0x"+"0"*40 else "from" if a==rc["from"].lower() else "to" if a==rc["to"].lower() else "pool/emit" if a in emit else "other"
        print(f"  {a} {tag:9} ${usd:+.2f} unk{unk} {[ (px[t][2] if t in px else t[:8], round(v/10**(px[t][1] if t in px else 18),4)) for t,v in c.items() if v][:4]}")
