"""公開APIと、レイアウト推定が枠抽出に影響しないことの確認。"""

import voucher_ocr
from conftest import make_item
from voucher_ocr import Settings, VoucherPipeline, VoucherOcrError
from voucher_ocr.domain import FieldSpec, Page, Template
from voucher_ocr.extraction import extract_template_fields


def test_public_api_exports():
    for name in voucher_ocr.__all__:
        assert hasattr(voucher_ocr, name), name
    assert issubclass(VoucherOcrError, Exception)
    assert Settings is not None and VoucherPipeline is not None


def test_layout_estimate_does_not_limit_region_extraction():
    """レイアウト推定がヘッダー等と判定しても、枠抽出は影響を受けない。"""
    items = [
        make_item("¥3,300", 444, 456, 133, 51),
        make_item("文具堂", 261, 37, 116, 49),
    ]
    # 推定が外れた想定: 合計金額をヘッダー、会社名を表セルと誤判定
    from dataclasses import replace

    items = [replace(items[0], layout="ヘッダー"),
             replace(items[1], layout="表セル")]
    page = Page(index=0, items=items, size=(640, 860))
    template = Template(
        vendor="文具堂",
        fields=[FieldSpec(name="合計金額", region=[0.64, 0.51, 0.95, 0.62])],
    )
    assert extract_template_fields([page], template) == {"合計金額": 3300}
