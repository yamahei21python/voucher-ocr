"""テンプレート系コマンド: 提案表示と枠登録エディタ。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ...pipeline import VoucherPipeline
from ...storage.companies import CompanyStore
from ..context import settings_from_args
from ..registry import command


def _configure_propose(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file")
    parser.add_argument("--vendor", required=True)


@command(
    "propose-template",
    "テンプレート案を表示（保存しない）",
    configure=_configure_propose,
)
def propose(args: argparse.Namespace) -> int:
    pipeline = VoucherPipeline(settings=settings_from_args(args))
    proposal = pipeline.propose_template(Path(args.file), args.vendor)
    print(json.dumps(proposal.to_dict(), ensure_ascii=False, indent=2))
    print(
        "# これは案です。保存は枠登録エディタで確認してから行ってください",
        file=sys.stderr,
    )
    return 0


def _configure_edit(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file")
    parser.add_argument("--vendor", required=True)


@command("edit-template", "枠登録エディタを開く", configure=_configure_edit)
def edit(args: argparse.Namespace) -> int:
    import tkinter as tk

    from ...gui.editor import open_template_editor

    settings = settings_from_args(args)
    store = CompanyStore(settings)
    store.ensure_company(args.vendor)
    root = tk.Tk()
    root.withdraw()
    editor = open_template_editor(root, store, settings, Path(args.file), args.vendor)
    editor.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()
    return 0
