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
    Document,
    FieldSpec,
    OcrItem,
    Page,
    PageRole,
    RegionKind,
    RoutingEvidence,
    Template,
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

__version__ = "0.4.0"

__all__ = [
    # 仕分け・仕訳・出力
    "AccountRule",
    # 保存・検索
    "CompanyStore",
    "ConfigurationError",
    # ドメイン型
    "Document",
    "DocumentError",
    "FieldSpec",
    "GenericCsvExporter",
    "JournalBuilder",
    "JournalEntry",
    "LlmRequest",
    "LlmTemplateProposer",
    "OcrItem",
    "Page",
    "PageRole",
    "ProcessResult",
    "RecordIndex",
    "RegionKind",
    "RoutingEvidence",
    "RuleBasedProposer",
    # 入口
    "Settings",
    "StorageError",
    "Template",
    "TemplateProposal",
    # テンプレート提案
    "TemplateProposer",
    # 会社判定
    "VendorRouter",
    # 例外
    "VoucherOcrError",
    "VoucherPipeline",
    "VoucherRecord",
    "__version__",
    "approve_proposal",
    "decide_account",
    "get_exporter",
    "guess_vendor_name",
    "register_exporter",
    "validate_fields",
]
