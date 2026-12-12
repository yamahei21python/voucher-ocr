"""OCRエンジンの抽象インターフェース。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from ...domain import OcrItem


@runtime_checkable
class OcrEngine(Protocol):
    """画像1枚を読み取るエンジン。

    新しいエンジンを足す場合は、この2メソッドを満たすクラスを書けばよい。
    座標を返せないエンジンは box が空の OcrItem を返してよい
    （その場合、領域方式の抽出は効かないが、照合や汎用抽出は使える）。
    """

    name: str

    def recognize(self, image_path: Path) -> list[OcrItem]:
        """文字と座標のリストを返す。"""
        ...

    def recognize_text(self, image_path: Path) -> str:
        """テキストだけを返す。"""
        ...


def items_to_text(items: list[OcrItem]) -> str:
    return "\n".join(item.text for item in items)
