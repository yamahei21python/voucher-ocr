"""voucher-ocr: 伝票OCRツール（ローカル完結）。

会社判定 + テンプレート抽出 + 検算 + 仕訳案（下書き）出力。
申請・確定は人間が行う前提で、自動確定はしない。

公開APIはここに集約する。内部モジュールの詳細は
``voucher_ocr.domain`` / ``reading`` / ``extraction`` /
``accounting`` / ``storage`` の各パッケージを参照。
"""

from .accounting import (
    AccountRule,
    GenericCsvExporter,
    JournalBuilder,
    JournalEntry,
    decide_account,
    get_exporter,
    register_exporter,
    validate_fields,
)
from .config import Settings
from .domain import (
    Document, FieldSpec, OcrItem, Page, PageRole, RegionKind,
    RoutingEvidence, Template,
)
from .errors import (
    ConfigurationError,
    DocumentError,
    StorageError,
    VoucherOcrError,
)
from .extraction.proposal import (
    LlmRequest,
    LlmTemplateProposer,
    RuleBasedProposer,
    TemplateProposal,
    TemplateProposer,
    approve_proposal,
)
from .pipeline import ProcessResult, VoucherPipeline
from .routing import VendorRouter, guess_vendor_name
from .storage import CompanyStore, RecordIndex, VoucherRecord

__version__ = "0.3.0"

__all__ = [
    # 入口
    "Settings",
    "VoucherPipeline",
    "ProcessResult",
    # ドメイン型
    "Document",
    "Page",
    "PageRole",
    "OcrItem",
    "FieldSpec",
    "Template",
    "RegionKind",
    "RoutingEvidence",
    # 会社判定
    "VendorRouter",
    "guess_vendor_name",
    # テンプレート提案
    "TemplateProposer",
    "TemplateProposal",
    "RuleBasedProposer",
    "LlmTemplateProposer",
    "LlmRequest",
    "approve_proposal",
    # 仕分け・仕訳・出力
    "AccountRule",
    "decide_account",
    "validate_fields",
    "JournalBuilder",
    "JournalEntry",
    "GenericCsvExporter",
    "register_exporter",
    "get_exporter",
    # 保存・検索
    "CompanyStore",
    "RecordIndex",
    "VoucherRecord",
    # 例外
    "VoucherOcrError",
    "ConfigurationError",
    "DocumentError",
    "StorageError",
    "__version__",
]
