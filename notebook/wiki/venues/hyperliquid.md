# 場所: Hyperliquid

- 更新: 2026-12-07
- 出典: [E012](../../experiments/E012-hyperliquid-who-earns.md)、[W03](../../references/W03-aobathree-visible-vs-takeable-edge-2026.md)
- こちらがしてよいのは、公開データを読むことだけ。鍵・ウォレット・入金・注文は人間の作業

## なぜ見たか
全約定に買い手と売り手の口座が載っている。CEX では推測するしかない「誰が取っているか」を数えられる。

## 公開 API（鍵なし）
- REST: `POST https://api.hyperliquid.xyz/info`
  - `metaAndAssetCtxs`（銘柄と出来高。`dex` を付けると HIP-3 の市場）、`perpDexs`、`allMids`
  - `recentTrades`（10件だけ）
  - `userFills`、`userFillsByTime`（1回2,000件まで。返る件数が多いほど重い）
  - `userFees`（`userAddRate` 指値、`userCrossRate` 成行）、`clearinghouseState`（資金と持ち高）、`frontendOpenOrders`
- WebSocket: `wss://api.hyperliquid.xyz/ws`。`trades`、`l2Book`。50秒ごとに ping
- 約定の読み方（2026-11-24 に確認）: `users` は [買い手, 売り手]。`side` は攻めた側。`side=B` なら売り手が指値側

## 手数料
- 基本の段階: 指値 1.5bps、成行 4.5bps（こちらでは未確認。W03 も指値 1.5bps と書いている）
- リベートの段階: −0.1〜−0.3bps（大口だけ）
- BTC のスプレッドは 0.16bps（W03）。基本の手数料では、両側の指値で幅を取る形は届かない

## HIP-3（第三者が作った市場）
- xyz: 1日約65億ドル。株の perp（xyz:NVDA など）
- io: 約1.2億ドル、para: 約1,400万ドル。ほかはほぼ0
- 同じ株が複数の市場にある

## 守っていること
- 2秒に1回まで。422 と 429 は倍々で待って再試行。`userFillsByTime` は1ページごとに、返った件数に応じて休む

## クセ
- 口座の一覧に Windows の改行（CR）が混ざると 422 になる。取引所の制限ではない
- BTC の約定の頻度は `recentTrades` と合うが、集めた金額は公表の1日の出来高よりかなり小さい。**理由は未確認**

## 集めてあるデータ
- `lake/trades/hyperliquid/<日付>/`: 上位100銘柄を24時間（約220万件）、101位以下と xyz・io・para の137銘柄を24時間（約244万件、タグ `x_`）。2026-11-24〜25
- コード: `engine/hlcollect.py`、`engine/hlwho.py`、`engine/hlprofile.py`、`engine/hlpaper.py`

## 資金調達率（W03）
BTC は3.5年平均で年率 +13.7%。2026年は +5.6% まで細っている（[G14](../edges/G14-funding-carry.md)）
