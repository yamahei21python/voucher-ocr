"""経理ソフト向けエクスポーター。

仕訳案（JournalEntry）の出力形式を差し替え可能にする層。
今回は汎用CSVのみ実装する。経理ソフトごとの個別形式は、``JournalExporter`` プロトコルを満たすクラスを書き、
``register_exporter("形式名", ...)`` で登録すれば追加できる。

出力されるのは下書きであり、経理ソフトへの取込・申請・確定は
人間が行う前提（このツールから自動確定はしない）。
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import ClassVar, Protocol, runtime_checkable

from .journal import JournalEntry


@runtime_checkable
class JournalExporter(Protocol):
    """仕訳案の出力形式。append=True で既存ファイルへ追記する。"""

    name: str

    def export(
        self, entries: list[JournalEntry], out_path: Path, append: bool = False
    ) -> Path: ...


def _csv_safe(value: object) -> object:
    """CSV数式注入対策: 先頭が = + - @ の文字列は引用符で無害化する。"""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


class GenericCsvExporter:
    """汎用CSVエクスポーター。

    列は経理ソフト取込の下地として素直な並びにし、
    要確認理由と証憑ファイル参照も一緒に残す。
    """

    name = "generic-csv"
    COLUMNS: ClassVar[list[str]] = [
        "取引日",
        "借方科目",
        "貸方科目",
        "金額",
        "消費税額",
        "税区分",
        "取引先",
        "摘要",
        "証憑ファイル",
        "要確認",
    ]

    def export(
        self, entries: list[JournalEntry], out_path: Path, append: bool = False
    ) -> Path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_header = not (append and out_path.exists())
        mode = "a" if append else "w"
        with open(out_path, mode, newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(self.COLUMNS)
            for entry in entries:
                writer.writerow(
                    [
                        _csv_safe(entry.date),
                        _csv_safe(entry.debit_account),
                        _csv_safe(entry.credit_account),
                        entry.amount if entry.amount is not None else "",
                        entry.tax_amount if entry.tax_amount is not None else "",
                        _csv_safe(entry.tax_category),
                        _csv_safe(entry.vendor),
                        _csv_safe(entry.summary),
                        _csv_safe(entry.evidence_file),
                        _csv_safe(" / ".join(entry.review_reasons)),
                    ]
                )
        return out_path


_EXPORTERS: dict[str, JournalExporter] = {
    GenericCsvExporter.name: GenericCsvExporter(),
    # 拡張点: 経理ソフトごとの個別形式は register_exporter() で追加する。
}


def register_exporter(name: str, exporter: JournalExporter) -> None:
    """エクスポーターを登録する（既存の名前は上書き）。"""
    _EXPORTERS[name] = exporter


def get_exporter(name: str) -> JournalExporter:
    if name not in _EXPORTERS:
        raise KeyError(
            f"未登録のエクスポート形式: {name}（登録済み: {sorted(_EXPORTERS)}）"
        )
    return _EXPORTERS[name]


def available_exporters() -> list[str]:
    return sorted(_EXPORTERS)
