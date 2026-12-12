"""点検で直した粗の回帰テスト（セキュリティ・設定・CLI登録制）。"""

from __future__ import annotations

import pytest

from voucher_ocr.cli.registry import load_commands
from voucher_ocr.config import Settings
from voucher_ocr.storage.companies import sanitize_folder_name


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("関西電力", "関西電力"),
        ("../evil", "_evil"),
        ("a/b\\c", "a_b_c"),
        ("会社名.", "会社名"),
        ("CON", "_CON"),
        ("con.txt", "_con.txt"),
    ],
)
def test_sanitize_folder_name(raw: str, expected: str) -> None:
    assert sanitize_folder_name(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "..", "."])
def test_sanitize_folder_name_rejects_empty(raw: str) -> None:
    with pytest.raises(ValueError):
        sanitize_folder_name(raw)


def test_settings_validation() -> None:
    with pytest.raises(ValueError):
        Settings(ocr_model="huge")
    with pytest.raises(ValueError):
        Settings(pdf_dpi=10)
    with pytest.raises(ValueError):
        Settings(route_threshold=1.5)


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("VOUCHER_OCR_DATA_DIR", str(tmp_path))
    assert Settings.from_env().data_dir == tmp_path
    # 明示指定が環境変数より優先
    assert Settings.from_env("/elsewhere").data_dir.as_posix() == "/elsewhere"


def test_cli_commands_registered() -> None:
    commands = load_commands()
    assert {
        "gui",
        "route",
        "detect",
        "ocr",
        "process",
        "propose-template",
        "edit-template",
        "search",
        "rebuild-index",
    } <= set(commands)
