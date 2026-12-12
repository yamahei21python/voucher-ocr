"""CLIコマンドの登録制レジストリ。

新コマンドは ``cli/commands/`` に1ファイル追加し、``@command`` で
登録するだけでよい。``main`` 側の分岐表を編集する必要はない。
"""

from __future__ import annotations

import argparse
import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass

from . import commands as _commands_package

Handler = Callable[[argparse.Namespace], int]
Configure = Callable[[argparse.ArgumentParser], None]


@dataclass(frozen=True)
class Command:
    """CLIコマンド1件の定義。"""

    name: str
    help: str
    handler: Handler
    configure: Configure | None = None


_REGISTRY: dict[str, Command] = {}


def command(
    name: str, help: str, configure: Configure | None = None
) -> Callable[[Handler], Handler]:
    """ハンドラをコマンドとして登録するデコレータ。"""

    def decorator(handler: Handler) -> Handler:
        if name in _REGISTRY:
            raise ValueError(f"CLIコマンドが重複しています: {name}")
        _REGISTRY[name] = Command(
            name=name, help=help, handler=handler, configure=configure
        )
        return handler

    return decorator


def load_commands() -> dict[str, Command]:
    """commands パッケージ配下の全モジュールを読み込み、登録簿を返す。"""
    for module in pkgutil.iter_modules(_commands_package.__path__):
        importlib.import_module(f"{_commands_package.__name__}.{module.name}")
    return dict(_REGISTRY)
