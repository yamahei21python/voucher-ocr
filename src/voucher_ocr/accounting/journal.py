"""仕訳案の生成層。

抽出結果（会社仕分け＋テンプレート抽出）から、経理ソフトへ入力する
ための仕訳案を作る。ここで作るのはあくまで下書きであり、
申請・確定は人間が行う（自動確定しない）。

勘定科目・税区分は会社テンプレートの既定値を使う。会社ごとに科目が
決まる運用を想定しており、未設定なら勝手に決めず「要確認」に残す。
将来、品目や金額で科目を分ける判定を足す場合は、この層に
ルールを追加すればよく、抽出側・出力側には影響しない。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..domain import Template


@dataclass
class JournalEntry:
    """仕訳案1件（下書き）。"""

    date: str = ""  # 取引日 YYYY-MM-DD
    debit_account: str = ""  # 借方科目
    credit_account: str = ""  # 貸方科目
    amount: int | None = None  # 金額（税込）
    tax_amount: int | None = None  # 消費税額
    tax_category: str = ""  # 税区分
    vendor: str = ""  # 取引先
    summary: str = ""  # 摘要
    evidence_file: str = ""  # 証憑ファイル参照（保存先パス）
    review_reasons: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return bool(self.review_reasons)

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "debit_account": self.debit_account,
            "credit_account": self.credit_account,
            "amount": self.amount,
            "tax_amount": self.tax_amount,
            "tax_category": self.tax_category,
            "vendor": self.vendor,
            "summary": self.summary,
            "evidence_file": self.evidence_file,
            "review_reasons": self.review_reasons,
        }


class JournalBuilder:
    """抽出結果＋会社テンプレートから仕訳案を組み立てる。"""

    def build(
        self,
        vendor: str,
        fields: dict[str, Any],
        template: Template,
        evidence_file: Path | str = "",
        review_reasons: list[str] | None = None,
    ) -> JournalEntry:
        reasons = list(review_reasons or [])
        if not template.debit_account:
            reasons.append("借方科目が未設定（テンプレートに既定値を登録してください）")
        if not template.credit_account:
            reasons.append("貸方科目が未設定（テンプレートに既定値を登録してください）")
        if not template.tax_category:
            reasons.append("税区分が未設定（テンプレートに既定値を登録してください）")

        summary = self._build_summary(vendor, fields, template)
        return JournalEntry(
            date=str(fields.get("取引日", "")),
            debit_account=template.debit_account,
            credit_account=template.credit_account,
            amount=fields.get("合計金額"),
            tax_amount=fields.get("消費税額"),
            tax_category=template.tax_category,
            vendor=vendor,
            summary=summary,
            evidence_file=str(evidence_file),
            review_reasons=reasons,
        )

    @staticmethod
    def _build_summary(
        vendor: str, fields: dict[str, Any], template: Template
    ) -> str:
        if template.summary_template:
            values = {"vendor": vendor, **{k: str(v) for k, v in fields.items()}}
            try:
                return template.summary_template.format_map(
                    _SafeFormatDict(values)
                )
            except Exception:
                return template.summary_template
        item = fields.get("品目")
        return f"{vendor} {item}" if item else vendor


class _SafeFormatDict(dict):
    """雛形に無いキーは空文字にする（摘要生成で落とさない）。"""

    def __missing__(self, key: str) -> str:
        return ""
