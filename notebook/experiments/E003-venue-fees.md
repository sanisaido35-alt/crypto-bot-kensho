# E003: MMができる場所の手数料調査

- 日付: 2026-11-15〜19
- 判定: 支持（moomooは不可、国内暗号資産取引所には maker 0%以下がある）
- 関連: F001

## 仮説
MMは maker 手数料で生死が決まる。moomooは高すぎ、国内暗号資産取引所には余地がある。

## やり方
各社の手数料ページ・比較記事を確認。

## 結果

| 場所 | maker | taker | 出典の確かさ |
|---|---|---|---|
| moomoo 米国株 ベーシック | +0.132% (13.2bps) | 同じ | 公式 |
| moomoo 米国株 アドバンス | $0.0055/株、最低$1/注文 | 同じ | 公式 |
| bitbank 現物 BTC/JPY | 0%（2026-02-02にリベート廃止） | 0.10% | 公式ブログ |
| bitbank 現物 アルト | −0.02% | 0.12% | 比較サイト（要公式確認） |
| GMOコイン 取引所 現物 | −0.01% | 0.05% | 比較サイト（要公式確認） |
| bitFlyer Crypto CFD | 0% | 0% | 公式（日をまたぐと0.04%/日） |
| bitFlyer Lightning 現物 | 0.01〜0.15% | 同じ | 公式 |

- moomoo（日本）のOpenAPIは米国株向け。OpenD経由、ペーパートレード可

出典:
- https://www.moomoo.com/jp/support/topic7_184
- https://bitbank.cc/blog/articles/726061459
- https://www.fxnav.net/cryptocurrency_fees/
- https://bitflyer.com/ja-jp/commission

## 限界・気になる点
- bitbankアルトとGMOは公式ページで未確認
- 海外取引所（Binance、Bybit等）は日本で登録されていないところが多く、対象外にした

## 次にやること
GMO・bitbankの手数料を公式で確認する（[backlog](../backlog.md)）
