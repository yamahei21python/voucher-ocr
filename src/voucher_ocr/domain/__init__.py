"""ドメインのデータ型。"""
from .document import Box, Document, OcrItem, Page, PageRole, PageSize
from .results import EnsembleResult
from .template import FieldSpec, Template, TemplateOptions
from .vendor import RouteCandidate, RouteResult, VendorEntry

__all__ = ["Box", "Document", "OcrItem", "Page", "PageRole", "PageSize",
           "EnsembleResult", "FieldSpec", "Template", "TemplateOptions",
           "RouteCandidate", "RouteResult", "VendorEntry"]
