"""処理の流れ（パイプライン）。

GUI / CLI はこの層だけを呼ぶ。判定・抽出・検算・保存の
組み合わせはここに集約し、画面側に業務ロジックを持たせない。

流れ:
  1. read_and_guess: 伝票を読んで会社名候補を推測する
  2. 人間が会社名を確認・修正する（GUI）
  3. process: 会社フォルダへ保存し、テンプレート抽出＋汎用抽出、
     税額検算、2エンジン照合を行い、結果JSONと台帳に残す
"""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .accounting.exporters import get_exporter
from .accounting.journal import JournalBuilder, JournalEntry
from .accounting.validate import validate_fields
from .config import Settings
from .domain import Document, EnsembleResult, RouteResult
from .domain.vendor import RoutingEvidence
from .extraction.fields import extract_fields
from .extraction.proposal import RuleBasedProposer, TemplateProposal, TemplateProposer
from .extraction.tables import cross_check_detail
from .reading.engines.base import OcrEngine
from .reading.engines.ensemble import EnsembleChecker
from .reading.engines.ndlocr import NdlocrEngine
from .reading.engines.rapidocr import RapidOcrEngine
from .reading.layout import table_grid
from .reading.reader import DocumentReader
from .routing import VendorRouter, guess_vendor_name
from .storage.companies import CompanyStore, file_hash
from .storage.records import RecordIndex, VoucherRecord, now_iso

logger = logging.getLogger(__name__)


@dataclass
class ProcessResult:
    vendor: str
    fields: dict[str, Any] = field(default_factory=dict)
    review_reasons: list[str] = field(default_factory=list)
    ensemble: EnsembleResult | None = None
    result_path: Path | None = None
    stored_file: Path | None = None
    duplicate_of: str | None = None
    journal_entry: JournalEntry | None = None
    learned_alias: bool = False
    field_sources: dict[str, str] = field(default_factory=dict)
    log: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return bool(self.review_reasons)


