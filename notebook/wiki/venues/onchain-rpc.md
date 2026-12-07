# 場所: オンチェーン（無料の公開 RPC）

- 更新: 2026-12-07
- 出典: [E011](../../experiments/E011-liquidation-competition-map.md)、[R002](../../references/R002-aikawa-crypto-agent-diary.md)、[W04](../../references/W04-aikawa-llm-crypto-bot-2026.md)
- こちらがしてよいのは読むことだけ。鍵・ウォレット・送金・取引の送信は人間の作業

## 分かっていること（E011）
- dRPC（鍵なし）: 1回100ブロックまで。0.5回/秒で使った
- 取れた: Ethereum 72時間、Optimism・Polygon・Avalanche 24時間、Arbitrum 6時間
- 取れなかった: Base・Gnosis（タイムアウト）、BSC（再試行の上限）
- Base の30日（約1,300万ブロック）は、この制限では現実的に取れない
- 値段は DefiLlama の現在価格で換算した
- Base の公式の公開口（mainnet.base.org）は `eth_getBlockReceipts` が通る。1ブロック約170KB、0.3秒（2026-12-07、[E013](../../experiments/E013-onchain-wallet-reading.md)）。Optimism の公式口は 403 で不可
- コード: `engine/chain.py`、`engine/liqmap.py`、`engine/liqvalue.py`

## 他人の話
- R002: 無料の RPC は30分足らずで約300回断られた。ペーパー側のキャッシュ命中は約6%
- W04: 約90チェーン、1日1.8億件を見ている。RPC の呼び出しを減らす仕組みが要る
- R002: プロトコルを総当たりで調べ、「誰がどう稼いでいるか」を確かめている（詳しくは手元の R002）

## クセ
- Venus（Ethereum）の vUSDC_Core は返済額の桁がおかしかった（読み方が合っていない）。除外した
