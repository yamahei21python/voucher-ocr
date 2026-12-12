"""抽出結果の合流。優先順位を型と1つの関数で明示する。

- テンプレート抽出が正本（人間が承認した枠・ラベル・パターン）
- 汎用抽出はフォールバック。テンプレートで取れなかった項目だけを埋める
各値の出所（FieldSource）を保持し、どこから来た値か追えるようにする。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..domain.document import Page
from ..domain.template import Template


class FieldSource(str, Enum):
    TEMPLATE = "テンプレート"
    GENERIC_FALLBACK = "汎用フォールバック"


@dataclass
class ExtractedFields:
    """抽出値と、その出所。"""

    values: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, FieldSource] = field(default_factory=dict)

    def __contains__(self, name: str) -> bool:
        return name in self.values

    def get(self, name: str, default: Any = None) -> Any:
        return self.values.get(name, default)


def merge_fields(
    template_fields: dict[str, Any],
    generic_fields: dict[str, Any],
) -> ExtractedFields:
    """テンプレートを正とし、汎用は欠けた項目だけを埋める。"""
    merged = ExtractedFields()
    for name, value in template_fields.items():
        merged.values[name] = value
        merged.sources[name] = FieldSource.TEMPLATE
    for name, value in generic_fields.items():
        if name not in merged.values:
            merged.values[name] = value
            merged.sources[name] = FieldSource.GENERIC_FALLBACK
    return merged


def extract_fields(
    pages: list[Page],
    canonical_text: str,
    template: Template,
) -> ExtractedFields:
    """1伝票分の抽出を1箇所で行う入口。

    pages が無い（テキスト層のみ）場合は汎用抽出だけになる。
    """
    from .extractors import extract_template_fields
    from .generic import extract_generic_fields

    template_fields = (
        extract_template_fields(pages, template) if template.fields else {}
    )
    generic_fields = extract_generic_fields(canonical_text, template)
    return merge_fields(template_fields, generic_fields)
