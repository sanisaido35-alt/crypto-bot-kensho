"""公開RPCで読むだけ（鍵なし・送信なし）。eth_blockNumber / eth_getLogs / eth_getBlockByNumber だけを使う。

1ホストあたり 0.5回/秒以下（ops/rules.md）。断られたら倍々で待つ。3回続けて制限されたら1時間休む。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

from engine import hostgate

UA = {"User-Agent": "mmbot-research/0.1", "Content-Type": "application/json"}
MIN_INTERVAL = 2.0
_last: dict[str, float] = {}
_strikes: dict[str, int] = {}

# dRPC の無料の口（鍵なし）。eth_getLogs は1回100ブロックまで。全チェーンで1ホスト扱い（合計0.5回/秒）
RPC = {
    "ethereum": "https://eth.drpc.org",
    "arbitrum": "https://arbitrum.drpc.org",
    "base": "https://base.drpc.org",
    "optimism": "https://optimism.drpc.org",
    "polygon": "https://polygon.drpc.org",
    "bsc": "https://bsc.drpc.org",
    "avalanche": "https://avalanche.drpc.org",
    "gnosis": "https://gnosis.drpc.org",
    # Base の公式の公開口。eth_getBlockReceipts が通る（2026-12-07 確認）。dRPC とは別ホスト
    "base_official": "https://mainnet.base.org",
    # 各チェーンの公開口（2026-12-07 に eth_getBlockReceipts と3時間前の残高が読めることを確認）
    "scroll": "https://rpc.scroll.io", "sonic": "https://rpc.soniclabs.com", "berachain": "https://rpc.berachain.com",
    "gnosis_official": "https://rpc.gnosischain.com", "linea": "https://rpc.linea.build", "unichain": "https://mainnet.unichain.org",
    "ink": "https://rpc-gel.inkonchain.com", "hyperevm": "https://rpc.hyperliquid.xyz/evm", "celo": "https://forno.celo.org",
    "katana": "https://rpc.katana.network", "plasma": "https://rpc.plasma.to", "mantle": "https://rpc.mantle.xyz",
    "soneium": "https://rpc.soneium.org",
    # 2026-12-12 追加（報酬の数え直し用。eth_call だけ使う）
    "monad": "https://rpc.monad.xyz", "worldchain": "https://worldchain-mainnet.g.alchemy.com/public",
    # 2026-12-13 追加（報酬のさかのぼり用。eth_call だけ使う）
    "xlayer": "https://rpc.xlayer.tech", "pharos": "https://rpc.pharos.xyz",
}
MAX_RANGE = 100


class RpcError(Exception):
    pass


def call(chain: str, method: str, params: list, log=print):
    url = RPC[chain]
    host = ".".join(urlparse(url).netloc.split(".")[-2:])
    wait = 5.0
    for _ in range(6):
        hostgate.wait(host, MIN_INTERVAL)  # ほかのプロセスと合わせて間隔を守る
        _last[host] = time.time()
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, body, UA), timeout=90) as r:
                res = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 400:
                try:
                    res = json.loads(e.read())
                except Exception:
                    raise RpcError("HTTP 400")
                raise RpcError(str(res.get("error"))[:200])
            if e.code == 429:
                _strikes[host] = _strikes.get(host, 0) + 1
                if _strikes[host] >= 3:
                    log(f"  [{host}] 制限が3回続いたので1時間休みます")
                    time.sleep(3600)
                    _strikes[host] = 0
                ra = e.headers.get("Retry-After")
                time.sleep(float(ra) if ra and ra.isdigit() else wait)
                wait = min(600, wait * 2)
                continue
            raise RpcError(f"HTTP {e.code}")
        except (urllib.error.URLError, TimeoutError) as e:
            log(f"  [{chain}] {e!r} → {wait:.0f}秒待ち")
            time.sleep(wait)
            wait = min(600, wait * 2)
            continue
        if "error" in res and "rate limit" in str(res["error"]).lower():  # 200 で返る制限も 429 と同じに扱う
            _strikes[host] = _strikes.get(host, 0) + 1
            if _strikes[host] >= 3:
                log(f"  [{host}] 制限が3回続いたので1時間休みます")
                time.sleep(3600)
                _strikes[host] = 0
            time.sleep(wait)
            wait = min(600, wait * 2)
            continue
        _strikes[host] = 0
        if "error" in res:
            raise RpcError(str(res["error"])[:200])
        return res["result"]
    raise RpcError("再試行の上限")


def block_number(chain: str) -> int:
    return int(call(chain, "eth_blockNumber", []), 16)


def block_time(chain: str, n: int) -> int:
    return int(call(chain, "eth_getBlockByNumber", [hex(n), False])["timestamp"], 16)


def get_logs(chain: str, topic0, start: int, end: int, step: int, log=print, address=None, topic1=None):
    """[start, end] を分けて取る。範囲が大きすぎると言われたら半分にする。(logs, 最後に使った幅) を返す。"""
    out, b = [], start
    topics = [topic0] if topic1 is None else [topic0, topic1]
    while b <= end:
        e = min(end, b + step - 1)
        try:
            out += call(chain, "eth_getLogs", [dict({"fromBlock": hex(b), "toBlock": hex(e), "topics": topics}, **({"address": address} if address else {}))], log)
            b = e + 1
        except RpcError as ex:
            if step <= 50:
                raise
            step //= 2
            log(f"  [{chain}] {str(ex)[:80]} → 幅を {step} に")
    return out, step
