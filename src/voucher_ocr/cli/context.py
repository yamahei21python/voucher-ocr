"""CLIコマンド共通の文脈（設定の組み立て）。"""

from __future__ import annotations

import argparse

from ..config import Settings


def settings_from_args(args: argparse.Namespace) -> Settings:
    """共通引数 ``--data-dir`` から設定を作る。"""
    return Settings.from_env(args.data_dir)
