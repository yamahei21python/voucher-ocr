"""伝票ファイル（PDF/画像）の読み取り。正準ページの生成はここだけ。

流れ（ページごと）:
  1. ページ画像化（PDFの場合）
  2. 傾き補正（設定時のみ）: 補正後画像が正準ページ画像になる
  3. OCR → 読み順確定 → レイアウト推定 → ページ役割判定

座標系は正準ページ画像（Page.image_path）のピクセル座標1つだけ。
枠登録エディタも抽出もこの画像を基準にするため、補正の有無で
座標系が割れることはない。テキスト層で読めたPDFはOCR自体を
回避できるため、ページを持たない Document として返す。
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from ..config import Settings
from ..domain.document import Document, OcrItem, Page
from .engines.base import OcrEngine
from .layout import estimate_layout, reading_order
from .preprocess import deskew_image, estimate_skew_angle
from .roles import classify_page

logger = logging.getLogger(__name__)

_MIN_TEXT_LAYER_CHARS = 20


def extract_pdf_text(path: Path) -> str:
    """PDFのテキスト層を返す。無ければ空文字。"""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        return text if len(text.strip()) >= _MIN_TEXT_LAYER_CHARS else ""
    except Exception as exc:  # noqa: BLE001 テキスト層が読めなければOCRに回す
        logger.debug("PDFテキスト層を読めませんでした: %s", exc)
        return ""


def render_pdf_pages(path: Path, dpi: int, out_dir: Path) -> list[Path]:
    """PDFの各ページをPNGに描画して、パスの一覧を返す。"""
    import pymupdf

    out_dir.mkdir(parents=True, exist_ok=True)
    doc: Any = pymupdf.open(str(path))
    images: list[Path] = []
    for index, page in enumerate(doc):
        pixmap = page.get_pixmap(dpi=dpi)
        image_path = out_dir / f"page_{index}.png"
        pixmap.save(str(image_path))
        images.append(image_path)
    return images


def _image_size(path: Path) -> tuple[int, int]:
    try:
        from PIL import Image

        with Image.open(path) as image:
            width, height = image.size
            return (int(width), int(height))
    except (OSError, ValueError) as exc:
        logger.debug("画像サイズを取得できませんでした: %s", exc)
        return (0, 0)


class DocumentReader:
    """エンジンと設定を束ねて、伝票1件を正準 Document に変換する。"""

    def __init__(self, engine: OcrEngine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings

    def _recognize_canonical(
        self, image_path: Path, work_dir: Path, index: int
    ) -> tuple[Path, list[OcrItem]]:
        """正準ページ画像を決めてOCRする。

        傾き補正が有効な場合は、まず1回読んで傾きを推定し、補正した
        画像を正準ページ画像として読み直す。以後の座標はすべて
        補正後画像が基準になる。
        """
        items = self.engine.recognize(image_path)
        if self.settings.deskew:
            angle = estimate_skew_angle(items)
            if abs(angle) >= 0.3:
                corrected = deskew_image(
                    image_path, angle, work_dir / f"page_{index}_deskew.png"
                )
                if corrected != image_path:
                    image_path = corrected
                    items = self.engine.recognize(image_path)
        ordered = estimate_layout(reading_order(items), _image_size(image_path))
        return image_path, ordered

    def ocr_pages(self, path: Path, work_dir: Path) -> list[Page]:
        """PDF/画像をページごとにOCRし、正準ページの一覧を返す。"""
        if path.suffix.lower() == ".pdf":
            image_paths = render_pdf_pages(path, self.settings.pdf_dpi, work_dir)
        else:
            image_paths = [path]
        pages: list[Page] = []
        for index, image_path in enumerate(image_paths):
            canonical_image, items = self._recognize_canonical(
                image_path, work_dir, index
            )
            page = Page(
                index=index,
                items=items,
                size=_image_size(canonical_image),
                image_path=canonical_image,
            )
            page.role = classify_page(page.canonical_text)
            pages.append(page)
        return pages

    def read(self, path: Path) -> Document:
        """テキスト層優先で伝票を読む。"""
        if path.suffix.lower() == ".pdf":
            text = extract_pdf_text(path)
            if text:
                return Document(path=path, method="テキスト層", text_layer_text=text)
        with tempfile.TemporaryDirectory() as tmp:
            pages = self.ocr_pages(path, Path(tmp))
        return Document(path=path, method="OCR", pages=pages)

    def first_page_image(self, path: Path, work_dir: Path) -> Path:
        """照合などに使う1ページ目の正準画像パスを返す。

        傾き補正時は正準画像が補正後になるため、読み取りを通す。
        補正なしなら描画だけで足りる（余分なOCRをしない）。
        """
        if self.settings.deskew:
            return self.ocr_pages(path, work_dir)[0].image_path or path
        if path.suffix.lower() == ".pdf":
            return render_pdf_pages(path, self.settings.pdf_dpi, work_dir)[0]
        return path