class VoucherPipeline:
    """部品を組み立てた処理パイプライン。エンジンは差し替え可能。"""

    def __init__(
        self,
        settings: Settings | None = None,
        engine: OcrEngine | None = None,
        ensemble_checker: EnsembleChecker | None = None,
        store: CompanyStore | None = None,
    ) -> None:
        self.settings = settings or Settings()
        self.store = store or CompanyStore(self.settings)
        self.engine = engine or RapidOcrEngine(
            model=self.settings.ocr_model,
            profile=self.settings.ocr_profile,
            cache_path=self.settings.tune_cache_path,
        )
        if ensemble_checker is not None:
            self.ensemble_checker = ensemble_checker
        else:
            secondary = NdlocrEngine()
            self.ensemble_checker = EnsembleChecker(
                primary=self.engine,
                secondary=secondary if secondary.available() else None,
            )
        self.reader = DocumentReader(self.engine, self.settings)
        self.index = RecordIndex(self.settings)

    def router(self) -> VendorRouter:
        return VendorRouter(
            self.store.load_registry(),
            threshold=self.settings.route_threshold,
            margin=self.settings.route_margin,
        )

    # -- 読み取りと会社名推測 ----------------------------------------------

    def read_and_guess(self, path: Path) -> tuple[Document, str, RouteResult]:
        document = self.reader.read(path)
        guessed, route_result = guess_vendor_name(
            RoutingEvidence.from_text(document.canonical_text), self.router()
        )
        return document, guessed, route_result

    def propose_template(
        self,
        path: Path,
        vendor: str,
        proposer: TemplateProposer | None = None,
    ) -> TemplateProposal:
        """新規会社向けにテンプレート案を作る。保存はしない。

        案は枠登録エディタ等で人間が修正・確認して初めて保存される。
        proposer を差し替えれば LLM 提案にも切り替えられる。
        """
        proposer = proposer or RuleBasedProposer()
        with tempfile.TemporaryDirectory() as tmp:
            pages = self.reader.ocr_pages(path, Path(tmp))
        return proposer.propose(pages, vendor)

    def search_records(self, **conditions: Any) -> list[VoucherRecord]:
        """過去の伝票レコードを検索する（GUI検索の接続点でもある）。"""
        return self.index.search(**conditions)

    def check_duplicate(self, vendor: str, path: Path) -> str | None:
        return self.store.find_duplicate(vendor, file_hash(path))

    # -- 本処理 -------------------------------------------------------------

    def process(
        self,
        path: Path,
        vendor: str,
        document: Document | None = None,
        guessed_vendor: str = "",
        use_ensemble: bool | None = None,
        allow_duplicate: bool = False,
    ) -> ProcessResult:
        """会社名確定後の処理。重複時は保存せず duplicate_of を返す。"""
        if use_ensemble is None:
            use_ensemble = self.settings.ensemble_default
        result = ProcessResult(vendor=vendor)

        self.store.ensure_company(vendor)
        if guessed_vendor and self.store.learn_alias(guessed_vendor, vendor):
            result.learned_alias = True
            result.log.append(f"別名として学習: {guessed_vendor} → {vendor}")

        digest = file_hash(path)
        duplicate = self.store.find_duplicate(vendor, digest)
        if duplicate and not allow_duplicate:
            result.duplicate_of = duplicate
            return result

        if document is None:
            document = self.reader.read(path)

        template = self.store.load_template(vendor)
        # 抽出は1箇所（extraction.fields.extract_fields）で行う。
        # テンプレートが正本、汎用抽出は欠けた項目だけを埋める
        # フォールバックであり、出所は ExtractedFields.sources に残る。
        pages = document.pages
        if template.fields and not pages:
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    pages = self.reader.ocr_pages(path, Path(tmp))
            except Exception as exc:  # noqa: BLE001 任意処理の失敗で本処理を止めない
                logger.warning("テンプレート抽出用OCRを省略: %s", exc)
                result.log.append(f"テンプレート抽出用OCRを省略: {exc}")
        extracted = extract_fields(pages, document.canonical_text, template)
        fields = extracted.values
        result.field_sources = {
            name: source.value for name, source in extracted.sources.items()
        }
        # 明細の二経路（lines確定抽出 vs 表格子）を突き合わせて検算する
        grids = [table_grid(page.items) for page in pages]

        review_reasons = validate_fields(
            fields,
            self.settings.tax_rates,
            required_fields=template.required_fields or None,
        )
        review_reasons += cross_check_detail(fields, template, grids)

        ensemble_result: EnsembleResult | None = None
        if use_ensemble:
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    target = self.reader.first_page_image(path, Path(tmp))
                    primary_text = (
                        document.pages[0].text
                        if document.pages and document.method == "OCR"
                        else None
                    )
                    ensemble_result = self.ensemble_checker.check(
                        target, primary_text=primary_text
                    )
                result.log.append(f"2エンジン照合: {ensemble_result.verdict}")
                review_reasons += ensemble_result.reasons
            except Exception as exc:  # noqa: BLE001 照合は補助であり本処理を止めない
                logger.warning("2エンジン照合を省略: %s", exc)
                result.log.append(f"2エンジン照合を省略: {exc}")

        stored = self.store.store_original(vendor, path)
        # 仕訳案（下書き）を生成する。申請・確定は人間が行う。
        journal_entry = JournalBuilder().build(
            vendor=vendor,
            fields=fields,
            template=template,
            evidence_file=stored,
            review_reasons=review_reasons,
        )
        payload = {
            "schema_version": 1,
            "vendor": vendor,
            "source_file": stored.name,
            "sha256": digest,
            "fields": fields,
            "review_reasons": review_reasons,
            "ensemble": ensemble_result.to_dict() if ensemble_result else None,
            "journal": journal_entry.to_dict(),
            "raw_text": document.text,
            "processed_at": now_iso(),
        }
        result_path = self.store.save_result(vendor, path.stem, payload)
        # 検索インデックスへ登録（正本は上のJSON、索引は再構築可能）
        try:
            self.index.upsert(VoucherRecord.from_result_payload(payload, result_path))
        except Exception as exc:  # noqa: BLE001 索引は再構築可能な派生物
            logger.warning("検索インデックス登録を省略: %s", exc)
            result.log.append(f"検索インデックス登録を省略: {exc}")
        self.store.append_ledger(vendor, fields, stored.name, bool(review_reasons))
        if self.settings.export_journal:
            try:
                exporter = get_exporter(self.settings.export_format)
                exporter.export(
                    [journal_entry], self.settings.journal_path, append=True
                )
                result.log.append(
                    f"仕訳案を出力: {self.settings.journal_path}"
                    f"（{exporter.name}、下書き）"
                )
            except Exception as exc:  # noqa: BLE001 出力失敗で保存済み結果を無効にしない
                logger.warning("仕訳案の出力を省略: %s", exc)
                result.log.append(f"仕訳案の出力を省略: {exc}")

        result.fields = fields
        result.review_reasons = review_reasons
        result.ensemble = ensemble_result
        result.result_path = result_path
        result.stored_file = stored
        result.journal_entry = journal_entry
        result.log.append(f"保存: {stored}")
        return result
