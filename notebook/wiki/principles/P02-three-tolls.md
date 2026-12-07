# P02: 小さな歪みは3つの通行料で消える

- 種類: 原則
- 更新: 2026-12-07
- 出典: [W03](../../references/W03-aobathree-visible-vs-takeable-edge-2026.md)、[E006](../../experiments/E006-passive-maker-edge.md)、[E009](../../experiments/E009-paper-f006-vs-plain.md)、[E010](../../experiments/E010-venue-maker-edge-table.md)、[E012](../../experiments/E012-hyperliquid-who-earns.md)

## 中身
見えている歪みから、次の3つが先に引かれる。
1. **手数料**（取引所の取り分）
2. **スプレッド**（MM の取り分）
3. **不利な約定**（速い人の取り分）。指値は、有利なときは約定せず、不利なときだけ約定する

「見えているエッジ」と「取れるエッジ」は別物。

## 数字
| どこで | 見えていた | 取れた |
|---|---|---|
| bitbank・GMO・bitFlyer の最良気配（E006） | リベート −2bps | 約定後に狩られて −2〜−4bps |
| 大手CEX 36組（E010） | — | 正味プラスは0組 |
| bitbank ETH、海外の流れに合わせた片側指値（E008→E009） | +1.9〜3.3bps | 入り +2bps、決済 −4bps |
| Hyperliquid 薄い17銘柄（E012） | 約定の瞬間 +5.3bps | 手数料と逆行を入れて −12.9bps |
| XEMM bitbank→GMO（W03） | +5〜6bps | 約定の瞬間で −0.8〜−2.4bps |
| 国内の取引所間の裁定（W03） | 1週間で4,478回 | 見えていた利益の約1/24 |

## 使い方
- 1回の幅が数bpsの案は、通行料を全部引いてから考える
- 指値の案は、**自分の約定が起きた瞬間**で測る（[methods/markout](../methods/markout.md)）
