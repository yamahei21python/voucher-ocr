# サンプル

動作確認用の最小サンプル。実在の会社・金額ではありません。

- `sample-voucher.txt` — OCR後テキストの例（会社判定の試行用）
- `sample-template.json` — テンプレートの例（ラベル方式＋科目既定値）
- `sample-registry.json` — 会社判定の登録簿の例

試し方:

```bash
mkdir -p /tmp/voucher-sample
cp samples/sample-registry.json /tmp/voucher-sample/registry.json
voucher-ocr --data-dir /tmp/voucher-sample route --text-file samples/sample-voucher.txt
# → サンプル商事 と判定される
```

テンプレートの項目の意味は `docs/fields.md` を参照してください。
実物伝票での確認は、会社PCでGUIを起動してドラッグ&ドロップするのが
一番確実です。
