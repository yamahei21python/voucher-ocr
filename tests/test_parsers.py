"""regex / static / lines パーサー等のテスト。

regex / static / lines 方式、required_fields、options、
会社判定の exclude_keywords / priority、後方互換を確認する。
"""

from conftest import make_item

from voucher_ocr.extract import convert_value, extract_template_fields
from voucher_ocr.models import (
    FieldSpec,
    Page,
    PageRole,
    Template,
    TemplateOptions,
    VendorEntry,
)
from voucher_ocr.router import VendorRouter
from voucher_ocr.validate import validate_fields

SIZE = (640, 860)


def page_of(lines: list[str], role: PageRole = PageRole.INVOICE) -> Page:
    items = [make_item(text, 60, 40 + i * 40, 400, 30) for i, text in enumerate(lines)]
    return Page(index=0, items=items, size=SIZE, role=role)


INVOICE_LINES = [
    "関西電力株式会社",
    "請求書",
    "発行日 2026/11/04",
    "明細",
    "電気料金 3,000円",
    "再エネ賦課金 300円",
    "合計",
    "ご請求金額 ¥3,300",
    "消費税 ¥300",
    "税率内訳",
    "10%対象 3,000 税額 300",
    "8%対象 0 税額 0",
]


def extract(template: Template, lines: list[str] = INVOICE_LINES) -> dict:
    return extract_template_fields([page_of(lines)], template)


# --- regex方式 -------------------------------------------------------------


def test_regex_int_with_type():
    template = Template(
        vendor="関西電力",
        fields=[FieldSpec(field="合計金額", regex=[r"ご請求金額\s*¥([\d,]+)"], type="int")],
    )
    assert extract(template)["合計金額"] == 3300


def test_regex_multiple_patterns_fallback():
    # 先のパターンが当たらなければ次のパターンを使う（レイアウト変更対策）
    template = Template(
        vendor="関西電力",
        fields=[
            FieldSpec(
                field="合計金額",
                regex=[r"請求合計\s*¥([\d,]+)", r"ご請求金額\s*¥([\d,]+)"],
                type="int",
            )
        ],
    )
    assert extract(template)["合計金額"] == 3300


def test_regex_group_sum():
    template = Template(
        vendor="関西電力",
        fields=[
            FieldSpec(
                field="明細合計",
                regex=[r"(?:電気料金|再エネ賦課金)\s*([\d,]+)円"],
                type="int",
                group="sum",
            )
        ],
    )
    assert extract(template)["明細合計"] == 3300


def test_regex_group_last_and_join():
    template = Template(
        vendor="関西電力",
        fields=[
            FieldSpec(field="最後の金額", regex=[r"¥([\d,]+)"], type="int", group="last"),
            FieldSpec(field="品目", regex=[r"^(電気料金|再エネ賦課金)"], group="join"),
        ],
    )
    fields = extract(template)
    assert fields["最後の金額"] == 300
    assert fields["品目"] == "電気料金 再エネ賦課金"


def test_regex_replace_and_date_type():
    template = Template(
        vendor="関西電力",
        fields=[
            FieldSpec(
                field="取引日",
                regex=[r"発行日\s*(\S+)"],
                type="date",
                replace=[[r"/", "-"]],
            )
        ],
    )
    assert extract(template)["取引日"] == "2026-11-04"


def test_regex_float_type():
    assert convert_value("1,234.5", "float") == 1234.5
    assert convert_value("¥3,300", "int") == 3300


# --- static方式 ------------------------------------------------------------


def test_static_field():
    template = Template(
        vendor="関西電力",
        fields=[FieldSpec(field="支払方法", static_value="口座振替")],
    )
    assert extract(template)["支払方法"] == "口座振替"
    # ページが無くても固定値は返る
    assert extract_template_fields([], template)["支払方法"] == "口座振替"


# --- lines方式 -------------------------------------------------------------


def test_lines_tax_breakdown():
    template = Template(
        vendor="関西電力",
        fields=[
            FieldSpec(
                field="税率内訳",
                lines={
                    "start": "税率内訳",
                    "line": r"(?P<税率>\d+)%対象\s*(?P<対象額>[\d,]+)\s*税額\s*(?P<税額>[\d,]+)",
                    "types": {"税率": "int", "対象額": "int", "税額": "int"},
                },
            )
        ],
    )
    rows = extract(template)["税率内訳"]
    assert rows == [
        {"税率": 10, "対象額": 3000, "税額": 300},
        {"税率": 8, "対象額": 0, "税額": 0},
    ]


def test_lines_section_end_and_multiple_rules():
    template = Template(
        vendor="関西電力",
        fields=[
            FieldSpec(
                field="明細",
                lines=[
                    {
                        "start": "明細",
                        "end": "合計",
                        "line": r"(?P<品目>\S+)\s*(?P<金額>[\d,]+)円",
                        "types": {"金額": "int"},
                    }
                ],
            )
        ],
    )
    rows = extract(template)["明細"]
    assert rows == [
        {"品目": "電気料金", "金額": 3000},
        {"品目": "再エネ賦課金", "金額": 300},
    ]


# --- options ---------------------------------------------------------------


