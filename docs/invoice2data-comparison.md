# invoice2data との比較

[invoice2data](https://github.com/invoice-x/invoice2data)（MIT）は、
PDF請求書からテキストを抽出し、YAML/JSONテンプレートのキーワードで
会社を判定して正規表現で項目を取り出す、考え方の近いOSS。
コードは流用せず、考え方だけを取り入れて自前実装した。

## 取り入れた点

| invoice2data の仕組み | voucher-ocr での形 |
|---|---|
| regexパーサー（複数パターン、type、group、replace） | `FieldSpec.regex / type / group / replace`。OCR全文に適用。複数パターンは代替として先に当たったものを使い、複数マッチは group（sum/min/max/first/last/join）で集約 |
| staticパーサー | `FieldSpec.static_value`。会社ごとに常に同じ値（支払方法など） |
| linesパーサー（start/end区間、名前付きキャプチャ、types） | `FieldSpec.lines`。明細・税率内訳表を行dictのリストで取る。複数ルール対応 |
| required_fields | `Template.required_fields`。欠けたら要確認理由に入る。未指定なら従来の必須チェック |
| テンプレートの priority / exclude_keywords | 会社判定の登録簿（`VendorEntry.priority / exclude_keywords`）。除外キーワードに当たったら候補から外し、同点は priority で決める |
| options（currency、date_formats、remove_whitespace、replace） | `Template.options`。マッチ前の置換でOCR誤読癖（¥→\ 等）を吸収し、空白除去・明示日付フォーマット・通貨コード除去に対応 |

## 取り入れなかった点（理由）

- **テキスト抽出バックエンドの多様化**（pdftotext / pdfminer / pdfplumber /
  docTR / Google Vision 等の切替）: こちらはテキスト層優先＋RapidOCRで
  日本語伝票に寄せており、エンジン抽象化（`engines/`）で既に差し替え可能。
  バックエンドを増やすより日本語OCRの精度と照合に寄せる方が効く
- **テンプレートのYAML形式と同梱テンプレート集**: こちらは会社フォルダ内の
  JSONが正本で、枠登録GUIや提案器と一体。YAML対応は変換層を足せば済むが、
  現時点で必要性がない。同梱テンプレート集も、日本の取引先は各社固有で
  共有資産になりにくい
- **AIフォールバック／AIテンプレート作成の内蔵**: こちらは提案器
  （`proposer.py`）として分離し、LLM接続は任意・提案は人間確認後に保存、
  という止めどころを守っている。抽出の失敗時に自動でAIへ流す形は、
  伝票の外部送信可否の判断を利用側に残すため入れていない
- **出力形式の多様化**（XML等）: 経理ソフト向けCSVとレコードJSONで足りており、
  エクスポーター登録制で後から足せる
- **ファイルのリネーム機能**: 証憑原本は会社フォルダに保存し、レコードから
  参照する形で代替できている

## こちらにしかない点

- 枠で囲んで教えるテンプレート登録GUIと、提案（ルール/LLM）の人間確認フロー
- 会社判定で人間が修正したら別名を学習する
- 2エンジン照合（RapidOCR × NDLOCR-Lite）と税額検算による要確認の網
- 複数ページPDFの役割判定（表紙を抽出対象から外す等）
- 会社マニュアルの仕分けルール（出典付き）と仕訳案生成
- 伝票ごとの仕分けレコード保存とSQLite検索
- GPU自動判定（CPU / DirectML / CUDA / CoreML）
