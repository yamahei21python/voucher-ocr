"""テンプレート案の提案と承認。

提案器は1つのインターフェース（TemplateProposer）に統一する。
ルールベース（既定・外部送信なし）も LLM 提案（任意接続）も、
同じ TemplateProposal を返し、承認フローは共通:

  提案 → 人間が枠登録エディタで確認・修正 → approve_proposal()
       → Template として保存（ここで初めて正本になる）

案は自動保存しない。LLMの出力は座標の直接生成ではなく
「OCR項目のどれがどのフィールドか」の対応付けを基本とし、
枠座標はOCR項目の座標から導出する（座標の幻覚防止）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ...domain.document import Page
from ...domain.template import FieldSpec, Template


@dataclass
class ProposalField:
    """提案された1項目と、その根拠。"""

    spec: FieldSpec
    reason: str = ""
    confidence: float = 0.5


@dataclass
class TemplateProposal:
    """テンプレート案全体。保存前の下書きであり、正本ではない。"""

    vendor: str
    fields: list[ProposalField] = field(default_factory=list)
    debit_account: str = ""
    credit_account: str = ""
    tax_category: str = ""
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "vendor": self.vendor,
            "fields": [
                {
                    **proposal.spec.to_dict(),
                    "reason": proposal.reason,
                    "confidence": proposal.confidence,
                }
                for proposal in self.fields
            ],
            "accounting": {
                "debit_account": self.debit_account,
                "credit_account": self.credit_account,
                "tax_category": self.tax_category,
            },
            "notes": self.notes,
        }


class TemplateProposer(Protocol):
    """テンプレート案を作る部品。実装を差し替え可能にする。

    入力の pages は正準ページ（OCR結果＋正準ページ画像）。
    ルールベースはOCR結果だけを使い、LLM提案は画像も文脈として使う。
    """

    name: str

    def propose(self, pages: list[Page], vendor: str) -> TemplateProposal:
        ...


def approve_proposal(
    proposal: TemplateProposal, existing: Template | None = None
) -> Template:
    """人間が確認した提案を、保存可能な Template に変換する共通承認フロー。

    既存テンプレートがある場合は、既存項目を上書きせず不足分だけ足す。
    科目・税区分の既定値も、未設定の場合のみ提案で埋める。
    保存そのものは呼び出し側（store）が行う。
    """
    template = existing or Template(vendor=proposal.vendor)
    known = {spec.name for spec in template.fields}
    for proposal_field in proposal.fields:
        if proposal_field.spec.name not in known:
            template.fields.append(proposal_field.spec)
    if proposal.debit_account and not template.debit_account:
        template.debit_account = proposal.debit_account
    if proposal.credit_account and not template.credit_account:
        template.credit_account = proposal.credit_account
    if proposal.tax_category and not template.tax_category:
        template.tax_category = proposal.tax_category
    return template
