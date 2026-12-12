"""会社判定のデータ型。

判定材料と抽出材料は型で分ける:
  - 判定材料（RoutingEvidence / VendorEntry.routing_keywords）:
    会社名・別名・登録番号・その会社固有の語。会社を特定する材料
  - 抽出材料（テンプレートの項目ラベル等）: 金額や日付の場所を示す材料
項目ラベル（合計金額・消費税など）はどの会社にも出るため、
判定キーワードに入れることを型の検証で禁止する。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# どの伝票にも出る項目ラベル。判定材料にはならない。
FIELD_LABELS = frozenset(
    {
        "合計金額",
        "合計",
        "消費税",
        "消費税額",
        "内消費税",
        "請求金額",
        "ご請求金額",
        "お支払金額",
        "発行日",
        "請求日",
        "取引日",
        "日付",
        "登録番号",
        "請求書",
        "領収書",
        "明細",
        "内訳",
        "小計",
    }
)


@dataclass(frozen=True)
class RoutingEvidence:
    """会社判定の入力。正準テキストから判定材料だけを取り出したもの。"""

    text: str
    registration_numbers: tuple[str, ...] = ()

    @classmethod
    def from_text(cls, canonical_text: str) -> RoutingEvidence:
        numbers = tuple(re.findall(r"T\d{13}", canonical_text))
        return cls(text=canonical_text, registration_numbers=numbers)


@dataclass
class VendorEntry:
    """会社判定の登録簿の1件。"""

    id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    routing_keywords: list[str] = field(default_factory=list)
    exclude_routing_keywords: list[str] = field(default_factory=list)
    registration_number: str | None = None
    priority: int = 0  # 同点時の優先度。大きいほど優先

    def __post_init__(self) -> None:
        bad = [kw for kw in self.routing_keywords if kw in FIELD_LABELS]
        if bad:
            raise ValueError(
                f"項目ラベルは判定キーワードにできません: {bad}"
                "（抽出材料と判定材料の分離）"
            )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"id": self.id, "name": self.name}
        if self.aliases:
            data["aliases"] = self.aliases
        if self.routing_keywords:
            data["routing_keywords"] = self.routing_keywords
        if self.exclude_routing_keywords:
            data["exclude_routing_keywords"] = self.exclude_routing_keywords
        if self.registration_number:
            data["registration_number"] = self.registration_number
        if self.priority:
            data["priority"] = self.priority
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VendorEntry:
        return cls(
            id=data["id"],
            name=data["name"],
            aliases=list(data.get("aliases", [])),
            routing_keywords=list(data.get("routing_keywords", [])),
            exclude_routing_keywords=list(data.get("exclude_routing_keywords", [])),
            registration_number=data.get("registration_number"),
            priority=int(data.get("priority", 0)),
        )


@dataclass
class RouteCandidate:
    vendor_id: str
    vendor_name: str
    score: float
    reasons: list[str] = field(default_factory=list)
    priority: int = 0


@dataclass
class RouteResult:
    """会社判定の結果。採用できなければ vendor_id が None で fallback へ回る。"""

    vendor_id: str | None
    vendor_name: str | None
    confidence: float
    score: float
    reasons: list[str] = field(default_factory=list)
    candidates: list[RouteCandidate] = field(default_factory=list)
    fallback: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "vendor_id": self.vendor_id,
            "vendor_name": self.vendor_name,
            "confidence": self.confidence,
            "score": self.score,
            "reasons": self.reasons,
            "candidates": [
                {
                    "vendor_id": c.vendor_id,
                    "vendor_name": c.vendor_name,
                    "score": c.score,
                    "reasons": c.reasons,
                }
                for c in self.candidates
            ],
            "fallback": self.fallback,
        }
