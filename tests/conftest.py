"""テスト共通: フェイクOCRエンジン。

実機OCRなしでパイプライン全体を回すための差し替え用エンジン。
OcrEngine プロトコルを満たすこと自体の確認にもなる。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from voucher_ocr.config import Settings
from voucher_ocr.domain import OcrItem


def make_item(text: str, x: float, y: float, w: float = 100, h: float = 20) -> OcrItem:
    return OcrItem(
        text=text,
        box=((x, y), (x + w, y), (x + w, y + h), (x, y + h)),
        score=0.99,
    )


class FakeEngine:
    """固定の伝票テキストを返すフェイクエンジン。"""

    name = "fake"

    def __init__(self, items: list[OcrItem] | None = None) -> None:
        self.items = (
            items
            if items is not None
            else [
                make_item("文具堂", 250, 40, 120, 40),
                make_item("領収書", 250, 110, 140, 40),
                make_item("2026年11月4日", 60, 230, 200, 30),
                make_item("コピー用紙A4 5冊", 60, 310, 240, 30),
                make_item("¥3,300", 440, 450, 140, 50),
                make_item("(内消費税 ¥300)", 60, 530, 200, 30),
            ]
        )

    def recognize(self, image_path: Path) -> list[OcrItem]:
        return list(self.items)

    def recognize_text(self, image_path: Path) -> str:
        return "\n".join(item.text for item in self.items)


@pytest.fixture
def fake_engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path)
