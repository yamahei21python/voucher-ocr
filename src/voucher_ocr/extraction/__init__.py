"""項目抽出とテンプレート提案。

確定抽出（extractors）はレイアウト推定に依存しない。
提案（proposal）は推定を材料に案を作り、承認後に正本になる。
"""

from .extractors import (
    Extractor,
    LabelExtractor,
    LinesExtractor,
    RegexExtractor,
    RegionExtractor,
    StaticExtractor,
    extract_template_fields,
    get_extractor,
    register_extractor,
)
from .fields import ExtractedFields, FieldSource, extract_fields, merge_fields
from .generic import extract_generic_fields
from .primitives import (
    LabeledValue,
    discover_key_values,
    key_value_pairs,
    value_near_label,
)
from .values import parse_amount

__all__ = [
    "ExtractedFields",
    "Extractor",
    "FieldSource",
    "LabelExtractor",
    "LabeledValue",
    "LinesExtractor",
    "RegexExtractor",
    "RegionExtractor",
    "StaticExtractor",
    "discover_key_values",
    "extract_fields",
    "extract_generic_fields",
    "extract_template_fields",
    "get_extractor",
    "key_value_pairs",
    "merge_fields",
    "parse_amount",
    "register_extractor",
    "value_near_label",
]
