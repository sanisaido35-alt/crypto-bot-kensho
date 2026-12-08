# wiki（分かったことを、引ける形で溜める）

- 始めた日: 2026-12-07
- 人も AI も、新しいことを考える前にここを読む。何か分かったら、ここに書く

## ほかのノートとの違い
| 場所 | 並び方 | 中身 |
|---|---|---|
| [experiments/](../experiments/) | 日付の順 | 1回の実験の記録。あとから書き換えない |
| [references/](../references/) | 読んだ順 | 1本の記事・動画の要約 |
| **wiki/** | **題目ごと** | **今、分かっていること。新しいことが分かるたびに書き換える** |

実験や記事は「いつ何をしたか」。wiki は「結局、何が分かっているか」。

## 目次

### 原則（[principles/](principles/)）
| | 一言で |
|---|---|
| [P01](principles/P01-start-from-reason.md) | 「誰が、なぜ払い続けるのか」を言えるものだけ試す |
| [P02](principles/P02-three-tolls.md) | 小さな歪みは、手数料・スプレッド・不利な約定で消える |
| [P03](principles/P03-two-kinds-of-speed.md) | 速さは2種類。約定の速さでは負ける。発見から本番までの速さなら戦える |
| [P04](principles/P04-two-types-of-winning.md) | 勝ち方の型A（大きな流れに乗る）と型B（小さな隙間を広く拾う） |
| [P05](principles/P05-backtest-shrinks.md) | バックテストは本番で縮む。成績は本番だけ |
| [P06](principles/P06-kill-the-big-loss-first.md) | 大負けを先に消す |
| [P07](principles/P07-order-of-checks.md) | 確かめる順番（比べる相手を先に決める） |
| [P08](principles/P08-ride-the-flow.md) | 偏りに逆らうより、流れに乗る方が残った（手がかり2つ、未確認） |
| [P09](principles/P09-only-in-turbulence.md) | 値動きが急に大きいときだけ、歪みが通行料を超える（仮説） |
| [P10](principles/P10-llm-cost.md) | LLM のコストを収益と並べて見る |
| [P11](principles/P11-what-to-give-ai.md) | AI に任せること、任せないこと |
| [P12](principles/P12-legal-lines.md) | やらないこと（法的・安全の線） |

### 儲け方（[edges/](edges/)）
状態の意味: **終わった**＝試して（または他人が試して）だめだった／**保留**＝データ不足で判断できない／**未検証**＝まだ試していない／**他人の実績あり**＝他人は稼いでいるが、こちらは未確認

| | 儲け方 | 状態 | 根拠 |
|---|---|---|---|
| [G01](edges/G01-passive-touch-mm.md) | 最良気配に並ぶだけのMM（国内・大手CEX） | 終わった | 自分 |
| [G02](edges/G02-follow-overseas-flow-maker.md) | 海外の攻めの向きに合わせた片側指値 | 終わった | 自分 |
| [G03](edges/G03-thin-market-small-mm.md) | 薄い市場の小口MM（Hyperliquid） | 終わった | 自分 |
| [G04](edges/G04-copy-winning-accounts.md) | 勝っている口座をまねる（CEX） | 終わった | 自分 |
| [G05](edges/G05-xemm.md) | XEMM | 終わった | 他人 |
| [G06](edges/G06-lead-lag.md) | リードラグ | 終わった | 自分＋他人 |
| [G07](edges/G07-cross-venue-arb.md) | 国内の取引所間の裁定 | 終わった | 他人 |
| [G08](edges/G08-price-only-prediction.md) | 値段だけからの予測（機械学習、テクニカル） | 終わった | 他人 |
| [G09](edges/G09-contrarian-averaging.md) | 行き過ぎを拾う逆張り | 終わった | 他人 |
| [G10](edges/G10-funding-overheat.md) | 資金調達率が高いときのショート | 終わった（逆向きは未検証） | 他人 |
| [G18](edges/G18-symbol-selection.md) | 上がっている銘柄を選んで買う | 終わった | 他人 |
| [G19](edges/G19-atomic-dex-arb-base.md) | 同じ取引の中で完結する DEX 裁定（Base と小さいチェーン13個） | 終わった | 自分 |
| [G12](edges/G12-onchain-liquidation-racing.md) | オンチェーンの清算を自分でやる | 終わった（E014） | 自分 |
| [G11](edges/G11-liquidation-trend-follow.md) | 清算と OI を合図に流れに乗る | 未検証（他人の実績あり、2021） | 他人 |
| [G13](edges/G13-onchain-small-gaps.md) | オンチェーンの小さな隙間を広く拾う | 他人の実績あり（こちらは検証中、E013） | 他人 |
| [G14](edges/G14-funding-carry.md) | 資金調達率を受け取る | 未検証 | 他人（机上） |
| [G15](edges/G15-daily-ma-switch.md) | 日足の移動平均で持つ／持たない | 未検証 | 他人（ペーパー） |
| [G16](edges/G16-stock-perp-off-hours.md) | 株の perp の時間外のずれ | 未検証（根拠なし） | 自分の案 |
| [G17](edges/G17-short-term-feature-quoting.md) | 特徴量で指値の値段を決める（短期） | 未検証（特徴量が非公開） | 他人 |

数: 終わった 11、保留 1、未検証・他人の実績あり 6（2026-12-07）

### 場所（[venues/](venues/)）
- [国内の取引所](venues/domestic.md)（bitbank、bitFlyer、GMO）
- [Hyperliquid](venues/hyperliquid.md)
- [海外の大手CEX](venues/overseas-cex.md)（Binance、Bybit。公開データだけ）
- [オンチェーン](venues/onchain-rpc.md)（無料の公開 RPC）

### 測り方（[methods/](methods/)）
- [指値側の取り分（マークアウト）](methods/markout.md)
- [ペーパーの約定の判定](methods/paper-fill-model.md)
- [統計の落とし穴](methods/stat-pitfalls.md)

### そのほか
- [落とし穴の一覧](pitfalls.md)（技術的なつまずき、人に直されたこと）
- [人と情報源](people.md)
- [まだ分からないこと](open-questions.md)

## 書き方の決まり
1. **1ページ1題目。** 長くなったら分ける
2. **頭に必ず書く**: 状態（儲け方のページ）、更新日、出典（実験・記事へのリンク）
3. **儲け方のページには「誰から取るか」を書く。** 書けないものは、根拠なしと明記する（[P01](principles/P01-start-from-reason.md)）
4. **だめだったものを消さない。** 「終わった」にして、なぜだめか、再び開ける条件を書く
5. **数字には条件を書く**: どのデータ、どの期間、誰の検証か
6. **自分で確かめたことと、他人が言っていることを分ける**
7. **事実と想像を分ける。** 想像には「仮説」「未確認」と書く
8. 新しいページを作ったら、この目次に足す
9. 記事の文章はそのまま写さない。自分の言葉でまとめる

## いつ書くか
- 実験が終わったら: experiments/ に記録 → 関係する wiki のページを書き換える
- 記事を読んだら: references/ に要約 → 関係する wiki のページを書き換える
- つまずいたら: [pitfalls.md](pitfalls.md) に1行
- 人に直されたら: [pitfalls.md](pitfalls.md) の下の表に1行
