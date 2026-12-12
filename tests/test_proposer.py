"""テンプレート提案のテスト（ルールベース / LLM接続の形）。"""

import json
from pathlib import Path

from conftest import FakeEngine, make_item
from voucher_ocr.config import Settings
from voucher_ocr.domain import Page, PageRole
from voucher_ocr.extraction.proposal import (
    LlmRequest,
    LlmTemplateProposer,
    RuleBasedProposer,
    approve_proposal,
)
from voucher_ocr.pipeline import VoucherPipeline
from voucher_ocr.reading.engines.ensemble import EnsembleChecker

SIZE = (640, 860)


def receipt_page(image_path: Path | None = None) -> Page:
    items = [
        make_item("関西電力", 250, 40, 120, 40),
        make_item("請求書", 250, 110, 140, 40),
        make_item("電気料金", 60, 300, 120, 30),
        make_item("合計金額", 60, 450, 120, 30),
        make_item("¥3,300", 440, 450, 140, 50),
        make_item("(内消費税 ¥300)", 60, 530, 200, 30),
    ]
    return Page(
        index=0,
        items=items,
        size=SIZE,
        role=PageRole.INVOICE,
        image_path=image_path,
    )


def test_rule_based_proposal():
    proposal = RuleBasedProposer().propose([receipt_page()], "関西電力")
    fields = {pf.spec.name: pf for pf in proposal.fields}
    assert "合計金額" in fields
    assert fields["合計金額"].spec.label == "合計金額"
    assert fields["合計金額"].spec.region is not None
    assert fields["合計金額"].spec.sample_text == "¥3,300"
    assert "消費税額" in fields
    # キーワードから科目候補、税額割合から税区分候補
    assert proposal.debit_account == "水道光熱費"
    assert proposal.tax_category == "課税仕入10%"


def test_approve_proposal():
    proposal = RuleBasedProposer().propose([receipt_page()], "関西電力")
    template = approve_proposal(proposal)
    assert template.vendor == "関西電力"
    assert template.debit_account == "水道光熱費"
    assert any(spec.name == "合計金額" for spec in template.fields)


def test_llm_proposer_receives_image_and_ocr(tmp_path):
    image = tmp_path / "page.png"
    image.write_bytes(b"dummy")
    captured: dict = {}

    def fake_client(request: LlmRequest) -> str:
        captured["request"] = request
        return json.dumps(
            {
                "fields": [
                    {
                        "name": "合計金額",
                        "item_id": "p0-i4",
                        "label": "合計金額",
                        "reason": "請求書の合計欄",
                        "confidence": 0.9,
                    }
                ],
                "debit_account": "水道光熱費",
                "credit_account": "未払金",
                "tax_category": "課税仕入10%",
                "notes": [],
            },
            ensure_ascii=False,
        )

    proposal = LlmTemplateProposer(fake_client).propose(
        [receipt_page(image_path=image)], "関西電力"
    )
    # 入力は画像＋OCR結果の両方
    request = captured["request"]
    assert request.image_paths == [image]
    assert "p0-i4" in request.prompt
    assert "座標を直接生成しない" in request.prompt
    # 枠座標はOCR項目（¥3,300）の座標から導出される
    field = proposal.fields[0]
    assert field.spec.sample_text == "¥3,300"
    assert field.spec.region is not None
    assert 0.6 < field.spec.region[0] < 0.72
    assert field.spec.page == "請求書"
    assert proposal.debit_account == "水道光熱費"


def test_llm_proposer_direct_region_flagged():
    def fake_client(request: LlmRequest) -> str:
        return json.dumps(
            {
                "fields": [
                    {
                        "name": "合計金額",
                        "region": [0.6, 0.5, 1.5, 0.62],
                        "confidence": 0.95,
                    },
                    {"name": "不明項目", "item_id": "p9-i9"},
                ]
            }
        )

    proposal = LlmTemplateProposer(fake_client).propose([receipt_page()], "関西電力")
    assert len(proposal.fields) == 1
    field = proposal.fields[0]
    assert field.spec.region[2] == 1.0  # 範囲内に丸められる
    assert field.confidence <= 0.4  # 座標直接指定は確信度を下げる
    assert "要確認" in field.reason
    assert any("除外" in note for note in proposal.notes)


def test_pipeline_propose_does_not_save(tmp_path):
    engine = FakeEngine()
    pipeline = VoucherPipeline(
        settings=Settings(data_dir=tmp_path),
        engine=engine,
        ensemble_checker=EnsembleChecker(engine, None),
    )
    voucher = tmp_path / "receipt.png"
    voucher.write_bytes(b"dummy")
    proposal = pipeline.propose_template(voucher, "文具堂")
    assert proposal.fields  # 案は作られる
    # しかし自動保存はされない
    template = pipeline.store.load_template("文具堂")
    assert template.fields == []
