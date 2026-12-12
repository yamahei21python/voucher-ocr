from voucher_ocr.accounting.rules import AccountRule, decide_account

RULES = [
    AccountRule(
        account="水道光熱費",
        tax_category="課税仕入10%",
        vendor="関西電力",
        source="経理マニュアル 3.2節",
    ),
    AccountRule(
        account="会議費", keywords=["コーヒー", "茶菓"], source="経理マニュアル 4.1節"
    ),
    AccountRule(
        account="交際費",
        keywords=["贈答", "手土産"],
        priority=10,
        source="経理マニュアル 4.3節",
    ),
    AccountRule(account="消耗品費", amount_max=100000, source="経理マニュアル 5.1節"),
]


def test_vendor_rule():
    d = decide_account(RULES, "関西電力", "電気料金", 3300)
    assert d.account == "水道光熱費"
    assert "3.2節" in d.reason


def test_keyword_rule_beats_amount():
    d = decide_account(RULES, "文具堂", "会議用コーヒー", 3000)
    assert d.account == "会議費"


def test_no_match_returns_none():
    assert decide_account(RULES, "未知の会社", "何か", 500000) is None
