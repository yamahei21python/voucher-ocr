"""競合が構造的に起きないことのテスト。

- 確定抽出はレイアウト推定に依存しない（import方向）
- ラベル原始操作は提案と確定抽出で共有される
- 汎用抽出はフォールバックであり出所が残る
- 除外判定は Purpose で決まる（表紙/ヘッダー・フッター）
- 明細の二経路は突き合わせて検算する
- 項目ラベルは判定キーワードにできない
- 正準テキストは1箇所で生成される
"""

import ast
from pathlib import Path

import pytest

from conftest import make_item
from voucher_ocr.config import Settings
from voucher_ocr.domain import (
    FieldSpec,
    Page,
    PageRole,
    RegionKind,
    Template,
    VendorEntry,
)
from voucher_ocr.domain.selection import (
    PageSelector,
    Purpose,
    item_visible,
    select_pages,
)
from voucher_ocr.extraction.fields import FieldSource, extract_fields, merge_fields
from voucher_ocr.extraction.primitives import discover_key_values, value_near_label
from voucher_ocr.extraction.tables import cross_check_detail
from voucher_ocr.reading.reader import DocumentReader

SRC = Path(__file__).parent.parent / "src" / "voucher_ocr"
SIZE = (640, 860)


def test_extraction_does_not_import_reading():
    """確定抽出がレイアウト推定（reading層）に依存しないことの構造保証。"""
    for path in (SRC / "extraction").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert "reading" not in node.module, (
                    f"{path.name} が reading 層を import している"
                )


def test_label_primitive_shared_by_discovery_and_extraction():
    items = [
        make_item("合計金額", 50, 100),
        make_item("¥3,300", 300, 100),
        make_item("消費税", 50, 150),
        make_item("¥300", 300, 150),
    ]
    # 確定抽出の原始操作
    found = value_near_label(items, "合計金額")
    assert found is not None and found.value_text == "¥3,300"
    # 提案材料の発見も同じ原始操作
    pairs = discover_key_values(items)
    assert [(p.label, p.value_text) for p in pairs] == [
        ("合計金額", "¥3,300"),
        ("消費税", "¥300"),
    ]


def test_merge_precedence_and_sources():
    merged = merge_fields(
        {"合計金額": 3300},
        {"合計金額": 9999, "取引日": "2026-11-04"},
    )
    assert merged.values == {"合計金額": 3300, "取引日": "2026-11-04"}
    assert merged.sources["合計金額"] is FieldSource.TEMPLATE
    assert merged.sources["取引日"] is FieldSource.GENERIC_FALLBACK


def test_extract_fields_template_wins_over_generic():
    page = Page(
        index=0,
        size=SIZE,
        role=PageRole.RECEIPT,
        items=[make_item("合計金額", 60, 450), make_item("¥3,300", 440, 450)],
    )
    template = Template(
        vendor="文具堂",
        fields=[FieldSpec(name="合計金額", region=[0.64, 0.51, 0.95, 0.62])],
    )
    extracted = extract_fields([page], "合計金額 ¥9,999", template)
    assert extracted.values["合計金額"] == 3300
    assert extracted.sources["合計金額"] is FieldSource.TEMPLATE


def test_selection_purposes():
    cover = Page(index=0, role=PageRole.COVER)
    body = Page(index=1, role=PageRole.INVOICE)
    pages = [cover, body]
    any_sel = PageSelector.parse("any")
    assert select_pages(pages, any_sel, Purpose.EXTRACTION) == [body]
    assert select_pages(pages, any_sel, Purpose.PROPOSAL) == [body]
    assert select_pages(pages, any_sel, Purpose.ROUTING) == pages
    # 明示指定なら表紙も見る
    assert select_pages(pages, PageSelector.parse("表紙"), Purpose.EXTRACTION) == [
        cover
    ]
    # ヘッダー推定で外れるのは提案材料だけ。確定抽出では常に見える
    header_item = make_item("ページ1", 500, 5)
    from dataclasses import replace

    header_item = replace(header_item, layout=RegionKind.HEADER)
    assert item_visible(header_item, Purpose.EXTRACTION) is True
    assert item_visible(header_item, Purpose.PROPOSAL) is False


def test_detail_cross_check_mismatch_is_review_reason():
    template = Template(
        vendor="文具堂",
        fields=[FieldSpec(name="明細", lines={"line": r"(?P<金額>[\d,]+)"})],
    )
    fields = {"明細": [{"金額": 3000}, {"金額": 1200}]}
    grid = [["品目", "金額"], ["用紙", "3000"], ["インク", "9999"]]
    reasons = cross_check_detail(fields, template, [grid])
    assert reasons and "1200" in reasons[0]
    # 一致すれば理由なし。材料が無ければ検算しない
    ok_grid = [["品目", "金額"], ["用紙", "3000"], ["インク", "1200"]]
    assert cross_check_detail(fields, template, [ok_grid]) == []
    assert cross_check_detail(fields, template, []) == []


def test_field_label_cannot_be_routing_keyword():
    with pytest.raises(ValueError):
        VendorEntry(id="x", name="共通商事", routing_keywords=["合計金額"])


def test_canonical_text_single_source():
    page = Page(index=0, items=[make_item("一行目", 0, 0), make_item("二行目", 0, 50)])
    assert page.canonical_text == "一行目\n二行目"
    assert page.text == page.canonical_text


def test_deskew_canonical_image(tmp_path):
    """傾き補正時は補正後画像が正準ページ画像になり、座標系が一本化される。"""
    from PIL import Image

    image_path = tmp_path / "skewed.png"
    Image.new("RGB", SIZE, "white").save(image_path)
    skewed = [make_item("行", 50, 100 + i * 50, 200, 20) for i in range(4)]
    # 上辺を傾ける
    from dataclasses import replace

    skewed = [
        replace(
            item,
            box=(
                (item.box[0][0], item.box[0][1]),
                (item.box[1][0], item.box[1][1] + 14),
                item.box[2],
                item.box[3],
            ),
        )
        for item in skewed
    ]
    straight = [make_item("行", 50, 100 + i * 50, 200, 20) for i in range(4)]

    class SkewEngine:
        name = "skew"

        def __init__(self):
            self.calls = 0

        def recognize(self, path):
            self.calls += 1
            return skewed if self.calls == 1 else straight

        def recognize_text(self, path):
            return ""

    settings = Settings(data_dir=tmp_path, deskew=True)
    reader = DocumentReader(SkewEngine(), settings)
    pages = reader.ocr_pages(image_path, tmp_path)
    assert pages[0].image_path != image_path
    assert "deskew" in pages[0].image_path.name
