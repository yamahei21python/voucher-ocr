"""コマンドライン入口。

コマンドは ``cli/commands/`` 配下に1ファイルずつ置き、登録制で
自動収集する。新コマンド追加はファイル追加だけで済む。

使い方:
  voucher-ocr gui                          GUIを起動
  voucher-ocr route "関西電力"              会社判定だけ試す
  voucher-ocr route --list                 登録簿の一覧
  voucher-ocr detect                       GPUと実行経路の判定
  voucher-ocr ocr 伝票.png [--ensemble]    OCRだけ実行
  voucher-ocr process 伝票.pdf --vendor 関西電力
  voucher-ocr edit-template 伝票.pdf --vendor 関西電力
  voucher-ocr propose-template 伝票.pdf --vendor 新規会社
  voucher-ocr search --vendor 関西電力 --from 2026-11-01 --keyword 電気
  voucher-ocr rebuild-index                正本JSONから検索索引を作り直す
"""

from __future__ import annotations

import argparse
import logging
import sys

from ..errors import VoucherOcrError
from .registry import load_commands

__all__ = ["build_parser", "main"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="voucher-ocr", description="伝票OCRツール")
    parser.add_argument(
        "--data-dir",
        default=None,
        help="データ配置の起点（companies/ と registry.json を置く場所）",
    )
    sub = parser.add_subparsers(dest="command")
    for cmd in load_commands().values():
        sub_parser = sub.add_parser(cmd.name, help=cmd.help)
        if cmd.configure is not None:
            cmd.configure(sub_parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    commands = load_commands()
    cmd = commands.get(args.command or "gui")
    if cmd is None:
        parser.print_help()
        return 2
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    try:
        return cmd.handler(args)
    except VoucherOcrError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("中断しました", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
