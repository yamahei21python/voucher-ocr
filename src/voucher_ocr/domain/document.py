"""伝票とOCR結果のデータ型。

座標系は1つだけ定義する: ``Page.image_path`` の画像（正準ページ画像）の
ピクセル座標。傾き補正を行う場合は読み取りの最前段で正準ページ画像
自体を補正済みにし、枠登録も抽出も同じ画像・同じ座標系を見る。
テンプレートの枠は正準ページ画像に対する相対座標で保存する。

テキストも1つだけ定義する: ``Page.canonical_text``（読み順確定後の
項目を改行でつないだもの）。regex / lines / 汎用抽出 / 会社判定は
すべてこの正準テキストを使う。項目の並び順を決めるのは読み取り層
だけであり、抽出側で並べ替え直さない。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

# OCRが返す文字の四隅座標 ((x, y), ...) 。正準ページ画像のピクセル座標。
# 座標を持たないエンジンでは空。
Box = tuple[tuple[float, float], ...]
PageSize = tuple[int, int]


class PageRole(str, Enum):
    """複数ページPDFにおけるページの役割（ページ単位の粒度）。"""

    COVER = "表紙"
    INVOICE = "請求書"
    DETAIL = "明細"
    RECEIPT = "領収書"
    UNKNOWN = "不明"


class RegionKind(str, Enum):
    """OCR項目のレイアウト上の役割（項目単位の粒度）。

    レイアウト推定は汎用的な文書理解のメタデータであり、提案の材料に
    使う。テンプレート抽出（正本）はこの値に依存しない。
    """

    HEADING = "見出し"
    BODY = "本文"
    TABLE_CELL = "表セル"
    HEADER = "ヘッダー"
    FOOTER = "フッター"
    VERTICAL = "縦書き"
    UNKNOWN = "不明"


@dataclass(frozen=True)
class OcrItem:
    """OCRで読み取った1つの文字列と、その位置。"""

    text: str
    box: Box = ()
    score: float | None = None
    layout: RegionKind = RegionKind.UNKNOWN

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
    """伝票の1ページ分。items は読み順確定済みが前提。

    ``image_path`` が正準ページ画像であり、items の座標・size・
    テンプレート枠の相対座標はすべてこの画像を基準にする。
    """

    index: int
    items: list[OcrItem] = field(default_factory=list)
    size: PageSize = (0, 0)
    role: PageRole = PageRole.UNKNOWN
    image_path: Path | None = None

    @property
    def canonical_text(self) -> str:
        """正準テキスト。読み順確定後の項目を改行でつないだ唯一の全文。"""
        return "\n".join(item.text for item in self.items)

    # 互換ではなく短縮形。正準テキストへの唯一の入口であることは同じ。
    text = canonical_text


@dataclass
class Document:
    """読み取り済みの伝票1件（前提: 1ファイル = 1社分）。

    テキスト層で読めた場合は pages を持たず text_layer_text を持つ。
    OCRの場合は pages が正本で、text は正準テキストの連結として導出する。
    """

    path: Path
    method: str  # "テキスト層" / "OCR"
    pages: list[Page] = field(default_factory=list)
    text_layer_text: str = ""

    @property
    def text(self) -> str:
        if self.pages:
            return "\n".join(page.canonical_text for page in self.pages)
        return self.text_layer_text

    @property
    def canonical_text(self) -> str:
        return self.text
