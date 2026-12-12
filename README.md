# voucher-ocr

伝票OCRツール。会社判定ルーティング＋テンプレート抽出＋検算＋
仕訳案（下書き）出力を、すべてローカルで完結させる。

前提: **1ファイル = 1社分**。複数社混在PDFの分割は対象外。
申請・確定は人間が行う前提で、このツールは自動確定しない。

## できること

- PDF/画像をドラッグ&ドロップすると、会社名候補を読み取って表示
  （テキスト層があれば優先し、無ければOCR）
- 会社判定は型付き判定（vendor_id + confidence + fallback）。
  会社名・別名・キーワード・登録番号で照合し、人間が修正したら
  元の候補を別名として学習する
- 新規の会社はフォルダとテンプレート雛形を自動作成。
  テンプレート案（ルールベース／LLM提案）を枠登録エディタに
  「案」として表示し、人間が確認・修正して初めて保存する
- テンプレート抽出はラベル方式と領域（枠）方式に加え、regex方式
  （複数パターン・型変換・集約）、static方式（固定値）、lines方式
  （明細・税率内訳表）に対応。必須項目・抽出オプションも会社ごとに指定可。
  複数ページPDFは表紙/請求書/明細/領収書の役割判定で振り分け、
  表紙は既定で抽出対象から外す
- 読み取り失敗を捕まえる網は3重: 2エンジン照合
  （RapidOCR × NDLOCR-Lite の数字一致）、税額検算（10%/8%）、
  必須項目チェック。引っかかれば「要確認」理由付きで保存
- 同じ内容のファイル（sha256一致）は重複警告
- 抽出結果から仕訳案（下書き）を生成し、汎用CSVで出力。
  勘定科目・税区分は会社テンプレートの既定値を使う
- 伝票1件ごとの仕分け結果をレコードとして保存し、SQLite索引で
  取引先・日付・金額・科目・キーワード検索できる（経理ソフトで
  過去分を検索しなくても手元で確認できる）
- レイアウト推定: OCR項目に見出し/表セル/ヘッダー等の領域種別を付け、
  読み順（段組み・縦書き対応）で並べ替える。明細表は行・列クラスタリングで
  セル格子化でき、構造を保ったMarkdown出力も可能。傾き補正の前処理付き
- GPU自動判定: CPU / DirectML（Intel・AMD内蔵）/ CUDA（NVIDIA）/
  CoreML を判定し、初回実測で一番速い経路を選ぶ（同じモデルで
  比べるので精度は落とさない）

## インストール

コア（判定・抽出・検算・保存・仕訳案）は標準ライブラリのみ。
OCR実機とGUIは任意依存として分離してある。

```bash
pip install -e ".[ocr,gui]"   # RapidOCR + PDF処理 + GUI（ドラッグ&ドロップ）
```

会社PC（Windows）での ONNX Runtime は排他なので1つだけ入れる:

```
CPUのみ       : pip install rapidocr onnxruntime
Intel/AMD内蔵 : pip install rapidocr onnxruntime-directml
NVIDIA搭載    : pip install rapidocr onnxruntime-gpu
```

2エンジン照合の相手 NDLOCR-Lite は任意。未導入なら単独判定に落ちる。

## 使い方

```bash
voucher-ocr gui                                   # GUIを起動
voucher-ocr route "関西電力"                       # 会社判定だけ試す
voucher-ocr route --list                          # 登録簿の一覧
voucher-ocr detect                                # GPUと実行経路の判定
voucher-ocr ocr 伝票.png --ensemble               # OCRだけ実行（照合付き）
voucher-ocr process 伝票.pdf --vendor 関西電力     # 処理して仕訳案まで出す
voucher-ocr propose-template 伝票.pdf --vendor 新規会社  # テンプレート案を表示（保存しない）
voucher-ocr edit-template 伝票.pdf --vendor 関西電力     # 枠登録エディタ
voucher-ocr search --vendor 関西電力 --from 2026-11-01 --keyword 電気
voucher-ocr rebuild-index                # 正本JSONから検索索引を作り直す
```

`--data-dir` でデータ配置の起点を指定できる（既定はカレント）。

### GUIの流れ

1. PDF/画像をドラッグ&ドロップ
2. 会社名候補が入力欄に入るので、確認・修正する
3. 「OK（この会社で処理）」で保存・抽出・検算・仕訳案出力まで実行
4. 新規の会社では「テンプレート登録（枠で囲む）」を押すと、
   テンプレート案が破線の枠で表示される。確認して
   「提案を採用して保存」を押すか、枠を囲み直して修正する。
   **案は自動保存されない**

