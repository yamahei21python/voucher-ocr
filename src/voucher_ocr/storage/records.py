"""伝票レコードの保存と検索インデックス。

伝票1件ごとの仕分け結果をレコードとして持ち、経理ソフトで過去分を
検索しなくても手元で確認・検索できるようにする。

位置づけ:
  - 正本は会社フォルダの results/*.json（人間が直接読める）
  - SQLite の index.db は検索用の索引であり、正本からいつでも
    再構築できる（壊れたら消して rebuild すればよい）
"""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import Settings

logger = logging.getLogger(__name__)


@dataclass
class VoucherRecord:
    """伝票1件の仕分け結果レコード。"""

    record_id: str  # 証憑ファイルの sha256
    date: str = ""  # 取引日 YYYY-MM-DD
    vendor: str = ""  # 取引先
    total_amount: int | None = None
    tax_amount: int | None = None
    tax_category: str = ""
    debit_account: str = ""
    credit_account: str = ""
    summary: str = ""
    evidence_file: str = ""  # 証憑ファイル参照
    raw_text: str = ""  # OCR生テキスト
    ensemble_verdict: str = ""  # agree / needs_review / single / ""
    review_reasons: list[str] = field(default_factory=list)
    processed_at: str = ""  # 処理日時 ISO8601
    result_path: str = ""  # 正本JSONのパス

    @property
    def needs_review(self) -> bool:
        return bool(self.review_reasons)

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "date": self.date,
            "vendor": self.vendor,
            "total_amount": self.total_amount,
            "tax_amount": self.tax_amount,
            "tax_category": self.tax_category,
            "debit_account": self.debit_account,
            "credit_account": self.credit_account,
            "summary": self.summary,
            "evidence_file": self.evidence_file,
            "raw_text": self.raw_text,
            "ensemble_verdict": self.ensemble_verdict,
            "review_reasons": self.review_reasons,
            "processed_at": self.processed_at,
            "result_path": self.result_path,
        }

    @classmethod
    def from_result_payload(
        cls, payload: dict[str, Any], result_path: Path | str = ""
    ) -> VoucherRecord:
        """results/*.json の中身からレコードを作る（再構築用）。"""
        fields = payload.get("fields") or {}
        journal = payload.get("journal") or {}
        ensemble = payload.get("ensemble") or {}
        return cls(
            record_id=str(payload.get("sha256", "")),
            date=str(journal.get("date") or fields.get("取引日", "")),
            vendor=str(payload.get("vendor", "")),
            total_amount=journal.get("amount", fields.get("合計金額")),
            tax_amount=journal.get("tax_amount", fields.get("消費税額")),
            tax_category=str(journal.get("tax_category", "")),
            debit_account=str(journal.get("debit_account", "")),
            credit_account=str(journal.get("credit_account", "")),
            summary=str(journal.get("summary", "")),
            evidence_file=str(journal.get("evidence_file", "")),
            raw_text=str(payload.get("raw_text", "")),
            ensemble_verdict=str(ensemble.get("verdict", "")),
            review_reasons=list(payload.get("review_reasons") or []),
            processed_at=str(payload.get("processed_at", "")),
            result_path=str(result_path),
        )


_SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    record_id TEXT PRIMARY KEY,
    date TEXT,
    vendor TEXT,
    total_amount INTEGER,
    tax_amount INTEGER,
    tax_category TEXT,
    debit_account TEXT,
    credit_account TEXT,
    summary TEXT,
    evidence_file TEXT,
    raw_text TEXT,
    ensemble_verdict TEXT,
    review_reasons TEXT,
    processed_at TEXT,
    result_path TEXT
);
CREATE INDEX IF NOT EXISTS idx_records_vendor ON records(vendor);
CREATE INDEX IF NOT EXISTS idx_records_date ON records(date);
CREATE INDEX IF NOT EXISTS idx_records_amount ON records(total_amount);
"""


class RecordIndex:
    """SQLite による検索インデックス（正本JSONから再構築可能）。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db_path = settings.index_path

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.executescript(_SCHEMA)
        return conn

    def upsert(self, record: VoucherRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(record_id) DO UPDATE SET
                    date=excluded.date, vendor=excluded.vendor,
                    total_amount=excluded.total_amount,
                    tax_amount=excluded.tax_amount,
                    tax_category=excluded.tax_category,
                    debit_account=excluded.debit_account,
                    credit_account=excluded.credit_account,
                    summary=excluded.summary,
                    evidence_file=excluded.evidence_file,
                    raw_text=excluded.raw_text,
                    ensemble_verdict=excluded.ensemble_verdict,
                    review_reasons=excluded.review_reasons,
                    processed_at=excluded.processed_at,
                    result_path=excluded.result_path
                """,
                (
                    record.record_id,
                    record.date,
                    record.vendor,
                    record.total_amount,
                    record.tax_amount,
                    record.tax_category,
                    record.debit_account,
                    record.credit_account,
                    record.summary,
                    record.evidence_file,
                    record.raw_text,
                    record.ensemble_verdict,
                    json.dumps(record.review_reasons, ensure_ascii=False),
                    record.processed_at,
                    record.result_path,
                ),
            )

    def search(
        self,
        vendor: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        amount_min: int | None = None,
        amount_max: int | None = None,
        account: str | None = None,
        keyword: str | None = None,
        needs_review_only: bool = False,
        limit: int = 100,
    ) -> list[VoucherRecord]:
        """取引先・日付範囲・金額範囲・科目・キーワードで検索する。

        キーワードは摘要・OCR生テキスト・取引先への部分一致。
        科目は借方・貸方のどちらかに一致すればよい。
        """
        conditions: list[str] = []
        params: list[Any] = []
        if vendor:
            conditions.append("vendor LIKE ?")
            params.append(f"%{vendor}%")
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        if amount_min is not None:
            conditions.append("total_amount >= ?")
            params.append(amount_min)
        if amount_max is not None:
            conditions.append("total_amount <= ?")
            params.append(amount_max)
        if account:
            conditions.append("(debit_account LIKE ? OR credit_account LIKE ?)")
            params += [f"%{account}%", f"%{account}%"]
        if keyword:
            conditions.append("(summary LIKE ? OR raw_text LIKE ? OR vendor LIKE ?)")
            params += [f"%{keyword}%"] * 3
        if needs_review_only:
            conditions.append("review_reasons != '[]'")
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = (
            f"SELECT * FROM records {where} "
            "ORDER BY date DESC, processed_at DESC LIMIT ?"
        )
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_record(row) for row in rows]

    def rebuild(self) -> int:
        """正本JSON（companies/*/results/*.json）から索引を作り直す。

        戻り値は取り込んだレコード数。
        """
        companies = self.settings.companies_dir
        count = 0
        with self._connect() as conn:
            conn.execute("DELETE FROM records")
        if not companies.exists():
            return 0
        for result_path in sorted(companies.glob("*/results/*.json")):
            try:
                payload = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                logger.warning("結果JSONを読めませんでした %s: %s", result_path, exc)
                continue
            record = VoucherRecord.from_result_payload(payload, result_path)
            if not record.record_id:
                continue
            self.upsert(record)
            count += 1
        return count

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> VoucherRecord:
        return VoucherRecord(
            record_id=row["record_id"],
            date=row["date"] or "",
            vendor=row["vendor"] or "",
            total_amount=row["total_amount"],
            tax_amount=row["tax_amount"],
            tax_category=row["tax_category"] or "",
            debit_account=row["debit_account"] or "",
            credit_account=row["credit_account"] or "",
            summary=row["summary"] or "",
            evidence_file=row["evidence_file"] or "",
            raw_text=row["raw_text"] or "",
            ensemble_verdict=row["ensemble_verdict"] or "",
            review_reasons=json.loads(row["review_reasons"] or "[]"),
            processed_at=row["processed_at"] or "",
            result_path=row["result_path"] or "",
        )


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
