"""テンプレート案の提案層。

新規の会社が来たとき、伝票画像とOCR結果（文字＋座標）から
テンプレート案（項目ごとのラベル/領域、科目・税区分の候補）を作る。

- 既定実装はルールベース（外部送信なし、LLM依存なし）
- LLM提案は任意の追加実装。``LlmTemplateProposer`` は
  「LlmRequest（プロンプト＋ページ画像）→ 応答文字列」の callable を
  注入する形なので、ローカルVisionモデルでも外部APIでも、
  利用者が用意した接続を差し込める。画像を外部送信するかどうかは
  利用者判断であり、このパッケージ自体は送信しない。
- LLMの出力は座標の直接生成ではなく、「OCR項目のどれがどの
  フィールドか」の対応付けを基本とし、枠座標はOCR項目の座標から
  導出する（座標の幻覚防止）。画像はレイアウト・表構造・印影などの
  文脈理解に使う。
- 提案はあくまで「案」。枠登録エディタに表示され、人間が枠を
  修正・確認して初めて保存される（自動保存しない）。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from ..generic import parse_amount
from ...domain import FieldSpec, Page, PageRole, Template


@dataclass
class ProposalField:
    """提案された1項目と、その根拠。"""

    spec: FieldSpec
    reason: str = ""
    confidence: float = 0.5


@dataclass
class TemplateProposal:
    """テンプレート案全体。保存前の下書き。"""

    vendor: str
    fields: list[ProposalField] = field(default_factory=list)
    debit_account: str = ""
    credit_account: str = ""
    tax_category: str = ""
    notes: list[str] = field(default_factory=list)

    def to_template(self) -> Template:
        """人間が確認した後に保存するための Template へ変換する。"""
        return Template(
            vendor=self.vendor,
            fields=[proposal.spec for proposal in self.fields],
            debit_account=self.debit_account,
            credit_account=self.credit_account,
            tax_category=self.tax_category,
        )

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

    入力の pages は、OCR結果（文字＋座標）とページ画像
    （Page.image_path）の両方を持つ。ルールベースはOCR結果だけを使い、
    LLM提案は画像も文脈として使う。
    """

    name: str

    def propose(self, pages: list[Page], vendor: str) -> TemplateProposal:
        ...
