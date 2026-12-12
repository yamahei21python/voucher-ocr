"""ドメインのデータ型。"""

from .document import (
    Box,
    Document,
    OcrItem,
    Page,
    PageRole,
    PageSize,
    RegionKind,
)
from .results import EnsembleResult
from .selection import PageSelector, Purpose, select_pages, visible_items
from .template import FieldSpec, Template, TemplateOptions
from .vendor import (
    RouteCandidate,
    RouteResult,
    RoutingEvidence,
    VendorEntry,
)

__all__ = [
    "Box",
    "Document",
    "EnsembleResult",
    "FieldSpec",
    "OcrItem",
    "Page",
    "PageRole",
    "PageSelector",
    "PageSize",
    "Purpose",
    "RegionKind",
    "RouteCandidate",
    "RouteResult",
    "RoutingEvidence",
    "Template",
    "TemplateOptions",
    "VendorEntry",
    "select_pages",
    "visible_items",
]
