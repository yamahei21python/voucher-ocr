"""ルールベースのテンプレート提案（既定・外部送信なし）。

材料はレイアウト推定と原始操作（value_near_label）。
確定抽出と同じ原始操作を使うため、提案で見つけた値の取り方は
承認後の抽出と一致する。ページ・項目の除外は domain.selection
（Purpose.PROPOSAL）に集約されている。
"""

from __future__ import annotations

import re

from ...domain.document import Page, PageRole, RegionKind
from ...domain.selection import PageSelector, Purpose, select_pages, visible_items
from ...domain.template import FieldSpec
from ..primitives import region_around, value_near_label
from ..values import parse_amount
from .base import ProposalField, TemplateProposal

_FIELD_LABELS: list[tuple[str, list[str]]] = [
    ("合計金額", ["ご請求金額", "請求金額", "合計金額", "お支払金額", "合計"]),
    ("消費税額", ["内消費税", "消費税額", "消費税"]),
    ("取引日", ["発行日", "請求日", "取引日", "日付"]),
    ("登録番号", ["登録番号"]),
]

_ACCOUNT_HINTS: list[tuple[list[str], str]] = [
    (["電気料金", "ガス料金", "水道料金"], "水道光熱費"),
    (["電話", "通信", "インターネット", "切手", "郵便"], "通信費"),
    (["乗車券", "きっぷ", "交通", "タクシー"], "旅費交通費"),
    (["コピー用紙", "文具", "事務用品"], "消耗品費"),
    (["家賃", "賃料"], "地代家賃"),
    (["保険料"], "保険料"),
]


class RuleBasedProposer:
    """ラベル検出から枠・ラベル案を作る既定の提案器。"""

    name = "rule-based"

    def propose(self, pages: list[Page], vendor: str) -> TemplateProposal:
        proposal = TemplateProposal(vendor=vendor)
        visible = select_pages(pages, PageSelector.parse("any"), Purpose.PROPOSAL)
        full_text = "\n".join(page.canonical_text for page in visible)

        for field_name, labels in _FIELD_LABELS:
            found = self._find_field(visible, field_name, labels)
            if found:
                proposal.fields.append(found)
        found_fields = {pf.spec.name for pf in proposal.fields}
        if "合計金額" not in found_fields:
            fallback = self._largest_amount(visible)
            if fallback:
                proposal.fields.append(fallback)
        if "取引日" not in found_fields:
            fallback = self._date_item(visible)
            if fallback:
                proposal.fields.append(fallback)

        for keywords, account in _ACCOUNT_HINTS:
            hit = next((kw for kw in keywords if kw in full_text), None)
            if hit:
                proposal.debit_account = account
                proposal.notes.append(
                    f"借方科目の候補: {account}（キーワード「{hit}」から）"
                )
                break

        tax_category = self._guess_tax_category(proposal)
        if tax_category:
            proposal.tax_category = tax_category
            proposal.notes.append(f"税区分の候補: {tax_category}（税額の割合から）")

        if not proposal.fields:
            proposal.notes.append(
                "ラベルを検出できませんでした。枠を手で囲んで登録してください"
            )
        return proposal

    @staticmethod
    def _page_selector(page: Page) -> str:
        return page.role.value if page.role is not PageRole.UNKNOWN else "any"

    def _find_field(
        self, pages: list[Page], field_name: str, labels: list[str]
    ) -> ProposalField | None:
        for label in labels:
            for page in pages:
                items = visible_items(page, Purpose.PROPOSAL)
                found = value_near_label(items, label, "right")
                if found is None:
                    continue
                target = found.value_item or found.label_item
                region = region_around(page.size, target)
                spec = FieldSpec(
                    name=field_name,
                    label=label,
                    region=region,
                    sample_text=found.value_text,
                    page=self._page_selector(page),
                )
                confidence = 0.6
                if region:
                    confidence = (
                        0.85
                        if found.label_item.layout
                        in (RegionKind.TABLE_CELL, RegionKind.HEADING)
                        else 0.8
                    )
                return ProposalField(
                    spec=spec,
                    reason=f"ラベル「{label}」を{page.role.value}ページで検出",
                    confidence=confidence,
                )
        return None

    def _largest_amount(self, pages: list[Page]) -> ProposalField | None:
        best = None
        for page in pages:
            for item in visible_items(page, Purpose.PROPOSAL):
                if "¥" not in item.text and "\\" not in item.text:
                    continue
                amount = parse_amount(item.text)
                if amount and (best is None or amount > best[0]):
                    best = (amount, page, item)
        if best is None:
            return None
        _, page, item = best
        return ProposalField(
            spec=FieldSpec(
                name="合計金額",
                region=region_around(page.size, item),
                page=self._page_selector(page),
                sample_text=item.text,
            ),
            reason="ラベルが無いため最大の金額項目を候補にした",
            confidence=0.5,
        )

    def _date_item(self, pages: list[Page]) -> ProposalField | None:
        for page in pages:
            for item in visible_items(page, Purpose.PROPOSAL):
                if re.search(r"\d{4}[/年]\d{1,2}[/月]\d{1,2}", item.text):
                    return ProposalField(
                        spec=FieldSpec(
                            name="取引日",
                            region=region_around(page.size, item),
                            page=self._page_selector(page),
                            sample_text=item.text,
                        ),
                        reason="日付らしい項目を検出",
                        confidence=0.6,
                    )
        return None

    @staticmethod
    def _guess_tax_category(proposal: TemplateProposal) -> str:
        amounts: dict[str, int] = {}
        for proposal_field in proposal.fields:
            amount = parse_amount(proposal_field.spec.sample_text)
            if amount:
                amounts[proposal_field.spec.name] = amount
        total, tax = amounts.get("合計金額"), amounts.get("消費税額")
        if total and tax:
            for rate, label in [(0.10, "課税仕入10%"), (0.08, "課税仕入8%")]:
                if abs(total - round((total - tax) * (1 + rate))) <= 2:
                    return label
        return ""
