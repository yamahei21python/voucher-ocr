"""ページ役割の判定。"""

from __future__ import annotations

from ..domain.document import PageRole

# ページ役割判定
# ---------------------------------------------------------------------------

PAGE_ROLE_KEYWORDS: list[tuple[PageRole, list[str]]] = [
    (PageRole.COVER, ["表紙", "送付状", "ご案内"]),
    (PageRole.INVOICE, ["請求書", "ご請求金額", "請求金額"]),
    (PageRole.DETAIL, ["明細", "内訳"]),
    (PageRole.RECEIPT, ["領収書"]),
]


def classify_page(text: str) -> PageRole:
    """ページの役割をキーワードで判定する。"""
    for role, keywords in PAGE_ROLE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return role
    return PageRole.UNKNOWN


# ---------------------------------------------------------------------------
# 抽出方式（拡張可能）
# ---------------------------------------------------------------------------


