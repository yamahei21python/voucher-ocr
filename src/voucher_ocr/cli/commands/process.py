"""process コマンド: 伝票1件を処理して仕訳案まで出す。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ...pipeline import VoucherPipeline
from ..context import settings_from_args
from ..registry import command


def _configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file")
    parser.add_argument("--vendor", help="会社名（省略時は自動判定）")
    parser.add_argument("--no-ensemble", action="store_true")
    parser.add_argument("--force", action="store_true", help="重複でも処理する")
    parser.add_argument("--export-format", help="仕訳案の出力形式（既定 generic-csv）")


@command("process", "伝票1件を処理して仕訳案まで出す", configure=_configure)
def run(args: argparse.Namespace) -> int:
    settings = settings_from_args(args)
    if args.export_format:
        settings.export_format = args.export_format
    pipeline = VoucherPipeline(settings=settings)
    path = Path(args.file)
    document, guessed, _ = pipeline.read_and_guess(path)
    vendor = args.vendor or guessed
    if not vendor:
        print(
            "会社名を判定できませんでした。--vendor で指定してください",
            file=sys.stderr,
        )
        return 1
    result = pipeline.process(
        path,
        vendor,
        document=document,
        guessed_vendor=guessed,
        use_ensemble=not args.no_ensemble,
        allow_duplicate=args.force,
    )
    if result.duplicate_of:
        print(
            f"重複のため中止（処理済み: {result.duplicate_of}）。続ける場合は --force",
            file=sys.stderr,
        )
        return 1
    for line in result.log:
        print(line)
    print("抽出結果:", json.dumps(result.fields, ensure_ascii=False))
    if result.journal_entry:
        print(
            "仕訳案（下書き）:",
            json.dumps(result.journal_entry.to_dict(), ensure_ascii=False),
        )
    if result.review_reasons:
        print("要確認:", " / ".join(result.review_reasons))
    return 0
