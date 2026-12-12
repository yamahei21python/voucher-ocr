"""テンプレート抽出と汎用抽出。

OCR自体はページ全体を一度読む。テンプレートは「読んだ結果の
どこを、どの項目として採用するか」を教えるもの。

抽出方式はレジストリで拡張できる。新しい方式を足す場合は
``Extractor`` プロトコルを満たすクラスを書き、
``register_extractor("方式名", ...)`` で登録すればよい。
FieldSpec.kind がそのキーになる。
"""

from __future__ import annotations

import re
from typing import Any, Protocol

from .models import FieldSpec, OcrItem, Page, PageRole, PageSize, Template

# ---------------------------------------------------------------------------
# ページ役割判定
# ---------------------------------------------------------------------------

PAGE_ROLE_KEYWORDS: list[tuple[PageRole, list[str]]] = [
    (PageRole.COVER, ["表紙", "送付状", "ご案内"]),
    (PageRole.INVOICE, ["請求書", "ご請求金額", "請求金額"]),
    (PageRole.DETAIL, ["明細", "内訳"]),
    (PageRole.RECEIPT, ["領収書"]),
]


def classify_page(text: str) -> PageRole:
    """ページの役割をキーワードで判定する。"""
    for role, keywords in PAGE_ROLE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return role
    return PageRole.UNKNOWN


# ---------------------------------------------------------------------------
# 抽出方式（拡張可能）
# ---------------------------------------------------------------------------


class Extractor(Protocol):
    """1項目分の抽出方式。値が取れなければ None を返す。"""

    def extract(
        self, items: list[OcrItem], spec: FieldSpec, page_size: PageSize
    ) -> str | None:
        ...


class LabelExtractor:
    """ラベル方式: ラベルの右（または下）にある値を取る。

    レイアウトが多少ずれても効く。まずはこれが基本。
    """

    def extract(
        self, items: list[OcrItem], spec: FieldSpec, page_size: PageSize
    ) -> str | None:
        label = spec.label or spec.field
        for item in items:
            if label not in item.text:
                continue
            # ラベルと同じ行に値が含まれていればそれを優先
            rest = item.text.split(label, 1)[1]
            if re.search(r"[\d,]+", rest) and any(ch.isdigit() for ch in rest):
                return rest.strip()
            lx0, ly0, lx1, ly1 = item.bbox
            best: tuple[float, str] | None = None
            for other in items:
                if other is item:
                    continue
                cx, cy = other.center
                if spec.direction == "right" and cx > lx1 and ly0 - 10 <= cy <= ly1 + 10:
                    candidate = (cx - lx1, other.text)
                elif spec.direction == "below" and cy > ly1 and lx0 - 10 <= cx <= lx1 + 200:
                    candidate = (cy - ly1, other.text)
                else:
                    continue
                if best is None or candidate[0] < best[0]:
                    best = candidate
            return best[1] if best else None
        return None


class RegionExtractor:
    """領域方式: 相対座標の枠の中の文字を取る。

    様式が固定の会社で強い。スキャンのずれに弱いので枠は広めに。
    """

    def extract(
        self, items: list[OcrItem], spec: FieldSpec, page_size: PageSize
    ) -> str | None:
        if not spec.region:
            return None
        width, height = page_size
        rx0 = spec.region[0] * width
        ry0 = spec.region[1] * height
        rx1 = spec.region[2] * width
        ry1 = spec.region[3] * height
        hits: list[tuple[float, float, str]] = []
        for item in items:
            cx, cy = item.center
            if rx0 <= cx <= rx1 and ry0 <= cy <= ry1:
                hits.append((cy, cx, item.text))
        hits.sort()
        return " ".join(text for _, _, text in hits) or None


_EXTRACTORS: dict[str, Extractor] = {
    "label": LabelExtractor(),
    "region": RegionExtractor(),
}


def register_extractor(kind: str, extractor: Extractor) -> None:
    """抽出方式を登録する（既存の方式名は上書き）。"""
    _EXTRACTORS[kind] = extractor


def get_extractor(kind: str) -> Extractor:
    return _EXTRACTORS[kind]


# ---------------------------------------------------------------------------
# テンプレート適用（複数ページ対応）
# ---------------------------------------------------------------------------


def _page_selected(spec: FieldSpec, index: int, page: Page, page_count: int) -> bool:
    selector = spec.page
    if selector == "first":
        return index == 0
    if selector == "last":
        return index == page_count - 1
    if selector != "any":
        return page.role.value == selector
    # "any" のとき、表紙ページは既定で抽出対象から外す
    # （表紙の数字を拾わないため。page="表紙" と明示した場合のみ見る）
    return not (page.role is PageRole.COVER and page_count > 1)


def extract_template_fields(
    pages: list[Page], template: Template
) -> dict[str, Any]:
    """テンプレートの各項目を、指定ページから抽出する。

    同じ項目が複数ページで取れたら先に取れた値を優先する。
    金額として読める値は int に変換する。
    """
    merged: dict[str, Any] = {}
    for spec in template.fields:
        extractor = get_extractor(spec.kind)
        for index, page in enumerate(pages):
            if not _page_selected(spec, index, page, len(pages)):
                continue
            value = extractor.extract(page.items, spec, page.size)
            if value:
                amount = parse_amount(value)
                merged[spec.field] = amount if amount is not None else value
                break
    return merged


# ---------------------------------------------------------------------------
# 汎用抽出（テンプレートが無い／足りない場合のフォールバック）
# ---------------------------------------------------------------------------


def parse_amount(value: Any) -> int | None:
    """文字列から最初の金額らしい数字を取り出す。"""
    if value is None:
        return None
    match = re.search(r"[\d,]+", str(value))
    return int(match.group(0).replace(",", "")) if match else None


def extract_generic_fields(text: str, template: Template) -> dict[str, Any]:
    """OCRテキスト全体から、ラベル近傍の正規表現で基本項目を取る。"""
    fields: dict[str, Any] = {}

    match = re.search(r"(\d{4})[/年](\d{1,2})[/月](\d{1,2})", text)
    if match:
        fields["取引日"] = "%s-%02d-%02d" % (
            match.group(1),
            int(match.group(2)),
            int(match.group(3)),
        )

    for key, label in [
        ("合計金額", template.total_label),
        ("消費税額", template.tax_label),
    ]:
        match = re.search(
            re.escape(label) + r"[^0-9¥\\]{0,10}[¥\\]?\s*([\d,]+)", text
        )
        if match:
            fields[key] = int(match.group(1).replace(",", ""))

    if "合計金額" not in fields:
        amounts = [
            int(a.replace(",", ""))
            for a in re.findall(r"[¥\\]\s*([\d,]+)", text)
        ]
        if amounts:
            fields["合計金額"] = max(amounts)

    match = re.search(r"T\d{13}", text)
    if match:
        fields["登録番号"] = match.group(0)

    return fields
