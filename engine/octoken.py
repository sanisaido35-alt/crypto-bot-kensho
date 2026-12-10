"""新しいプールのトークン名を引く（読むだけ, 0.5回/秒以下）。
使い方: python -m engine.octoken --chain ink
出力: results/ocnew/<chain>_tokens.json  {addr: symbol}
"""
import argparse, json, os, time
from engine import chain as ch

def sym(chain, a):
    if a == "0x" + "0" * 40:
        return "NATIVE"
    try:
        r = ch.call(chain, "eth_call", [{"to": a, "data": "0x95d89b41"}, "latest"], log=lambda *x: None)
    except Exception:
        return "?"
    h = (r or "0x")[2:]
    try:
        if len(h) >= 192:
            n = int(h[64:128], 16); return bytes.fromhex(h[128:128 + 2 * n]).decode("utf-8", "replace")
        return bytes.fromhex(h[:64]).rstrip(b"\0").decode("utf-8", "replace")
    except Exception:
        return "?"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chain", required=True); a = ap.parse_args()
    rows = [json.loads(l) for l in open(os.path.join("results", "ocnew", a.chain + ".jsonl"))]
    toks = sorted({r["t0"] for r in rows} | {r["t1"] for r in rows})
    out = {}
    for t in toks:
        out[t] = sym(a.chain, t); time.sleep(2.1)
    json.dump(out, open(os.path.join("results", "ocnew", a.chain + "_tokens.json"), "w"), indent=0)
    print(a.chain, len(out))

if __name__ == "__main__":
    main()
