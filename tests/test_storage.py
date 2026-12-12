import json
from pathlib import Path

from voucher_ocr.config import Settings
from voucher_ocr.domain import Template
from voucher_ocr.routing import VendorRouter
from voucher_ocr.storage.companies import CompanyStore, file_hash


def make_store(tmp_path: Path) -> CompanyStore:
    return CompanyStore(Settings(data_dir=tmp_path))


def test_ensure_company_creates_folder_and_registry(tmp_path):
    store = make_store(tmp_path)
    folder = store.ensure_company("文具堂")
    assert (folder / "inbox").is_dir()
    assert (folder / "results").is_dir()
    assert (folder / "template.json").exists()
    registry = store.load_registry()
    assert any(e.name == "文具堂" for e in registry)
    # 初期登録簿も入っている
    assert any(e.name == "関西電力" for e in registry)


def test_learn_alias(tmp_path):
    store = make_store(tmp_path)
    store.ensure_company("文具堂")
    assert store.learn_alias("文具堂本店", "文具堂") is True
    assert store.learn_alias("文具堂本店", "文具堂") is False  # 二重登録しない
    assert store.learn_alias("文具堂", "文具堂") is False
    result = VendorRouter(store.load_registry()).route("文具堂本店")
    assert result.vendor_name == "文具堂"


def test_template_roundtrip_with_accounting(tmp_path):
    store = make_store(tmp_path)
    store.ensure_company("関西電力")
    template = Template(
        vendor="関西電力",
        debit_account="水道光熱費",
        credit_account="未払金",
        tax_category="課税仕入10%",
        summary_template="{vendor} 電気料金",
    )
    store.save_template("関西電力", template)
    loaded = store.load_template("関西電力")
    assert loaded.debit_account == "水道光熱費"
    assert loaded.credit_account == "未払金"
    assert loaded.tax_category == "課税仕入10%"
    assert loaded.summary_template == "{vendor} 電気料金"


def test_template_legacy_string_fields_ignored(tmp_path):
    # 旧試作の雛形（fields が文字列リスト）を読んでも落ちない
    store = make_store(tmp_path)
    folder = store.ensure_company("旧会社")
    (folder / "template.json").write_text(
        json.dumps(
            {"vendor": "旧会社", "fields": ["取引日", "合計金額"]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    template = store.load_template("旧会社")
    assert template.fields == []
    assert template.total_label == "合計金額"


def test_duplicate_detection(tmp_path):
    store = make_store(tmp_path)
    store.ensure_company("文具堂")
    source = tmp_path / "receipt.png"
    source.write_bytes(b"dummy-image")
    digest = file_hash(source)
    assert store.find_duplicate("文具堂", digest) is None
    store.save_result("文具堂", "receipt", {"sha256": digest})
    assert store.find_duplicate("文具堂", digest) == "receipt.json"


def test_append_ledger(tmp_path):
    store = make_store(tmp_path)
    fields = {"取引日": "2026-11-04", "合計金額": 3300, "消費税額": 300}
    store.append_ledger("文具堂", fields, "a.pdf", False)
    store.append_ledger("文具堂", fields, "b.pdf", True)
    lines = (
        store.settings.ledger_path.read_text(encoding="utf-8-sig").strip().splitlines()
    )
    assert lines[0].startswith("取引日,取引先名")
    assert len(lines) == 3
    assert "要確認" in lines[2]
