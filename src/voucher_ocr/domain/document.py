"""伝票とOCR結果のデータ型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

# OCRが返す文字の四隅座標 ((x, y), ...) 。座標を持たないエンジンでは空。
Box = tuple[tuple[float, float], ...]
PageSize = tuple[int, int]


class PageRole(str, Enum):
    """複数ページPDFにおけるページの役割。"""

    COVER = "表紙"
    INVOICE = "請求書"
    DETAIL = "明細"
    RECEIPT = "領収書"
    UNKNOWN = "不明"


@dataclass(frozen=True)
class OcrItem:
    """OCRで読み取った1つの文字列と、その位置。"""

    text: str
    box: Box = ()
    score: float | None = None
    layout: str = ""  # レイアウト領域種別（見出し/表セル等。layout.pyが付ける）

    @property
    def center(self) -> tuple[float, float]:
        if not self.box:
            return (0.0, 0.0)
        xs = [p[0] for p in self.box]
        ys = [p[1] for p in self.box]
        return (sum(xs) / len(xs), sum(ys) / len(ys))

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """(left, top, right, bottom) の外接矩形。"""
        if not self.box:
            return (0.0, 0.0, 0.0, 0.0)
        xs = [p[0] for p in self.box]
        ys = [p[1] for p in self.box]
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass
class Page:
    """伝票の1ページ分のOCR結果。"""

    index: int
    items: list[OcrItem] = field(default_factory=list)
    size: PageSize = (0, 0)
    role: PageRole = PageRole.UNKNOWN
    image_path: Path | None = None

    @property
    def text(self) -> str:
        return "\n".join(item.text for item in self.items)


@dataclass
class Document:
    """読み取り済みの伝票1件（前提: 1ファイル = 1社分）。"""

    path: Path
    text: str
    method: str  # "テキスト層" / "OCR"
    pages: list[Page] = field(default_factory=list)


