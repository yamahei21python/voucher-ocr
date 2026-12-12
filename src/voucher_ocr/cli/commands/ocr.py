"""ocr コマンド: OCRだけ実行する。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ...reading.engines.ensemble import EnsembleChecker
from ...reading.engines.ndlocr import NdlocrEngine
from ...reading.engines.rapidocr import RapidOcrEngine
from ..context import settings_from_args
from ..registry import command


def _configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("images", nargs="+")
    parser.add_argument("--profile", choices=["auto", "cpu", "gpu"], default="auto")
    parser.add_argument("--model", choices=["small", "medium"], default="medium")
    parser.add_argument("--retune", action="store_true", help="最速経路を再実測")
    parser.add_argument("--ensemble", action="store_true", help="2エンジン照合")


@command("ocr", "OCRだけ実行", configure=_configure)
def run(args: argparse.Namespace) -> int:
    settings = settings_from_args(args)
    engine = RapidOcrEngine(
        model=args.model,
        profile=args.profile,
        cache_path=settings.tune_cache_path,
        retune=args.retune,
    )
    for image in args.images:
        path = Path(image)
        if args.ensemble:
            secondary = NdlocrEngine()
            checker = EnsembleChecker(
                engine, secondary if secondary.available() else None
            )
            text = engine.recognize_text(path)
            result = checker.check(path, primary_text=text)
            print(f"--- {image} verdict={result.verdict} route={engine.route}")
            print(text)
            if result.reasons:
                print("要確認:", " / ".join(result.reasons))
        else:
            print(engine.recognize_text(path))
            print(f"# route={engine.route}", file=sys.stderr)
    return 0
