"""伝票の読み取り（PDF/画像・OCR・レイアウト推定）。

正準ページ（座標系・読み順・正準テキスト）の生成はここだけ。
レイアウト推定は提案の材料であり、確定抽出は依存しない。
"""

from .layout import estimate_layout, reading_order, table_grid, to_markdown
from .reader import DocumentReader, extract_pdf_text, render_pdf_pages
from .roles import classify_page

__all__ = [
    "DocumentReader",
    "classify_page",
    "estimate_layout",
    "extract_pdf_text",
    "reading_order",
    "render_pdf_pages",
    "table_grid",
    "to_markdown",
]
