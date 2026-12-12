# システム構成

## 処理の流れ

```
PDF/画像をドラッグ&ドロップ
  → 読み取り（テキスト層優先、なければOCR）
  → 会社判定（vendor_id + confidence + fallback）
  → 人間が会社名を確認・修正（修正は別名として学習）
  → テンプレート抽出（枠/ラベル、ページ役割で振り分け）
  → 検証（2エンジン照合、税額検算、重複チェック）
  → 仕訳案生成（マニュアルルール／会社既定値、未設定は要確認）
  → 出力（台帳CSV、経理ソフト向けエクスポーター、レコード保存）
  → 人間が確認して申請・確定（ツールは自動確定しない）
```

## モジュールと責務

| モジュール | 責務 | 拡張方法 |
|---|---|---|
| domain / config / errors | データ型・設定・例外 | 項目追加はここから |
| reading | PDF/画像読み取り、ページ役割、レイアウト推定、傾き補正、OCRエンジン | `OcrEngine` Protocolを実装 |
| routing | 会社判定 | ルール→分類モデルへ置換可能 |
| extraction | 確定抽出（primitives/extractors/fields/tables）とテンプレート提案。推定に依存しない | `register_extractor` / `TemplateProposer` |
| accounting | マニュアル仕分けルール、検算、仕訳案、経理ソフト向け出力 | ルール追加、`register_exporter` |
| storage | 会社フォルダ、登録簿、台帳、レコード保存とSQLite検索 | 検索条件の追加 |
| pipeline | 処理の流れ。GUI/CLIはここだけを呼ぶ | 手順の組み替え |
| gui | メイン画面（widgets/state/controller/app）と枠登録エディタ（editor/window・layers・geometry）。tkinter依存はここに閉じる | 部品追加は widgets、組み立ては app |
| cli | コマンドライン入口。commands/ に1ファイル1コマンドの登録制 | ファイル追加＋`@command` 登録のみ |

依存は一方向（gui/cli → pipeline → 各層 → domain/config）。
特に extraction 層は reading 層を import しない（確定抽出が
レイアウト推定に依存しないことの構造保証）。正準ページ
（座標系・読み順・正準テキスト）の生成は reading 層だけが行う。
コアは標準ライブラリのみで、OCR・PDF・GUIは任意依存。
詳細な設計判断は [design-notes.md](design-notes.md) を参照。

## レイアウト推定とテンプレート枠の関係

競合しないよう、役割を分けている。

- **レイアウト推定**（見出し/本文/表セル/ヘッダー/フッター/縦書き）は
  汎用的な文書理解のメタデータ。テンプレート提案、構造Markdown、
  読み順の材料として使う。Key-Value発見は抽出の原始操作側にある
- **テンプレート枠（領域）抽出**は会社固有の正本。レイアウト推定の
  結果で抽出対象を除外・制限しない。推定が外れても枠抽出は影響を受けない
- 枠登録エディタでは、登録済み枠（実線・色付き）、提案（破線・橙）、
  レイアウト推定（点線・灰、既定非表示で切替可）を区別して表示する

## 設計原則

- **1ファイル = 1社分**。複数社混在PDFの分割は対象外
- **自動確定しない**。仕訳案は下書きまで、申請・確定は人間
- **案は自動保存しない**。LLM/ルールの提案は人間が確認して初めて正本になる
- **正本と派生物を分ける**。JSONレコードとテンプレートが正本、
  SQLite索引やCSVは再構築可能な派生物
- **失敗を捕まえる網を重ねる**。2エンジン照合、税額検算、
  必須項目、重複チェック。引っかかれば理由付きで要確認
- **判定には理由を付ける**。会社判定も科目判定も、根拠（手がかり・
  マニュアル出典）を提示する

## データ配置

```
companies/
  <会社名>/
    template.json   テンプレート（枠・ラベル・科目既定値）
    crops/          枠の見本切り抜き
    inbox/          処理した証憑原本
    results/        抽出・仕分けレコード（正本JSON）
  ledger.csv        全会社共通の台帳
  index.db          検索用SQLite索引（再構築可能）
registry.json       会社判定の登録簿（別名含む）
```

## 開発チェック

```bash
pip install -e ".[dev]"
ruff check src tests
ruff format --check src tests
mypy
python -m pytest tests -q
```

CI（`.github/workflows/ci.yml`）で Windows / Ubuntu ×
Python 3.10〜3.12 の同じチェックを回す。