### データ配置

```
<data-dir>/
  registry.json             会社判定の登録簿（別名の学習もここ）
  companies/
    ledger.csv              全会社共通の台帳
    journal.csv             仕訳案（下書き）の追記先
    index.db                検索インデックス（SQLite、正本JSONから再構築可能）
    <会社名>/
      template.json         抽出テンプレート＋科目・税区分の既定値
      inbox/                取り込んだ伝票原本
      results/              抽出結果JSON（仕訳案含む）
      crops/                テンプレート枠の見本切り抜き
```

教えた内容は人間が直接読める JSON / CSV に残る。担当者が変わっても、
AIが入れ替わっても引き継げる形にしている。

### 会社テンプレートの例

```json
{
  "schema_version": 1,
  "vendor": "関西電力",
  "total_label": "合計金額",
  "tax_label": "消費税",
  "fields": [
    {"name": "合計金額", "parser": "region", "label": "合計金額",
     "region": [0.64, 0.51, 0.95, 0.62], "page": "請求書"}
  ],
  "accounting": {
    "debit_account": "水道光熱費",
    "credit_account": "未払金",
    "tax_category": "課税仕入10%",
    "summary_template": "{vendor} 電気料金"
  }
}
```

`fields[].page` は見るページの指定: `"any"`（既定、表紙は除外）/
`"first"` / `"last"` / 役割名（`"請求書"` など）。

## 構成

```
src/voucher_ocr/
  __init__.py      公開API
  config.py        設定
  errors.py        例外の統一
  domain/          データ型（document / template / vendor / results）
  reading/         読み取り（reader / roles / layout / preprocess / engines）
  extraction/      確定抽出（primitives / extractors / fields / tables / generic）と提案（proposal）
  routing.py       会社判定
  accounting/      仕分けルール・検算・仕訳案・出力
  storage/         会社フォルダ・登録簿・台帳・レコード検索
  pipeline.py      処理の流れ（GUI/CLI はここだけを呼ぶ）
  cli/             コマンドライン入口（commands/ に1ファイル1コマンド、登録制）
  gui/             メイン画面（widgets/state/controller/app）と
                   枠登録エディタ（editor/: window/layers/geometry）
tests/             pytest（OCR実機なしで回る単体テスト中心）
```

依存は一方向: gui/cli → pipeline → 各層 → domain/config。
レイアウト推定（見出し/表セル等）は汎用的な文書理解のメタデータで、
提案・構造Markdown・読み順の材料。テンプレート枠は
会社固有の正本であり、レイアウト推定で抽出対象を除外・制限しない。

## 拡張方法

### OCRエンジンを差し替える・足す

`reading/engines/base.py` の `OcrEngine` プロトコル
（`recognize` / `recognize_text`）を満たすクラスを書き、
`VoucherPipeline(engine=...)` に渡す。座標を返せないエンジンは
box が空の `OcrItem` を返してよい（領域抽出は効かないが照合は使える）。

### 抽出方式を足す

`extraction.Extractor` プロトコルを満たすクラスを書き、
`register_extractor("方式名", ...)` で登録する。
`FieldSpec.parser` がそのキーになる。

### テンプレート提案にLLMを使う

既定はルールベース提案（ラベル検出から枠・ラベル案と科目候補を作る。
外部送信なし）。LLM提案は任意の追加実装で、`LlmTemplateProposer`
に接続用 callable を注入する:

```python
from voucher_ocr.extraction.proposal import LlmTemplateProposer, LlmRequest

def my_client(request: LlmRequest) -> str:
    # request.prompt と request.image_paths（伝票のページ画像）を
    # ローカルVisionモデル or 外部APIへ渡し、応答テキストを返す。
    # 画像を外部送信するかどうかは利用者の判断。
    ...

proposal = pipeline.propose_template(path, vendor,
                                     proposer=LlmTemplateProposer(my_client))
```

設計上の要点:

- LLMへの入力は **伝票画像＋OCR結果（文字＋座標）の両方**。
  画像はレイアウト・表構造・印影などの文脈理解に使う
- LLMの出力は座標の直接生成ではなく、**「OCR項目のどれがどの
  フィールドか」の対応付け（item_id）**を基本とし、枠座標は
  OCR項目の座標から導出する（座標の幻覚防止）。座標を直接
  指定してきた場合は確信度を下げて「要確認」として明示する
