"""gui コマンド: GUIを起動する。"""

from __future__ import annotations

import argparse

from ..context import settings_from_args
from ..registry import command


@command("gui", "GUIを起動")
def run(args: argparse.Namespace) -> int:
    from ...gui.app import run_gui

    run_gui(settings_from_args(args))
    return 0
