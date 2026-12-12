"""メイン画面の状態。画面部品と業務処理の間で受け渡す値だけを持つ。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..domain import Document


@dataclass
class AppState:
    """処理対象の伝票と、会社名候補の推測結果。"""

    current_file: Path | None = None
    current_document: Document | None = None
    guessed_vendor: str = ""

    def layout_context(self) -> tuple[list, tuple[int, int]]:
        """レイアウト推定の参考表示用に、先頭ページのOCR項目を返す。"""
        if self.current_document and self.current_document.pages:
            page = self.current_document.pages[0]
            return page.items, page.size
        return [], (0, 0)
