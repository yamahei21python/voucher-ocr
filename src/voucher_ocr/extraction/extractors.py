"""テンプレート抽出（確定抽出の正本）。

抽出方式はレジストリで拡張できる。方式は Page（正準テキスト＋
読み順確定済み項目）と FieldSpec を受け取る。レイアウト推定には
依存しない: このモジュールは reading 層を import せず、項目の
layout 値も参照しない。推定が外れても枠・ラベル抽出は影響を受けない。
"""

from __future__ import annotations

import re
from typing import Any, Protocol

from ..domain.document import Page
from ..domain.selection import PageSelector, Purpose, select_pages
from ..domain.template import FieldSpec, Template, TemplateOptions
from .primitives import value_near_label
from .tables import parse_lines
from .values import (
    apply_replace,
    convert_value,
    parse_amount,
    preprocess_text,
)

__all__ = [
    "Extractor",
    "LabelExtractor",
    "LinesExtractor",
    "RegexExtractor",
    "RegionExtractor",
    "StaticExtractor",
    # 値整形の再公開（既存の呼び出し側向けではなく公開APIとして）
    "apply_replace",
    "convert_value",
    "extract_template_fields",
    "get_extractor",
    "parse_amount",
    "preprocess_text",
    "register_extractor",
]


class Extractor(Protocol):
    """1項目分の抽出方式。値が取れなければ None を返す。"""

    def extract(self, page: Page, spec: FieldSpec, options: TemplateOptions) -> Any: ...


class LabelExtractor:
    """ラベル方式: 原始操作 value_near_label でラベルの右/下の値を取る。"""

    def extract(
        self, page: Page, spec: FieldSpec, options: TemplateOptions
    ) -> str | None:
        found = value_near_label(page.items, spec.label or spec.name, spec.direction)
        return found.value_text if found else None


class RegionExtractor:
    """領域方式: 正準ページ画像に対する相対座標の枠の中の文字を取る。"""

    def extract(
        self, page: Page, spec: FieldSpec, options: TemplateOptions
    ) -> str | None:
        if not spec.region:
            return None
        width, height = page.size
        rx0, ry0 = spec.region[0] * width, spec.region[1] * height
        rx1, ry1 = spec.region[2] * width, spec.region[3] * height
        hits = [
            item
            for item in page.items
            if rx0 <= item.center[0] <= rx1 and ry0 <= item.center[1] <= ry1
        ]
        # 項目は読み順確定済み。その順のままつなぐ（並べ替え直さない）。
        return " ".join(item.text for item in hits) or None


class RegexExtractor:
    """regex方式: 正準テキストに正規表現を当てる。複数パターンは代替。"""

    def extract(self, page: Page, spec: FieldSpec, options: TemplateOptions) -> Any:
        text = preprocess_text(page.canonical_text, options)
        for pattern in spec.regex:
            values = [
                match.group(1) if match.groups() else match.group(0)
                for match in re.finditer(pattern, text, re.MULTILINE)
            ]
            if not values:
                continue
            values = [apply_replace(v, spec.replace) for v in values]
            return self._aggregate(values, spec, options)
        return None

    @staticmethod
    def _aggregate(values: list[str], spec: FieldSpec, options: TemplateOptions) -> Any:
        group = spec.group or "first"
        if group == "last":
            return convert_value(values[-1], spec.type, options)
        if group == "join":
            return convert_value(" ".join(values), spec.type, options)
        if group in ("sum", "min", "max"):
            numbers = [convert_value(v, spec.type or "float", options) for v in values]
            numbers = [n for n in numbers if isinstance(n, (int, float))]
            if not numbers:
                return None
            if group == "sum":
                result = sum(numbers)
            elif group == "min":
                result = min(numbers)
            else:
                result = max(numbers)
            if spec.type == "int" or all(isinstance(n, int) for n in numbers):
                return int(result)
            return result
        return convert_value(values[0], spec.type, options)


class StaticExtractor:
    """static方式: 会社ごとに常に同じ固定値を返す。"""

    def extract(self, page: Page, spec: FieldSpec, options: TemplateOptions) -> Any:
        return convert_value(spec.static_value, spec.type, options)


class LinesExtractor:
    """lines方式: 正準テキストから明細行を取る（tables.parse_lines）。"""

    def extract(
        self, page: Page, spec: FieldSpec, options: TemplateOptions
    ) -> list[dict[str, Any]] | None:
        return parse_lines(page.canonical_text, spec, options)


_EXTRACTORS: dict[str, Extractor] = {
    "label": LabelExtractor(),
    "region": RegionExtractor(),
    "regex": RegexExtractor(),
    "static": StaticExtractor(),
    "lines": LinesExtractor(),
}


def register_extractor(kind: str, extractor: Extractor) -> None:
    """抽出方式を登録する（既存の方式名は上書き）。"""
    _EXTRACTORS[kind] = extractor


def get_extractor(kind: str) -> Extractor:
    return _EXTRACTORS[kind]


def _coerce(value: Any, spec: FieldSpec, options: TemplateOptions) -> Any:
    """抽出値の最終整形。型指定があれば従い、無ければ金額らしい文字列だけ int 化。"""
    if isinstance(value, str):
        if spec.parser in ("label", "region"):
            value = apply_replace(value, spec.replace)
        if spec.type:
            return convert_value(value, spec.type, options)
        if (
            "¥" in value
            or "\\" in value
            or re.fullmatch(r"[\d,]+\s*円?", value.strip())
        ):
            amount = parse_amount(value)
            if amount is not None:
                return amount
    return value


def extract_template_fields(pages: list[Page], template: Template) -> dict[str, Any]:
    """テンプレートの各項目を、指定ページから抽出する。

    ページ選択（表紙除外を含む）は domain.selection に集約されている。
    同じ項目が複数ページで取れたら先に取れた値を優先する。
    static方式はページに依存しないため、ページが無くても値を返す。
    """
    merged: dict[str, Any] = {}
    for spec in template.fields:
        extractor = get_extractor(spec.parser)
        if spec.parser == "static":
            value = extractor.extract(Page(index=0), spec, template.options)
            if value is not None and value != "":
                merged[spec.name] = value
            continue
        selector = PageSelector.parse(spec.page)
        for page in select_pages(pages, selector, Purpose.EXTRACTION):
            value = extractor.extract(page, spec, template.options)
            if value is not None and value != "" and value != []:
                merged[spec.name] = _coerce(value, spec, template.options)
                break
    return merged
