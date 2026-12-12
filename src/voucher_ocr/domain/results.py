"""照合結果のデータ型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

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
            "numbers_primary": self.numbers_primary,
            "numbers_secondary": self.numbers_secondary,
        }


