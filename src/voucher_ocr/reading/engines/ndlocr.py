"""NDLOCR-Lite エンジン（2エンジン照合の相手）。

国立国会図書館の日本語OCR。CC BY 4.0、CPU専用設計で軽い。
¥記号を「\\」と読む癖がある。未導入の環境では available() が False になり、
照合は単独判定に自動で落ちる。
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ...domain import OcrItem


class NdlocrEngine:
    """ndlocr-lite CLI を OcrEngine プロトコルに合わせたラッパー。

    CLIはテキストしか返さないため、座標は持たない。
    """

    name = "ndlocr-lite"

    def __init__(self, cli_path: Path | None = None) -> None:
        self._cli = cli_path or self._find_cli()

    @staticmethod
    def _find_cli() -> Path | None:
        # 開発用 venv 内、次に PATH 上を探す
        candidates = [
            Path(__file__).resolve().parents[3] / ".venv" / "bin" / "ndlocr-lite",
            Path(".venv/bin/ndlocr-lite"),
        ]
        for candidate in candidates:
            if candidate.exists():
                return candidate
        found = shutil.which("ndlocr-lite")
        return Path(found) if found else None

    def available(self) -> bool:
        return self._cli is not None and self._cli.exists()

    def recognize_text(self, image_path: Path) -> str:
        if not self.available():
            raise RuntimeError("ndlocr-lite が見つかりません")
        assert self._cli is not None
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [str(self._cli), "--sourceimg", str(image_path), "--output", tmp],
                capture_output=True,
                text=True,
                timeout=300,
            )
            texts = list(Path(tmp).rglob("*.txt"))
            if not texts:
                return ""
            return texts[0].read_text(encoding="utf-8", errors="ignore")

    def recognize(self, image_path: Path) -> list[OcrItem]:
        return [
            OcrItem(text=line)
            for line in self.recognize_text(image_path).splitlines()
            if line.strip()
        ]
