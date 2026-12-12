# Contributing

## 開発環境

```bash
pip install -e ".[dev]"        # pytest / ruff / mypy
pip install -e ".[ocr,gui]"    # 実OCRとGUIを試す場合
```

## チェック（push前に全て通す）

```bash
ruff check src tests
ruff format --check src tests   # 整形は ruff format src tests
mypy
python -m pytest tests -q
```

CI（GitHub Actions）でも同じチェックが Windows / Ubuntu ×
Python 3.10〜3.12 で回ります。

## 拡張の入口

- 新CLIコマンド: `src/voucher_ocr/cli/commands/` に1ファイル追加し、
  `@command("名前", "説明", configure=...)` で登録する
- 新しい画面部品: `src/voucher_ocr/gui/widgets.py` に部品を足し、
  `gui/app.py` で組み立てる。業務処理は `gui/controller.py` 経由で
  pipeline だけを呼ぶ
- OCRエンジン・抽出方式・エクスポーター・提案器は各レジストリへ登録する

## 設計原則

- 1ファイル = 1社分。申請・確定は人間が行い、自動確定しない
- テンプレート案は自動保存しない。人間が確認して初めて正本になる
- 既定で外部送信しない。LLM接続は利用者が明示的に注入した場合のみ
- 正本はJSON/CSV、SQLite索引などは再構築可能な派生物
