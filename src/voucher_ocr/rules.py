"""会社マニュアルの仕分けルールを構造化して適用する層。

マニュアル本文そのものではなく、「条件 -> 勘定科目・税区分」という
判定ルールに落としたものを正本とする。各ルールにはマニュアルの
出典（章・ページ等）を持たせ、判定理由として提示できるようにする。

優先順位: 会社固有ルール > キーワードルール > 金額条件ルール >
会社テンプレート既定値 > 過去事例 > 要確認。
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class AccountRule:
    """仕分けルール1件。条件はすべて任意で、指定されたもの全てに一致したら適用。"""
    account: str                       # 勘定科目
    tax_category: str = ""             # 税区分
    vendor: str = ""                   # 取引先名（完全一致）
    keywords: list[str] = field(default_factory=list)  # 品目・摘要キーワード（いずれか）
    amount_min: int | None = None      # 合計金額の下限
    amount_max: int | None = None      # 合計金額の上限
    source: str = ""                   # マニュアル出典（例: 経理マニュアル 3.2節）
    priority: int = 0                  # 大きいほど優先

    def matches(self, vendor: str, text: str, amount: int | None) -> bool:
        if self.vendor and self.vendor != vendor:
            return False
        if self.keywords and not any(kw in text for kw in self.keywords):
            return False
        if amount is not None:
            if self.amount_min is not None and amount < self.amount_min:
                return False
            if self.amount_max is not None and amount > self.amount_max:
                return False
        return bool(self.vendor or self.keywords
                    or self.amount_min is not None or self.amount_max is not None)


@dataclass
class RuleDecision:
    account: str
    tax_category: str
    reason: str          # 人間に提示する判定理由
    rule: AccountRule


def decide_account(rules: list[AccountRule], vendor: str, text: str,
                   amount: int | None) -> RuleDecision | None:
    """一致するルールのうち優先度が最も高いものを返す。なければ None（要確認）。"""
    matched = [r for r in rules if r.matches(vendor, text, amount)]
    if not matched:
        return None
    def specificity(r):
        return (3 if r.vendor else 0) + (2 if r.keywords else 0) + \
            (1 if r.amount_min is not None or r.amount_max is not None else 0)
    best = max(matched, key=lambda r: (r.priority, specificity(r)))
    reason = "マニュアルルール適用: %s" % best.account
    if best.source:
        reason += "（出典: %s）" % best.source
    return RuleDecision(account=best.account,
                        tax_category=best.tax_category,
                        reason=reason, rule=best)
