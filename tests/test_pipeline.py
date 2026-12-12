"""パイプライン全体のテスト（フェイクエンジン使用、OCR実機なし）。"""

import json
from pathlib import Path

from conftest import FakeEngine

from voucher_ocr.config import Settings
from voucher_ocr.reading.engines.ensemble import EnsembleChecker
from voucher_ocr.domain import FieldSpec, Template
from voucher_ocr.gui.editor import region_from_drag
from voucher_ocr.pipeline import VoucherPipeline


def make_pipeline(tmp_path: Path) -> VoucherPipeline:
    engine = FakeEngine()
    return VoucherPipeline(
        settings=Settings(data_dir=tmp_path),
        engine=engine,
        ensemble_checker=EnsembleChecker(engine, None),
    )


def make_voucher(tmp_path: Path) -> Path:
    # 画像として読める必要はない（フェイクエンジンが固定結果を返す）
    path = tmp_path / "receipt.png"
    path.write_bytes(b"dummy")
    return path


def test_read_and_guess(tmp_path):
    pipeline = make_pipeline(tmp_path)
    document, guessed, route = pipeline.read_and_guess(make_voucher(tmp_path))
    assert document.method == "OCR"
    assert guessed == "文具堂"
    assert route.vendor_id is None  # 未知の会社


def test_process_end_to_end(tmp_path):
    pipeline = make_pipeline(tmp_path)
    # 会社テンプレートに科目既定値を登録しておく
    pipeline.store.ensure_company("文具堂")
    pipeline.store.save_template(
        "文具堂",
        Template(
            vendor="文具堂",
            debit_account="消耗品費",
            credit_account="現金",
            tax_category="課税仕入10%",
        ),
    )
    result = pipeline.process(
        make_voucher(tmp_path), "文具堂", guessed_vendor="文具堂本店"
    )
    assert result.fields["合計金額"] == 3300
    assert result.fields["消費税額"] == 300
    assert result.fields["取引日"] == "2026-11-04"
    assert result.review_reasons == []
    assert result.learned_alias is True
    assert result.result_path is not None and result.result_path.exists()
    assert result.stored_file is not None and result.stored_file.exists()

    # 仕訳案（下書き）が生成され、CSVにも追記されている
    assert result.journal_entry is not None
    assert result.journal_entry.debit_account == "消耗品費"
    journal_csv = pipeline.settings.journal_path
    assert journal_csv.exists()
    assert "消耗品費" in journal_csv.read_text(encoding="utf-8-sig")

    payload = json.loads(result.result_path.read_text(encoding="utf-8"))
    assert payload["journal"]["amount"] == 3300
    assert payload["sha256"]


def test_process_duplicate_blocked(tmp_path):
    pipeline = make_pipeline(tmp_path)
    voucher = make_voucher(tmp_path)
    first = pipeline.process(voucher, "文具堂")
    assert first.duplicate_of is None
    second = pipeline.process(voucher, "文具堂")
    assert second.duplicate_of is not None
    assert second.result_path is None
    forced = pipeline.process(voucher, "文具堂", allow_duplicate=True)
    assert forced.result_path is not None


def test_process_template_region_priority(tmp_path):
    pipeline = make_pipeline(tmp_path)
    pipeline.store.ensure_company("文具堂")
    pipeline.store.save_template(
        "文具堂",
        Template(
            vendor="文具堂",
            fields=[
                FieldSpec(name="合計金額", region=[0.64, 0.51, 0.95, 0.62]
                )
            ],
        ),
    )
    # ページサイズ取得は実画像でないため (0,0) になり枠抽出は空振りするが、
    # 汎用抽出で拾えるため処理は落ちない
    result = pipeline.process(make_voucher(tmp_path), "文具堂")
    assert result.fields["合計金額"] == 3300


def test_region_from_drag():
    region = region_from_drag(410, 440, 610, 530, 640, 860)
    assert region == [0.6406, 0.5116, 0.9531, 0.6163]
    # 逆向きドラッグでも同じ
    assert region_from_drag(610, 530, 410, 440, 640, 860) == region
