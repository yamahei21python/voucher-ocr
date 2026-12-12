"""会社判定のデータ型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class VendorEntry:
    """会社判定の登録簿の1件。"""

    id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    registration_number: str | None = None
    priority: int = 0  # 同点時の優先度。大きいほど優先

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"id": self.id, "name": self.name}
        if self.aliases:
            data["aliases"] = self.aliases
        if self.keywords:
            data["keywords"] = self.keywords
        if self.exclude_keywords:
            data["exclude_keywords"] = self.exclude_keywords
        if self.registration_number:
            data["registration_number"] = self.registration_number
        if self.priority:
            data["priority"] = self.priority
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VendorEntry":
        return cls(
            id=data["id"],
            name=data["name"],
            aliases=list(data.get("aliases", [])),
            keywords=list(data.get("keywords", [])),
            exclude_keywords=list(data.get("exclude_keywords", [])),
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
                {"vendor_id": c.vendor_id, "vendor_name": c.vendor_name,
                 "score": c.score, "reasons": c.reasons}
                for c in self.candidates
            ],
            "fallback": self.fallback,
        }
