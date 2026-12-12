"""route コマンド: 会社判定だけ試す。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ...routing import VendorRouter
from ...storage.companies import CompanyStore
from ..context import settings_from_args
from ..registry import command


def _configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("text", nargs="*")
    parser.add_argument("--text-file")
    parser.add_argument("--list", action="store_true", help="登録簿の一覧")


@command("route", "会社判定だけ試す", configure=_configure)
def run(args: argparse.Namespace) -> int:
    store = CompanyStore(settings_from_args(args))
    registry = store.load_registry()
    if args.list:
        for entry in registry:
            print(entry.id, entry.name, entry.aliases)
        return 0
    if args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8")
    elif args.text:
        text = " ".join(args.text)
    else:
        text = sys.stdin.read()
    result = VendorRouter(registry).route(text)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0
