"""voucher-ocr: 伝票OCRツール（ローカル完結）。

会社判定ルーティング + テンプレート抽出 + 検算 + 仕訳案（下書き）出力。
申請・確定は人間が行う前提で、自動確定はしない。
"""

from .config import Settings
from .exporters import GenericCsvExporter, get_exporter, register_exporter
from .journal import JournalBuilder, JournalEntry
from .models import Document, FieldSpec, OcrItem, Page, PageRole, Template
from .pipeline import ProcessResult, VoucherPipeline
from .proposer import (
    LlmRequest,
    LlmTemplateProposer,
    RuleBasedProposer,
    TemplateProposal,
    TemplateProposer,
)
from .records import RecordIndex, VoucherRecord
from .router import VendorRouter, guess_vendor_name
from .store import CompanyStore

__version__ = "0.1.0"

__all__ = [
    "Settings",
    "VoucherPipeline",
    "ProcessResult",
    "CompanyStore",
    "RecordIndex",
    "VoucherRecord",
    "RuleBasedProposer",
    "LlmRequest",
    "LlmTemplateProposer",
    "TemplateProposal",
    "TemplateProposer",
    "VendorRouter",
    "guess_vendor_name",
    "JournalBuilder",
    "JournalEntry",
    "GenericCsvExporter",
    "get_exporter",
    "register_exporter",
    "Document",
    "FieldSpec",
    "OcrItem",
    "Page",
    "PageRole",
    "Template",
    "__version__",
]