- 提案は「案」であり、枠登録エディタで人間が修正・確認して
  初めて保存される。自動保存はしない
- ローカルVisionモデルに接続すれば外部送信なしでも使える。
  LLMは必須依存ではない

### 経理ソフト向けの出力形式を足す

仕訳案（`journal.JournalEntry`）の生成と出力は分離してある。
freee / マネーフォワード / 弥生などの個別形式は、
`exporters.JournalExporter` プロトコルを満たすクラスを書き、
`register_exporter("freee", ...)` で登録すれば追加できる。
`Settings(export_format="freee")` で切り替える。

出力されるのは下書きであり、経理ソフトへの取込・申請・確定は
人間が行う。勘定科目・税区分が未設定の会社は、勝手に決めず
仕訳案に「要確認」として残る。

### 科目判定を賢くする

今は会社テンプレートの既定値を使う（会社ごとに科目が決まる想定）。
品目や金額で科目を分けたくなったら `journal.JournalBuilder` に
ルールを足す。抽出側・出力側には影響しない。

### 過去の伝票を検索する

処理した伝票は1件ごとにレコード化される（取引日、取引先、合計金額、
税額、税区分、勘定科目、摘要、証憑ファイル参照、OCR生テキスト、
照合・要確認状態、処理日時）。正本は会社フォルダの `results/*.json` で、
`companies/index.db`（SQLite）は検索用の索引という位置づけ。
索引が壊れたら消して `voucher-ocr rebuild-index` で正本から作り直せる。

```bash
voucher-ocr search --vendor 関西電力
voucher-ocr search --from 2026-11-01 --to 2026-11-30 --amount-min 10000
voucher-ocr search --account 水道光熱費 --keyword 電気
voucher-ocr search --needs-review        # 要確認だけ
voucher-ocr search --json                # JSON出力
```

キーワードは摘要・OCR生テキスト・取引先への部分一致。
GUI検索は将来拡張で、接続点は `VoucherPipeline.search_records()`。

## 開発

```bash
pip install -e ".[dev]"
ruff check src tests
ruff format --check src tests   # 整形は ruff format src tests
mypy
python -m pytest tests -q
```

CI（GitHub Actions）でも同じチェックが Windows / Ubuntu ×
Python 3.10〜3.12 で回る。詳細は [CONTRIBUTING.md](CONTRIBUTING.md)。

OCR実機なしで回る単体テスト中心（ルーター、抽出、ページ役割判定、
検算、照合、保存、仕訳案、エクスポーター、提案、パイプライン全体を
フェイクエンジンで確認）。動作確認用の最小サンプルは
[samples/](samples/README.md) にある。

### GUI画面・CLIコマンドを足す

- CLI: `src/voucher_ocr/cli/commands/` に1ファイル追加し、
  `@command("名前", "説明", configure=...)` で登録するだけ。
  入口側の分岐表は編集不要
- GUI: 部品は `gui/widgets.py` に足し、`gui/app.py` で組み立てる。
  状態は `gui/state.py`、入力イベントと pipeline の橋渡しは
  `gui/controller.py`。業務処理は pipeline だけを呼ぶ
- 枠登録エディタの描画は `gui/editor/layers.py`、座標変換は
  `gui/editor/geometry.py` に分かれている

## 注意

- RapidOCR は PP-OCRv6 日本語モデルを使う。PP-OCRv5 には日本語モデルが無い
- NDLOCR-Lite は ¥ 記号を「\」と読む癖がある（照合は数字だけを見るので影響なし）
- 自作伝票での実測が前提。実物伝票（感熱紙・手書き・印影重なり等）では
  精度が落ちる前提で、要確認の網で拾う設計にしている

## 会社マニュアルとの紐づけ（rules）

マニュアルの仕分け基準を「条件（取引先/キーワード/金額）→ 勘定科目・税区分」
のルールに構造化し、各ルールに出典（章・ページ）を持たせる。
判定時は理由と出典を提示し、一致しなければ要確認に残す。
マニュアル改訂時はルール側を更新し、過去レコードとの差分も確認できる。

## ドキュメント

- [項目の意味](docs/fields.md) — 各項目がどこから来て何に使われるか
- [システム構成](docs/architecture.md) — モジュール責務、設計原則、データ配置
- [会社マニュアルとの紐づけ](docs/manual-rules.md)
- [設計判断](docs/design-notes.md) — 競合が起きない構成の考え方
