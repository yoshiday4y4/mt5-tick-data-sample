# MT5 Tickデータ検証のサンプル

合成したBid/Askから、Tick順序・欠損・M1との整合性を確認し、完成足を
組み立てるPythonサンプルです。アーカイブ形式の時刻変換、同一ミリ秒の
複数Tickの保持、分足集計も含みます。

## テスト方法

Python 3.13で次のコマンドを実行します。

```sh
python -m pip install -r requirements.txt
python -B -m unittest discover -s tests -v
```

テスト用の価格系列はテストコード内で作成します。テストにMT5、
ブローカー口座、実相場データは不要です。検査結果は与えられた入力と
サンプルの時間帯・欠損ルールに対する結果です。

運用環境のデータ取得、保存基盤、正式な品質認定、EA、注文機能は
このサンプルの対象外です。Gitを新規に初期化した場合のコミット前
チェックは [.githooks/README.md](.githooks/README.md) を参照してください。
