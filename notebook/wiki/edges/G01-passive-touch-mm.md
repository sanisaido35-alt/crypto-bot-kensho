# G01: 最良気配に並ぶだけのMM（国内・大手CEX）

- 状態: **終わった**
- 型: 人が増えると減る
- 誰から取るつもりだったか: 急いで成行を出す人。実際は、こちらが速い人に取られた
- 更新: 2026-12-07
- 出典: [E006](../../experiments/E006-passive-maker-edge.md)、[E009](../../experiments/E009-paper-f006-vs-plain.md)、[E010](../../experiments/E010-venue-maker-edge-table.md)、[F001](../../findings/F001-moomoo-fee-kills-mm.md)

## 分かっていること
- 国内3社6銘柄（E006、2026-11-22）: bitbank・GMO BTC はリベートをもらっても −1.7〜−4.1bps。bitFlyer CFD はほぼ0（小口では −0.2bps）
- 大手CEX 36組（E010、Binance 現物・先物、Bybit、bitbank）: 手数料を引いてプラスは0組。出来高が小さい銘柄ほど良い、という傾向もない
- ペーパー（E009、bitbank ETH）: 約定は −6bps 前後で狩られた
- moomoo 米国株は手数料だけで無理（F001）

## なぜだめか
約定するのは、値段がこちらに不利に動くとき。勝っている指値側は、リベートの段階か、危ないときに引っ込める速さを持っている。どちらもこちらにはない（[P02](../principles/P02-three-tolls.md)）。

## 再び開ける条件
- 次の動きを読む手がかりが見つかったとき（[G17](G17-short-term-feature-quoting.md)）
- 手数料の段階が変わったとき
