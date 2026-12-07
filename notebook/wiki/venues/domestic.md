# 場所: 国内の取引所（bitbank、bitFlyer、GMO コイン）

- 更新: 2026-12-07
- 出典: [E003](../../experiments/E003-venue-fees.md)、[E005](../../experiments/E005-collector-rate-limits.md)、[data-notes](../../data-notes.md)、[ops/rules.md](../../ops/rules.md)、[W03](../../references/W03-aobathree-visible-vs-takeable-edge-2026.md)

## 位置づけ（2026-12-07）
- **歪みを探す場所としては使わない。** 短い時間の勝負は、こちらと W03 の両方でほぼ全部負けた
- 売買する場所の候補としては、最後に比べる。決めるのは人間
- 収集は 2026-11-24 に全部止めた

## 手数料（E003。※は公式で未確認）
| 場所 | 指値 | 成行 |
|---|---|---|
| bitbank 現物 BTC/JPY | 0%（2026-02-02 にリベート廃止） | 0.10% |
| bitbank 現物 アルト ※ | −0.02% | 0.12% |
| GMO コイン 取引所 現物 ※ | −0.01% | 0.05% |
| bitFlyer Crypto CFD | 0% | 0%（日をまたぐと 0.04%/日、年約15%） |
| bitFlyer Lightning 現物 | 0.01〜0.15% | 同じ |

- W03 の記事では、往復の成行は bitbank 24bps、bitFlyer 20bps、GMO 0bps と書かれている。上の表と合わない所があるので、使うときは公式で確かめる

## 不利な点
- 清算・OI のデータが国内にない。合図は海外のデータになる
- レバレッジは建玉に1日0.04%前後かかる。数日持つ戦略には重い
- 銘柄が少ない。レバレッジは2倍まで
- 手数料0の所には速い業者がいて、手数料の高い所では歪みが手数料で消える

## GMO
- **アクセスしない**（2026-11-23〜、人間の判断。セキュリティ事案の後で警戒しているため）
- クセ: 同じ約定が買い・売り両方で載る（[F004](../../findings/F004-gmo-duplicate-trades.md)）。HTTP 200 でも中身がエラー（[F003](../../findings/F003-gmo-err5003.md)）

## データの取り方
- bitbank: `wss://stream.bitbank.cc`（socket.io 4）。板は whole で置き換え、sequenceId より大きい diff だけ当てる。公式の過去の約定データあり
- 受信の遅れの中央値: bitbank 215〜500ms（時計のずれ込み）
- 時刻: bitbank はエポックms、bitFlyer は ISO（末尾 Z なしだが UTC）
