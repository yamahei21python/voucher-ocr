"""ルールベースのテンプレート提案（既定・外部送信なし）。"""

from __future__ import annotations

import re

from ...domain import FieldSpec, Page, PageRole
from ..generic import parse_amount
from .base import ProposalField, TemplateProposal


# ---------------------------------------------------------------------------
# ルールベース提案（既定）
# ---------------------------------------------------------------------------

# 項目 -> 探すラベル候補（優先順）
_FIELD_LABELS: list[tuple[str, list[str]]] = [
    ("合計金額", ["ご請求金額", "請求金額", "合計金額", "お支払金額", "合計"]),
    ("消費税額", ["内消費税", "消費税額", "消費税"]),
    ("取引日", ["発行日", "請求日", "取引日", "日付"]),
    ("登録番号", ["登録番号"]),
]

# キーワード -> 借方科目の候補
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
        full_text = "\n".join(page.text for page in pages)

        for field_name, labels in _FIELD_LABELS:
            found = self._find_field(pages, field_name, labels)
            if found:
                proposal.fields.append(found)
        # ラベルが無い伝票向けのフォールバック
        found_fields = {pf.spec.name for pf in proposal.fields}
        if "合計金額" not in found_fields:
            fallback = self._largest_amount(pages)
            if fallback:
                proposal.fields.append(fallback)
        if "取引日" not in found_fields:
            fallback = self._date_item(pages)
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

    def _find_field(
        self, pages: list[Page], field_name: str, labels: list[str]
    ) -> ProposalField | None:
        for label in labels:
            for page in pages:
                if page.role is PageRole.COVER and len(pages) > 1:
                    continue
                for item in page.items:
                    if item.layout in ("ヘッダー", "フッター"):
                        continue
                    if label not in item.text:
                        continue
                    region, sample = self._value_region(page, item, label)
                    spec = FieldSpec(
                        name=field_name,
                        label=label,
                        region=region,
                        sample_text=sample,
                        page=page.role.value
                        if page.role is not PageRole.UNKNOWN
                        else "any",
                    )
                    return ProposalField(
                        spec=spec,
                        reason=f"ラベル「{label}」を{page.role.value}ページで検出",
                        confidence=(0.85 if item.layout in ("表セル", "見出し") else 0.8)
                        if region else 0.6,
                    )
        return None

    @staticmethod
    def _region_around(page: Page, item) -> list[float] | None:
        """OCR項目の外接矩形を少し広げて相対座標の枠にする。"""
        width, height = page.size
        if not width or not height:
            return None
        x0, y0, x1, y1 = item.bbox
        pad_x, pad_y = width * 0.03, height * 0.02
        return [
            round(max(0.0, (x0 - pad_x) / width), 4),
            round(max(0.0, (y0 - pad_y) / height), 4),
            round(min(1.0, (x1 + pad_x) / width), 4),
            round(min(1.0, (y1 + pad_y) / height), 4),
        ]

    @staticmethod
    def _value_region(
        page: Page, label_item, label: str
    ) -> tuple[list[float] | None, str]:
        """ラベルの右（または同行）にある値の周りに、広めの枠を作る。

        戻り値は (枠, 値の見本テキスト)。
        """
        width, height = page.size
        if not width or not height:
            return None, ""
        lx0, ly0, lx1, ly1 = label_item.bbox
        # 同行に値が含まれる場合はラベル項目自体の枠を広げる
        rest = label_item.text.split(label, 1)[1]
        target_box = None
        sample = ""
        if any(ch.isdigit() for ch in rest):
            target_box = label_item.bbox
            sample = rest.strip()
        else:
            best = None
            for other in page.items:
                if other is label_item:
                    continue
                cx, cy = other.center
                if cx > lx1 and ly0 - 10 <= cy <= ly1 + 10:
                    if best is None or cx < best[0]:
                        best = (cx, other)
            if best:
                target_box = best[1].bbox
                sample = best[1].text
        if target_box is None:
            return None, sample
        x0, y0, x1, y1 = target_box
        pad_x, pad_y = width * 0.03, height * 0.02
        region = [
            round(max(0.0, (x0 - pad_x) / width), 4),
            round(max(0.0, (y0 - pad_y) / height), 4),
            round(min(1.0, (x1 + pad_x) / width), 4),
            round(min(1.0, (y1 + pad_y) / height), 4),
        ]
        return region, sample

    def _largest_amount(self, pages: list[Page]) -> ProposalField | None:
        """ラベルが無い場合、最大の金額項目を合計金額の候補にする。"""
        best = None
        for page in pages:
            if page.role is PageRole.COVER and len(pages) > 1:
                continue
            for item in page.items:
                if item.layout in ("ヘッダー", "フッター"):
                    continue
                if "¥" not in item.text and "\\" not in item.text:
                    continue
                amount = parse_amount(item.text)
                if amount and (best is None or amount > best[0]):
                    best = (amount, page, item)
        if best is None:
            return None
        _, page, item = best
        region = self._region_around(page, item)
        return ProposalField(
            spec=FieldSpec(
                name="合計金額",
                region=region,
                page=page.role.value
                if page.role is not PageRole.UNKNOWN
                else "any",
                sample_text=item.text,
            ),
            reason="ラベルが無いため最大の金額項目を候補にした",
            confidence=0.5,
        )

    def _date_item(self, pages: list[Page]) -> ProposalField | None:
        for page in pages:
            if page.role is PageRole.COVER and len(pages) > 1:
                continue
            for item in page.items:
                if re.search(r"\d{4}[/年]\d{1,2}[/月]\d{1,2}", item.text):
                    region = self._region_around(page, item)
                    return ProposalField(
                        spec=FieldSpec(
                            name="取引日",
                            region=region,
                            page=page.role.value
                            if page.role is not PageRole.UNKNOWN
                            else "any",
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


# ---------------------------------------------------------------------------
# LLM提案（任意の追加実装。接続は利用者が注入する）
# ---------------------------------------------------------------------------


