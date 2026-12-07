# 場所: 海外の大手CEX（Binance、Bybit）

- 更新: 2026-12-07
- 出典: [E010](../../experiments/E010-venue-maker-edge-table.md)、[E008](../../experiments/E008-first-real-scan.md)、[E003](../../experiments/E003-venue-fees.md)、[data-notes](../../data-notes.md)
- **公開データを読むだけ。** 日本で登録されていない所が多く、売買の対象にはしていない。使うかどうかは人間が決める

## 使い道
- 合図のデータ: 価格、約定の向き、資金調達率、OI、清算
- W03 は Binance の公開の資金調達率と価格（12銘柄、2019〜2026年）を使った
- W02 が使った清算と OI も、この種類のデータ

## 取り方
- Binance: 過去の約定・1秒足は公開の配布データ。リアルタイムは `wss://data-stream.binance.vision/ws/<銘柄>@trade`（市場データ専用。`m=true` は売りが攻めた）
- Bybit: 無期限の公開約定

## 分かっていること（E010）
- 一般の手数料で指値を並べると、Binance 先物 −2.2〜−3.3bps、Bybit −1.3〜−3.6bps、Binance 現物 −10.7〜−11.5bps（60秒後、正味）
- 手数料（最下位の段階、公式未確認）: Binance 現物 10bps、先物 2bps、Bybit 2bps

## まだ確かめていないこと
- 清算と OI の過去データを、無料でどこまでさかのぼれるか
