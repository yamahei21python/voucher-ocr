"""会社判定ルーティング（Jev風の型付き判定をローカルで実装）。

入力テキスト（会社名だけでもOCR全文でも可）から、どの会社の
テンプレートを使うかを choice + confidence + fallback で返す。
判定材料は RoutingEvidence（会社名・別名・判定キーワード・登録番号）のみで、
金額や日付の判定はここでは行わない（OCR＋スクリプト側の仕事）。
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .domain.vendor import (
    RouteCandidate,
    RouteResult,
    RoutingEvidence,
    VendorEntry,
)

# 初期登録簿。運用の中で会社が増えたら登録簿ファイル側に追記される。
DEFAULT_REGISTRY: list[VendorEntry] = [
    VendorEntry(
        id="kansai-electric",
        name="関西電力",
        aliases=["関西電力株式会社", "KEPCO"],
        routing_keywords=["電気料金", "ご使用量", "検針"],
    ),
    VendorEntry(
        id="osaka-gas",
        name="大阪ガス",
        aliases=["大阪瓦斯", "Daigas"],
        routing_keywords=["ガス料金", "ご使用量"],
    ),
    VendorEntry(
        id="jr-west",
        name="JR西日本",
        aliases=["西日本旅客鉄道"],
        routing_keywords=["乗車券", "きっぷ"],
    ),
    VendorEntry(
        id="japan-post",
        name="日本郵便",
        aliases=["郵便局"],
        routing_keywords=["切手", "郵便料金"],
    ),
]


def normalize(text: str | None) -> str:
    """照合用に表記をそろえる（全半角・空白・法人格の除去）。"""
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = re.sub(r"[\s　・,，.。()（）\[\]]", "", normalized)
    normalized = normalized.replace("株式会社", "").replace("有限会社", "")
    return normalized.lower()


def score_entry(
    entry: VendorEntry, text_norm: str, text_raw: str
) -> tuple[float, list[str]]:
    """登録簿1件に対する一致スコア（0〜1）と、その理由を返す。

    除外キーワードに当たった場合はスコア0で候補から外す
    （似た会社名・別会社の伝票を取り違えないため）。
    """
    for keyword in entry.exclude_routing_keywords:
        if normalize(keyword) and normalize(keyword) in text_norm:
            return 0.0, [f"除外キーワード:{keyword}"]
    score = 0.0
    reasons: list[str] = []
    names = [entry.name, *entry.aliases]

    matched = False
    for name in names:
        normalized = normalize(name)
        if normalized and normalized in text_norm:
            score += 0.75
            reasons.append(f"会社名一致:{name}")
            matched = True
            break
    if not matched and len(text_norm) <= 30:
        # 短い入力（会社名だけ）のときは、OCR誤読をあいまい一致で吸収する
        best = max(
            (SequenceMatcher(None, normalize(n), text_norm).ratio() for n in names),
            default=0.0,
        )
        if best >= 0.6:
            score += 0.85 * best
            reasons.append(f"会社名あいまい一致:{best:.2f}")

    for keyword in entry.routing_keywords:
        if normalize(keyword) in text_norm:
            score += 0.1
            reasons.append(f"キーワード:{keyword}")

    # 登録番号は最強の手がかり
    if entry.registration_number:
        digits = re.sub(r"\D", "", text_raw)
        if entry.registration_number.replace("T", "") in digits:
            score += 0.9
            reasons.append("登録番号一致")

    return min(score, 1.0), reasons


class VendorRouter:
    """登録簿に対して会社判定を行う。"""

    def __init__(
        self,
        registry: list[VendorEntry],
        threshold: float = 0.6,
        margin: float = 0.15,
    ) -> None:
        self.registry = registry
        self.threshold = threshold
        self.margin = margin

    def route(self, evidence: str | RoutingEvidence) -> RouteResult:
        text = evidence.text if isinstance(evidence, RoutingEvidence) else evidence
        text_norm = normalize(text)
        scored: list[RouteCandidate] = []
        for entry in self.registry:
            score, reasons = score_entry(entry, text_norm, text)
            scored.append(
                RouteCandidate(
                    vendor_id=entry.id,
                    vendor_name=entry.name,
                    score=round(score, 3),
                    reasons=reasons,
                    priority=entry.priority,
                )
            )
        # 同点時は priority の大きい方を優先する
        scored.sort(key=lambda c: (c.score, c.priority), reverse=True)

        best = scored[0] if scored else None
        second_score = scored[1].score if len(scored) > 1 else 0.0
        confidence = round(best.score - second_score, 3) if best else 0.0
        if (
            best
            and len(scored) > 1
            and best.score == second_score
            and best.priority > scored[1].priority
        ):
            # priority で同点が解けた場合は、差が付いたものとして扱う
            confidence = max(confidence, self.margin)

        if best and best.score >= self.threshold and confidence >= self.margin:
            return RouteResult(
                vendor_id=best.vendor_id,
                vendor_name=best.vendor_name,
                confidence=confidence,
                score=best.score,
                reasons=best.reasons,
                candidates=scored[:3],
                fallback=None,
            )
        return RouteResult(
            vendor_id=None,
            vendor_name=None,
            confidence=confidence,
            score=best.score if best else 0.0,
            reasons=best.reasons if best else [],
            candidates=scored[:3],
            fallback="generic_ocr_and_review",
        )


def guess_vendor_name(
    evidence: str | RoutingEvidence, router: VendorRouter
) -> tuple[str, RouteResult]:
    """会社名候補を推測する。

    既知の会社に当たればその名、なければテキスト先頭付近から
    会社名らしい行を拾う（人間が確認・修正する前提の候補）。
    """
    text = evidence.text if isinstance(evidence, RoutingEvidence) else evidence
    result = router.route(evidence)
    if result.vendor_id and result.vendor_name:
        return result.vendor_name, result
    for line in text.splitlines()[:10]:
        line = line.strip()
        if re.search(r"(株式会社|有限会社|合同会社)", line) and len(line) <= 30:
            return line, result
    for line in text.splitlines()[:5]:
        line = line.strip()
        if (
            line
            and len(line) <= 20
            and line not in ("領収書", "請求書", "納品書")
            and not re.search(r"\d{4}", line)
        ):
            return line, result
    return "", result
