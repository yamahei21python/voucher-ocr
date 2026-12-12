from voucher_ocr.domain import VendorEntry
from voucher_ocr.routing import DEFAULT_REGISTRY, VendorRouter, guess_vendor_name, normalize


def make_router() -> VendorRouter:
    registry = [VendorEntry.from_dict(e.to_dict()) for e in DEFAULT_REGISTRY]
    return VendorRouter(registry)


def test_exact_vendor_name():
    result = make_router().route("関西電力")
    assert result.vendor_id == "kansai-electric"
    assert result.vendor_name == "関西電力"
    assert result.confidence >= 0.15
    assert result.fallback is None


def test_alias_match():
    assert make_router().route("KEPCO").vendor_name == "関西電力"
    assert make_router().route("郵便局").vendor_name == "日本郵便"


def test_fuzzy_match_absorbs_ocr_misread():
    # 「力」を「カ」と誤読したケース
    result = make_router().route("関西電カ")
    assert result.vendor_name == "関西電力"


def test_unknown_vendor_falls_back():
    result = make_router().route("知らない会社")
    assert result.vendor_id is None
    assert result.fallback == "generic_ocr_and_review"


def test_keyword_boosts_score():
    result = make_router().route("関西電力 電気料金 ご使用量")
    assert result.vendor_name == "関西電力"
    assert any("キーワード" in r for r in result.reasons)


def test_registration_number_match():
    registry = [
        VendorEntry(
            id="a", name="甲社", registration_number="T1234567890123"
        ),
        VendorEntry(id="b", name="乙社"),
    ]
    result = VendorRouter(registry).route("請求書 T1234567890123 合計 ¥1,100")
    assert result.vendor_name == "甲社"
    assert "登録番号一致" in result.reasons


def test_normalize():
    assert normalize("株式会社 関西電力") == "関西電力"
    assert normalize("ＫＥＰＣＯ") == "kepco"


def test_guess_vendor_known():
    guessed, result = guess_vendor_name("大阪ガス\nガス料金", make_router())
    assert guessed == "大阪ガス"
    assert result.vendor_id == "osaka-gas"


def test_guess_vendor_unknown_picks_first_line():
    text = "文具堂\n領収書\n2026年11月4日\n¥3,300"
    guessed, result = guess_vendor_name(text, make_router())
    assert guessed == "文具堂"
    assert result.vendor_id is None


def test_guess_vendor_company_suffix():
    text = "領収書\n株式会社テスト商事\n合計 ¥1,100"
    guessed, _ = guess_vendor_name(text, make_router())
    assert guessed == "株式会社テスト商事"
