"""伝票レコードと検索インデックスのテスト。"""

import json

from conftest import FakeEngine
from voucher_ocr.config import Settings
from voucher_ocr.pipeline import VoucherPipeline
from voucher_ocr.reading.engines.ensemble import EnsembleChecker
from voucher_ocr.storage.records import RecordIndex, VoucherRecord


def make_record(**kwargs) -> VoucherRecord:
    defaults = {
        "record_id": "abc",
        "date": "2026-11-04",
        "vendor": "関西電力",
        "total_amount": 3300,
        "tax_amount": 300,
        "tax_category": "課税仕入10%",
        "debit_account": "水道光熱費",
        "credit_account": "未払金",
        "summary": "関西電力 電気料金",
        "evidence_file": "companies/関西電力/inbox/a.pdf",
        "raw_text": "関西電力 請求書 電気料金 合計金額 ¥3,300",
        "ensemble_verdict": "agree",
        "processed_at": "2026-12-12T13:00:00+09:00",
    }
    defaults.update(kwargs)
    return VoucherRecord(**defaults)


def test_search_conditions(tmp_path):
    index = RecordIndex(Settings(data_dir=tmp_path))
    index.upsert(make_record())
    index.upsert(
        make_record(
            record_id="def",
            date="2026-12-01",
            vendor="文具堂",
            total_amount=1100,
            debit_account="消耗品費",
            summary="文具堂 コピー用紙",
            raw_text="文具堂 領収書 コピー用紙 ¥1,100",
            review_reasons=["税額検算が合わない"],
        )
    )
    assert [r.vendor for r in index.search(vendor="関西")] == ["関西電力"]
    assert len(index.search(date_from="2026-11-15")) == 1
    assert len(index.search(date_to="2026-11-15")) == 1
    assert len(index.search(amount_min=2000)) == 1
    assert len(index.search(amount_max=2000)) == 1
    assert [r.vendor for r in index.search(account="消耗品")] == ["文具堂"]
    assert [r.vendor for r in index.search(keyword="電気料金")] == ["関西電力"]
    assert [r.vendor for r in index.search(keyword="コピー")] == ["文具堂"]
    assert [r.vendor for r in index.search(needs_review_only=True)] == ["文具堂"]
    assert len(index.search()) == 2


def test_upsert_updates(tmp_path):
    index = RecordIndex(Settings(data_dir=tmp_path))
    index.upsert(make_record())
    index.upsert(make_record(total_amount=4400))
    records = index.search(vendor="関西電力")
    assert len(records) == 1
    assert records[0].total_amount == 4400


def test_rebuild_from_json(tmp_path):
    settings = Settings(data_dir=tmp_path)
    result_dir = tmp_path / "companies" / "関西電力" / "results"
    result_dir.mkdir(parents=True)
    payload = {
        "vendor": "関西電力",
        "sha256": "abc",
        "fields": {"取引日": "2026-11-04", "合計金額": 3300, "消費税額": 300},
        "review_reasons": [],
        "ensemble": {"verdict": "agree"},
        "journal": {
            "date": "2026-11-04",
            "debit_account": "水道光熱費",
            "credit_account": "未払金",
            "amount": 3300,
            "tax_amount": 300,
            "tax_category": "課税仕入10%",
            "summary": "関西電力 電気料金",
            "evidence_file": "a.pdf",
        },
        "raw_text": "関西電力 電気料金",
        "processed_at": "2026-12-12T13:00:00+09:00",
    }
    (result_dir / "a.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    index = RecordIndex(settings)
    assert index.rebuild() == 1
    records = index.search(keyword="電気")
    assert records[0].debit_account == "水道光熱費"
    assert records[0].ensemble_verdict == "agree"
    # 索引を消しても正本から復旧できる
    settings.index_path.unlink()
    assert RecordIndex(settings).rebuild() == 1


def test_pipeline_registers_record(tmp_path):
    engine = FakeEngine()
    pipeline = VoucherPipeline(
        settings=Settings(data_dir=tmp_path),
        engine=engine,
        ensemble_checker=EnsembleChecker(engine, None),
    )
    voucher = tmp_path / "receipt.png"
    voucher.write_bytes(b"dummy")
    pipeline.process(voucher, "文具堂")
    records = pipeline.search_records(vendor="文具堂")
    assert len(records) == 1
    assert records[0].total_amount == 3300
    assert records[0].processed_at
    assert records[0].raw_text
    assert pipeline.search_records(keyword="コピー用紙")
