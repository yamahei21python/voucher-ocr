"""2エンジン照合（精度優先モード）。

主エンジンと副エンジンで同じ画像を読み、経理で効く数字が
一致するかで照合する。一致すれば採用、不一致なら要確認。
副エンジンが無い環境では単独判定（single）に落ちる。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from ...domain import EnsembleResult
from .base import OcrEngine

logger = logging.getLogger(__name__)


def extract_numbers(text: str) -> list[int]:
    """金額・日付年など、経理で効く3桁以上の数字だけを抜き出す。"""
    values = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text)]
    return sorted(v for v in values if v >= 100)


class EnsembleChecker:
    def __init__(self, primary: OcrEngine, secondary: OcrEngine | None = None) -> None:
        self.primary = primary
        self.secondary = secondary

    def check(
        self, image_path: Path, primary_text: str | None = None
    ) -> EnsembleResult:
        """照合する。主エンジンの読み取り済みテキストがあれば再OCRしない。"""
        text_primary = (
            primary_text
            if primary_text is not None
            else self.primary.recognize_text(image_path)
        )
        if self.secondary is None:
            return EnsembleResult(verdict="single")

        try:
            text_secondary = self.secondary.recognize_text(image_path)
        except Exception as exc:  # noqa: BLE001 副エンジン任意依存のため単独判定に落とす
            logger.warning("副エンジン照合を省略: %s", exc)
            return EnsembleResult(verdict="single")

        numbers_primary = extract_numbers(text_primary)
        numbers_secondary = extract_numbers(text_secondary)
        if numbers_primary == numbers_secondary:
            return EnsembleResult(
                verdict="agree",
                numbers_primary=numbers_primary,
                numbers_secondary=numbers_secondary,
            )
        only_primary = sorted(set(numbers_primary) - set(numbers_secondary))
        only_secondary = sorted(set(numbers_secondary) - set(numbers_primary))
        return EnsembleResult(
            verdict="needs_review",
            numbers_primary=numbers_primary,
            numbers_secondary=numbers_secondary,
            reasons=[
                "2エンジン照合で数字が不一致"
                f"（{self.primary.name}のみ {only_primary} / "
                f"{self.secondary.name}のみ {only_secondary}）"
            ],
        )
