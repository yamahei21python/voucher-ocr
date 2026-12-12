"""detect コマンド: GPUと実行経路の判定。"""

from __future__ import annotations

import argparse
import json

from ...reading.engines.environment import detect_environment
from ..registry import command


@command("detect", "GPUと実行経路の判定")
def run(args: argparse.Namespace) -> int:
    print(json.dumps(detect_environment().to_dict(), ensure_ascii=False, indent=2))
    return 0
