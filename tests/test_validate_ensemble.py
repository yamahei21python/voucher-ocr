from pathlib import Path

from voucher_ocr.reading.engines.ensemble import EnsembleChecker, extract_numbers
from voucher_ocr.accounting.validate import validate_fields


def test_validate_ok_10_percent():
    fields = {"合計金額": 3300, "消費税額": 300, "取引日": "2026-11-04"}
    assert validate_fields(fields) == []


def test_validate_ok_8_percent():
    fields = {"合計金額": 1080, "消費税額": 80, "取引日": "2026-11-04"}
    assert validate_fields(fields) == []


def test_validate_tax_mismatch():
    fields = {"合計金額": 3300, "消費税額": 999, "取引日": "2026-11-04"}
    reasons = validate_fields(fields)
    assert any("税額検算" in r for r in reasons)


def test_validate_missing_fields():
    reasons = validate_fields({})
    assert "合計金額が取れていない" in reasons
    assert "取引日が取れていない" in reasons


def test_extract_numbers():
    assert extract_numbers("合計 ¥3,300 税 ¥300 年 2026 数量 5") == [300, 2026, 3300]


class StubEngine:
    def __init__(self, name: str, text: str) -> None:
        self.name = name
        self.text = text

    def recognize(self, image_path: Path):
        return []

    def recognize_text(self, image_path: Path) -> str:
        return self.text


def test_ensemble_agree():
    checker = EnsembleChecker(
        StubEngine("a", "合計 3,300 税 300"),
        StubEngine("b", "合計 \\3,300 税 \\300"),
    )
    result = checker.check(Path("x.png"))
    assert result.verdict == "agree"
    assert result.reasons == []


def test_ensemble_needs_review():
    checker = EnsembleChecker(
        StubEngine("rapidocr", "合計 3,300 税 300"),
        StubEngine("ndlocr-lite", "合計 3,800 税 300"),
    )
    result = checker.check(Path("x.png"))
    assert result.verdict == "needs_review"
    assert result.reasons
    assert "3300" in result.reasons[0]


def test_ensemble_single_without_secondary():
    checker = EnsembleChecker(StubEngine("a", "合計 3,300"), None)
    assert checker.check(Path("x.png")).verdict == "single"