def test_options_remove_whitespace_and_replace():
    lines = ["ご 請 求 金 額 \\3,300", "消 費 税 \\300"]
    template = Template(
        vendor="関西電力",
        options=TemplateOptions(
            remove_whitespace=True,
            replace=[[r"\\", "¥"]],  # NDLOCRの ¥→\ 誤読を吸収
        ),
        fields=[
            FieldSpec(field="合計金額", regex=[r"ご請求金額¥([\d,]+)"], type="int"),
            FieldSpec(field="消費税額", regex=[r"消費税¥([\d,]+)"], type="int"),
        ],
    )
    fields = extract(template, lines)
    assert fields["合計金額"] == 3300
    assert fields["消費税額"] == 300


def test_options_date_formats():
    template = Template(
        vendor="関西電力",
        options=TemplateOptions(date_formats=["%d/%m/%Y"]),
        fields=[FieldSpec(field="取引日", regex=[r"発行日\s*(\S+)"], type="date")],
    )
    fields = extract(template, ["発行日 04/11/2026"])
    assert fields["取引日"] == "2026-11-04"


def test_options_currency():
    options = TemplateOptions(currency="USD")
    assert convert_value("USD 1,200", "int", options) == 1200


# --- required_fields -------------------------------------------------------


def test_required_fields_custom():
    reasons = validate_fields(
        {"合計金額": 3300, "取引日": "2026-11-04"},
        required_fields=["合計金額", "登録番号"],
    )
    assert reasons == ["登録番号が取れていない"]


def test_required_fields_default_unchanged():
    assert validate_fields({}) == [
        "合計金額が取れていない",
        "取引日が取れていない",
    ]


# --- 会社判定: exclude_keywords / priority ---------------------------------


def test_router_exclude_keywords():
    registry = [
        VendorEntry(
            id="kansai-electric",
            vendor="関西電力",
            keywords=["電気料金"],
            exclude_keywords=["関西電力送配電"],
        ),
        VendorEntry(id="kansai-transmission", vendor="関西電力送配電"),
    ]
    router = VendorRouter(registry)
    result = router.route("関西電力送配電株式会社\n電気料金のご案内")
    assert result.choice == "kansai-transmission"
    # 除外された候補はスコア0で理由が残る
    excluded = [c for c in result.candidates if c.entry_id == "kansai-electric"]
    assert excluded and excluded[0].score == 0.0
    assert "除外キーワード" in excluded[0].reasons[0]


def test_router_priority_breaks_tie():
    registry = [
        VendorEntry(id="a", vendor="共通商事", keywords=["請求書"], priority=0),
        VendorEntry(id="b", vendor="共通商事", keywords=["請求書"], priority=10),
    ]
    result = VendorRouter(registry).route("共通商事\n請求書")
    assert result.choice == "b"


# --- 後方互換 --------------------------------------------------------------


def test_old_template_json_still_loads():
    old = {
        "vendor": "文具堂",
        "total_label": "合計金額",
        "tax_label": "消費税",
        "date_label": "発行日",
        "fields": [
            {"field": "合計金額", "label": "合計金額", "direction": "right"},
            {"field": "消費税額", "region": [0.1, 0.6, 0.5, 0.7], "page": "領収書"},
        ],
        "accounting": {"debit_account": "消耗品費"},
    }
    template = Template.from_dict(old)
    assert template.required_fields == []
    assert template.options.is_default
    assert [spec.kind for spec in template.fields] == ["label", "region"]
    # 往復しても旧形式のまま（余分なキーを足さない）
    assert template.to_dict() == old


def test_new_template_json_roundtrip():
    data = {
        "vendor": "関西電力",
        "fields": [
            {
                "field": "合計金額",
                "regex": [r"ご請求金額\s*¥([\d,]+)"],
                "type": "int",
            },
            {"field": "支払方法", "static": "口座振替"},
            {
                "field": "税率内訳",
                "lines": {"start": "税率内訳", "line": r"(?P<税率>\d+)%"}
            },
        ],
        "required_fields": ["合計金額", "税率内訳"],
        "options": {"remove_whitespace": True, "date_formats": ["%Y/%m/%d"]},
    }
    template = Template.from_dict(data)
    assert [spec.kind for spec in template.fields] == ["regex", "static", "lines"]
    restored = Template.from_dict(template.to_dict())
    assert restored.required_fields == ["合計金額", "税率内訳"]
    assert restored.options.remove_whitespace is True
    assert restored.fields[0].regex == [r"ご請求金額\s*¥([\d,]+)"]
    assert restored.fields[1].static_value == "口座振替"


def test_vendor_entry_roundtrip_with_new_keys():
    entry = VendorEntry(
        id="x",
        vendor="共通商事",
        exclude_keywords=["別会社"],
        priority=5,
    )
    restored = VendorEntry.from_dict(entry.to_dict())
    assert restored.exclude_keywords == ["別会社"]
    assert restored.priority == 5
    # 旧形式（新キーなし）も読める
    old = VendorEntry.from_dict({"id": "y", "vendor": "旧会社"})
    assert old.exclude_keywords == [] and old.priority == 0
