import csv
from pathlib import Path

import pytest

from voucher_ocr.accounting.exporters import (
    GenericCsvExporter,
    available_exporters,
    get_exporter,
    register_exporter,
)
from voucher_ocr.accounting.journal import JournalBuilder, JournalEntry
from voucher_ocr.domain import Template

FIELDS = {"取引日": "2026-11-04", "合計金額": 3300, "消費税額": 300}


def test_journal_build_with_defaults():
    template = Template(
        vendor="関西電力",
        debit_account="水道光熱費",
        credit_account="未払金",
        tax_category="課税仕入10%",
        summary_template="{vendor} 電気料金 {取引日}",
    )
    entry = JournalBuilder().build(
        "関西電力", FIELDS, template, evidence_file="companies/関西電力/inbox/a.pdf"
    )
    assert entry.date == "2026-11-04"
    assert entry.debit_account == "水道光熱費"
    assert entry.credit_account == "未払金"
    assert entry.amount == 3300
    assert entry.tax_amount == 300
    assert entry.tax_category == "課税仕入10%"
    assert entry.summary == "関西電力 電気料金 2026-11-04"
    assert entry.evidence_file.endswith("a.pdf")
    assert entry.review_reasons == []


def test_journal_unset_accounts_flagged_not_guessed():
    template = Template(vendor="文具堂")
    entry = JournalBuilder().build("文具堂", FIELDS, template)
    assert entry.debit_account == ""
    assert entry.needs_review
    assert any("借方科目が未設定" in r for r in entry.review_reasons)
    assert any("税区分が未設定" in r for r in entry.review_reasons)


def test_journal_summary_fallback():
    template = Template(vendor="文具堂")
    entry = JournalBuilder().build(
        "文具堂", {**FIELDS, "品目": "コピー用紙"}, template
    )
    assert entry.summary == "文具堂 コピー用紙"


def test_generic_csv_exporter(tmp_path):
    entry = JournalEntry(
        date="2026-11-04",
        debit_account="消耗品費",
        credit_account="現金",
        amount=3300,
        tax_amount=300,
        tax_category="課税仕入10%",
        vendor="文具堂",
        summary="文具堂 コピー用紙",
        evidence_file="a.pdf",
    )
    out = tmp_path / "journal.csv"
    GenericCsvExporter().export([entry], out)
    GenericCsvExporter().export([entry], out, append=True)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0][:3] == ["取引日", "借方科目", "貸方科目"]
    assert len(rows) == 3  # ヘッダー + 2行（追記でヘッダーは増えない）
    assert rows[1][3] == "3300"


def test_exporter_registry():
    assert "generic-csv" in available_exporters()
    assert isinstance(get_exporter("generic-csv"), GenericCsvExporter)
    with pytest.raises(KeyError):
        get_exporter("freee")  # 個別形式は未実装（拡張点）

    class DummyExporter:
        name = "dummy"

        def export(self, entries, out_path: Path, append: bool = False) -> Path:
            out_path.write_text("dummy", encoding="utf-8")
            return out_path

    register_exporter("dummy", DummyExporter())
    assert isinstance(get_exporter("dummy"), DummyExporter)
