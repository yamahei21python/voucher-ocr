"""伝票ファイル（PDF/画像）の読み取り。

PDFはテキスト層があればそれを優先し（OCR不要）、無ければ
ページ画像化してOCRする。Word→PDF のようにテキストが埋まっている
伝票では、OCRの読み間違い自体を回避できる。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from .config import Settings
from .engines.base import OcrEngine
from .extract import classify_page
from .layout import estimate_layout, reading_order
from .models import Document, Page

# テキスト層がこれ未満なら「無い」とみなしてOCRに回す
_MIN_TEXT_LAYER_CHARS = 20


def extract_pdf_text(path: Path) -> str:
    """PDFのテキスト層を返す。無ければ空文字。"""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        return text if len(text.strip()) >= _MIN_TEXT_LAYER_CHARS else ""
    except Exception:
        return ""


def render_pdf_pages(path: Path, dpi: int, out_dir: Path) -> list[Path]:
    """PDFの各ページをPNGに描画して、パスの一覧を返す。"""
    import pymupdf

    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(path))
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
            return image.size
    except Exception:
        return (0, 0)


class DocumentReader:
    """エンジンと設定を束ねて、伝票1件を Document に変換する。"""

    def __init__(self, engine: OcrEngine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings

    def ocr_pages(self, path: Path, work_dir: Path) -> list[Page]:
        """PDF/画像をページごとにOCRし、役割判定まで行う。"""
        if path.suffix.lower() == ".pdf":
            image_paths = render_pdf_pages(path, self.settings.pdf_dpi, work_dir)
        else:
            image_paths = [path]
        pages: list[Page] = []
        for index, image_path in enumerate(image_paths):
            items = estimate_layout(
                reading_order(self.engine.recognize(image_path)),
                _image_size(image_path))
            text = "\n".join(item.text for item in items)
            pages.append(
                Page(
                    index=index,
                    items=items,
                    size=_image_size(image_path),
                    role=classify_page(text),
                    image_path=image_path,
                )
            )
        return pages

    def read(self, path: Path) -> Document:
        """テキスト層優先で伝票を読む（会社名候補の推測用）。"""
        if path.suffix.lower() == ".pdf":
            text = extract_pdf_text(path)
            if text:
                return Document(path=path, text=text, method="テキスト層")
            with tempfile.TemporaryDirectory() as tmp:
                pages = self.ocr_pages(path, Path(tmp))
            return Document(
                path=path,
                text="\n".join(page.text for page in pages),
                method="OCR",
                pages=pages,
            )
        items = estimate_layout(reading_order(self.engine.recognize(path)),
                                _image_size(path))
        page = Page(
            index=0,
            items=items,
            size=_image_size(path),
            role=classify_page("\n".join(item.text for item in items)),
            image_path=path,
        )
        return Document(path=path, text=page.text, method="OCR", pages=[page])

    def first_page_image(self, path: Path, work_dir: Path) -> Path:
        """照合などに使う1ページ目の画像パスを返す。"""
        if path.suffix.lower() == ".pdf":
            return render_pdf_pages(path, self.settings.pdf_dpi, work_dir)[0]
        return path
