from conftest import make_item
from voucher_ocr.domain import (
    FieldSpec,
    Page,
    PageRole,
    Template,
    TemplateOptions,
)
from voucher_ocr.extraction import (
    extract_generic_fields,
    extract_template_fields,
    get_extractor,
    parse_amount,
    register_extractor,
)
from voucher_ocr.reading import classify_page

SIZE = (640, 860)


def receipt_page(index: int = 0) -> Page:
    items = [
        make_item("文具堂", 250, 40, 120, 40),
        make_item("領収書", 250, 110, 140, 40),
        make_item("合計金額", 60, 450, 120, 30),
        make_item("¥3,300", 440, 450, 140, 50),
        make_item("(内消費税 ¥300)", 60, 530, 200, 30),
    ]
    return Page(index=index, items=items, size=SIZE, role=PageRole.RECEIPT)


def cover_page(index: int = 0) -> Page:
    items = [
        make_item("送付状", 250, 40, 120, 40),
        make_item("合計金額", 60, 450, 120, 30),
        make_item("¥99,999", 440, 450, 140, 50),
    ]
    return Page(index=index, items=items, size=SIZE, role=PageRole.COVER)


def test_classify_page():
    assert classify_page("請求書 ご請求金額") is PageRole.INVOICE
    assert classify_page("送付状") is PageRole.COVER
    assert classify_page("明細書 内訳") is PageRole.DETAIL
    assert classify_page("領収書") is PageRole.RECEIPT
    assert classify_page("何か") is PageRole.UNKNOWN


def test_label_extractor_right():
    spec = FieldSpec(name="合計金額", label="合計金額", direction="right")
    page = receipt_page()
    value = get_extractor("label").extract(page, spec, TemplateOptions())
    assert value == "¥3,300"


def test_label_extractor_same_line():
    spec = FieldSpec(name="消費税額", label="内消費税")
    page = receipt_page()
    value = get_extractor("label").extract(page, spec, TemplateOptions())
    assert parse_amount(value) == 300


def test_region_extractor():
    spec = FieldSpec(name="合計金額", region=[0.64, 0.51, 0.95, 0.62])
    page = receipt_page()
    value = get_extractor("region").extract(page, spec, TemplateOptions())
    assert value == "¥3,300"


def test_template_fields_cover_excluded():
    template = Template(
        vendor="文具堂",
        fields=[FieldSpec(name="合計金額", label="合計金額")],
    )
    pages = [cover_page(0), receipt_page(1)]
    fields = extract_template_fields(pages, template)
    # 表紙の ¥99,999 ではなく本体の ¥3,300 を取る
    assert fields["合計金額"] == 3300


def test_template_fields_page_role_selector():
    template = Template(
        vendor="文具堂",
        fields=[
            FieldSpec(name="合計金額", label="合計金額", page="表紙"),
        ],
    )
    pages = [cover_page(0), receipt_page(1)]
    fields = extract_template_fields(pages, template)
    assert fields["合計金額"] == 99999


def test_template_fields_first_and_last():
    template = Template(
        vendor="文具堂",
        fields=[FieldSpec(name="合計金額", label="合計金額", page="last")],
    )
    pages = [cover_page(0), receipt_page(1)]
    assert extract_template_fields(pages, template)["合計金額"] == 3300


def test_generic_fields():
    text = "文具堂\n領収書\n2026年11月4日\n合計金額 ¥3,300\n消費税 ¥300\nT1234567890123"
    fields = extract_generic_fields(text, Template(vendor="文具堂"))
    assert fields["取引日"] == "2026-11-04"
    assert fields["合計金額"] == 3300
    assert fields["消費税額"] == 300
    assert fields["登録番号"] == "T1234567890123"


def test_generic_fields_fallback_max_amount():
    text = "文具堂\n¥3,300\n(内消費税 ¥300)"
    fields = extract_generic_fields(text, Template(vendor="文具堂"))
    assert fields["合計金額"] == 3300


def test_parse_amount():
    assert parse_amount("¥3,300") == 3300
    assert parse_amount(None) is None
    assert parse_amount("なし") is None


def test_custom_extractor_registration():
    class FixedExtractor:
        def extract(self, items, spec, page_size):
            return "固定値"

    register_extractor("fixed-test", FixedExtractor())
    spec = FieldSpec(name="任意", label="x")
    # kind は label/region 以外も登録で差し替えられる
    assert get_extractor("fixed-test").extract([], spec, SIZE) == "固定値"
