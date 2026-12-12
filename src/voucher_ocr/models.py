"""ドメインのデータ型。

モジュール間の受け渡しは dict ではなく、ここの dataclass を使う。
JSON への保存形式との変換は各型の ``to_dict`` / ``from_dict`` が担う。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

# OCRが返す文字の四隅座標 ((x, y), ...) 。座標を持たないエンジンでは空。
Box = tuple[tuple[float, float], ...]
PageSize = tuple[int, int]


class PageRole(str, Enum):
    """複数ページPDFにおけるページの役割。"""

    COVER = "表紙"
    INVOICE = "請求書"
    DETAIL = "明細"
    RECEIPT = "領収書"
    UNKNOWN = "不明"


@dataclass(frozen=True)
class OcrItem:
    """OCRで読み取った1つの文字列と、その位置。"""

    text: str
    box: Box = ()
    score: float | None = None

    @property
    def center(self) -> tuple[float, float]:
        if not self.box:
            return (0.0, 0.0)
        xs = [p[0] for p in self.box]
        ys = [p[1] for p in self.box]
        return (sum(xs) / len(xs), sum(ys) / len(ys))

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """(left, top, right, bottom) の外接矩形。"""
        if not self.box:
            return (0.0, 0.0, 0.0, 0.0)
        xs = [p[0] for p in self.box]
        ys = [p[1] for p in self.box]
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass
class Page:
    """伝票の1ページ分のOCR結果。"""

    index: int
    items: list[OcrItem] = field(default_factory=list)
    size: PageSize = (0, 0)
    role: PageRole = PageRole.UNKNOWN
    image_path: Path | None = None

    @property
    def text(self) -> str:
        return "\n".join(item.text for item in self.items)


@dataclass
class Document:
    """読み取り済みの伝票1件（前提: 1ファイル = 1社分）。"""

    path: Path
    text: str
    method: str  # "テキスト層" / "OCR"
    pages: list[Page] = field(default_factory=list)


@dataclass
class FieldSpec:
    """テンプレートにおける1項目の抽出指定。

    教え方は2種類（併用可）:
      - ラベル方式: ``label`` の右/下にある値を取る
      - 領域方式: ``region``（相対座標 [left, top, right, bottom]）の中の文字を取る
    ``page`` は見るページの指定。"any" / "first" / "last" / 役割名（例: "請求書"）。
    """

    field: str
    label: str | None = None
    region: list[float] | None = None
    direction: str = "right"
    page: str = "any"
    sample_crop: str | None = None
    sample_text: str = ""

    @property
    def kind(self) -> str:
        """抽出方式の名前。extractors レジストリのキーになる。"""
        return "region" if self.region else "label"

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"field": self.field}
        if self.label:
            data["label"] = self.label
            data["direction"] = self.direction
        if self.region:
            data["region"] = self.region
        if self.page != "any":
            data["page"] = self.page
        if self.sample_crop:
            data["sample_crop"] = self.sample_crop
        if self.sample_text:
            data["sample_text"] = self.sample_text
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FieldSpec":
        return cls(
            field=data["field"],
            label=data.get("label"),
            region=data.get("region"),
            direction=data.get("direction", "right"),
            page=data.get("page", "any"),
            sample_crop=data.get("sample_crop"),
            sample_text=data.get("sample_text", ""),
        )


@dataclass
class Template:
    """会社ごとの抽出テンプレート。

    抽出指定に加え、仕訳案のための既定値（勘定科目・税区分・摘要）を持つ。
    会社ごとに科目が決まる運用を想定し、未設定の場合は仕訳案に
    「要確認」として残る（自動で科目を決め打ちしない）。
    """

    vendor: str
    total_label: str = "合計金額"
    tax_label: str = "消費税"
    date_label: str = "発行日"
    fields: list[FieldSpec] = field(default_factory=list)
    # 仕訳案の既定値
    debit_account: str = ""  # 借方科目（例: 通信費、水道光熱費）
    credit_account: str = ""  # 貸方科目（例: 未払金、現金、普通預金）
    tax_category: str = ""  # 税区分（例: 課税仕入10%、課税仕入8%）
    summary_template: str = ""  # 摘要の雛形。{vendor} 等を差し込める

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "vendor": self.vendor,
            "total_label": self.total_label,
            "tax_label": self.tax_label,
            "date_label": self.date_label,
            "fields": [spec.to_dict() for spec in self.fields],
        }
        accounting = {
            key: value
            for key, value in {
                "debit_account": self.debit_account,
                "credit_account": self.credit_account,
                "tax_category": self.tax_category,
                "summary_template": self.summary_template,
            }.items()
            if value
        }
        if accounting:
            data["accounting"] = accounting
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Template":
        # 旧試作の雛形では fields が項目名の文字列リストだったため、
        # dict でない要素は読み飛ばす（後方互換）。
        specs = [
            FieldSpec.from_dict(item)
            for item in data.get("fields", [])
            if isinstance(item, dict) and item.get("field")
        ]
        accounting = data.get("accounting") or {}
        return cls(
            vendor=data.get("vendor", ""),
            total_label=data.get("total_label", "合計金額"),
            tax_label=data.get("tax_label", "消費税"),
            date_label=data.get("date_label", "発行日"),
            fields=specs,
            debit_account=accounting.get("debit_account", ""),
            credit_account=accounting.get("credit_account", ""),
            tax_category=accounting.get("tax_category", ""),
            summary_template=accounting.get("summary_template", ""),
        )


@dataclass
class VendorEntry:
    """会社判定の登録簿（レジストリ）の1件。"""

    id: str
    vendor: str
    aliases: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    registration_number: str | None = None
    total_label: str = "合計金額"
    tax_label: str = "消費税"

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "vendor": self.vendor,
            "aliases": self.aliases,
            "keywords": self.keywords,
            "template": {
                "total_label": self.total_label,
                "tax_label": self.tax_label,
            },
        }
        if self.registration_number:
            data["registration_number"] = self.registration_number
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VendorEntry":
        template = data.get("template") or {}
        return cls(
            id=data.get("id") or data["vendor"],
            vendor=data["vendor"],
            aliases=list(data.get("aliases", [])),
            keywords=list(data.get("keywords", [])),
            registration_number=data.get("registration_number"),
            total_label=template.get("total_label", "合計金額"),
            tax_label=template.get("tax_label", "消費税"),
        )


@dataclass
class RouteCandidate:
    entry_id: str
    vendor: str
    score: float
    reasons: list[str] = field(default_factory=list)


@dataclass
class RouteResult:
    """会社判定の結果（Jev風: choice + confidence + fallback）。"""

    choice: str | None
    vendor: str | None
    confidence: float
    score: float
    reasons: list[str] = field(default_factory=list)
    candidates: list[RouteCandidate] = field(default_factory=list)
    fallback: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "choice": self.choice,
            "vendor": self.vendor,
            "confidence": self.confidence,
            "score": self.score,
            "reasons": self.reasons,
            "candidates": [
                {
                    "id": c.entry_id,
                    "vendor": c.vendor,
                    "score": c.score,
                    "reasons": c.reasons,
                }
                for c in self.candidates
            ],
            "fallback": self.fallback,
        }


@dataclass
class EnsembleResult:
    """2エンジン照合の結果。"""

    verdict: str  # "agree" / "needs_review" / "single"
    numbers_primary: list[int] | None = None
    numbers_secondary: list[int] | None = None
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "numbers_rapidocr": self.numbers_primary,
            "numbers_ndlocr": self.numbers_secondary,
        }


def region_from_drag(
    x0: float, y0: float, x1: float, y1: float, disp_w: float, disp_h: float
) -> list[float]:
    """表示上のドラッグ座標を相対座標 [left, top, right, bottom] に変換する。"""
    left, right = sorted([x0, x1])
    top, bottom = sorted([y0, y1])
    return [
        round(left / disp_w, 4),
        round(top / disp_h, 4),
        round(right / disp_w, 4),
        round(bottom / disp_h, 4),
    ]
