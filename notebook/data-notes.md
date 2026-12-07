# データとAPIのメモ

## 保存形式（[collect.py](../collect.py)）
- `data/<取引所>/<銘柄>/<UTC日付>_book.jsonl`：1行 = 板のスナップショット（上位20段）。`t` は受信時刻（ms）
- `data/<取引所>/<銘柄>/<UTC日付>_trades.jsonl`：1行 = 1約定。`t` は取引所の約定時刻、`recv` は受信時刻
- 日付は **UTC**。日本時間の朝9時に切り替わる

## 時刻の表記
- bitbank: エポックms（数値）
- GMO: ISO形式、末尾 `Z`
- bitFlyer: ISO形式、末尾 `Z` なしだが UTC

## 取れている期間
| 期間（UTC） | 取引所 | 備考 |
|---|---|---|
| 2026-11-19 05:52〜05:54 | 3社 | テスト |
| 2026-11-22 00:46〜10:45 | 3社 | 1回目、全社 0.5回/秒 |
| 2026-11-22 10:46〜23:52 | 3社 | 2回目、GMO 0.25回/秒 |
| 2026-11-22 23:5x〜2026-11-24 08:08 JST | bitbank、bitFlyer | 3回目、GMO 停止。2026-11-24 にオーナー判断で全収集を停止（国内MMの検証を終えたため） |

切り替えのたびに1分前後の空白がある。

## 板の間隔（中央値）
- bitbank: 約13秒（3銘柄 × 板・約定で6リクエストを順番に回すため）
- bitFlyer: 約4秒
- GMO: 8秒 → 16秒（2回目以降）

## クセ
- GMO: 同じ約定が買い・売り両方で載る（[F004](findings/F004-gmo-duplicate-trades.md)）。HTTP 200 でも中身がエラーのことがある（[F003](findings/F003-gmo-err5003.md)）
- 約定の取りこぼし：1回の取得で返ってきた分が全部新しいときは、間に取りこぼした可能性がある。ログの「取りこぼし疑い」の回数で見る
- 最初の取得では過去分がまとめて入る

## リアルタイム受信（[engine/live.py](../engine/live.py)、2026-11-23〜）
- bitbank: `wss://stream.bitbank.cc`（socket.io 4）。部屋 `transactions_eth_jpy`、`depth_whole_eth_jpy`、`depth_diff_eth_jpy`。板は whole で置き換え、sequenceId より大きい diff だけ当てる（公式手順）
- Binance: `wss://data-stream.binance.vision/ws/ethusdt@trade`（市場データ専用）。`m=true` は売りが攻めた
- 受信の遅れ（手元 − 取引所時刻）: bitbank 約定 中央値 215〜500ms、Binance −54ms。PCの時計のずれを含む
- ペーパートレードの記録: `paper/fills_*.csv`、`snap_*.csv`、`mid_*.csv`、`health_*.csv`
