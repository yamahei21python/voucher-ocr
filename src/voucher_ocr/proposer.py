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

from .extract import parse_amount
from .models import FieldSpec, Page, PageRole, Template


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
        found_fields = {pf.spec.field for pf in proposal.fields}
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
                    if label not in item.text:
                        continue
                    region, sample = self._value_region(page, item, label)
                    spec = FieldSpec(
                        field=field_name,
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
                        confidence=0.8 if region else 0.6,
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
                field="合計金額",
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
                            field="取引日",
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
                amounts[proposal_field.spec.field] = amount
        total, tax = amounts.get("合計金額"), amounts.get("消費税額")
        if total and tax:
            for rate, label in [(0.10, "課税仕入10%"), (0.08, "課税仕入8%")]:
                if abs(total - round((total - tax) * (1 + rate))) <= 2:
                    return label
        return ""


# ---------------------------------------------------------------------------
# LLM提案（任意の追加実装。接続は利用者が注入する）
# ---------------------------------------------------------------------------


@dataclass
class LlmRequest:
    """LLMへの入力。プロンプトと伝票のページ画像の両方を渡す。

    画像はレイアウト・表構造・印影などの文脈理解のため。
    画像を外部送信するかどうかは、client を用意する利用者の判断。
    ローカルVisionモデルに接続すれば外部送信なしでも使える。
    """

    prompt: str
    image_paths: list[Path] = field(default_factory=list)


# LlmRequest を受け取り、応答テキストを返す callable。
LlmClient = Callable[[LlmRequest], str]

_PROMPT_TEMPLATE = """あなたは日本の伝票OCRのテンプレート設計者です。
添付の伝票画像と、以下のOCR結果（項目ID付き）を見て、会社「{vendor}」の
テンプレート案を作ってください。

重要: 座標を直接生成しないでください。各フィールドについて、
「OCR項目のどれがそのフィールドの値か」を item_id で指定してください。
枠座標はこちらでOCR項目の座標から導出します。
画像はレイアウト・表構造・印影などの文脈理解に使ってください。

JSONだけ返してください。説明文は不要です。
形式:
{{"fields": [{{"field": "合計金額", "item_id": "p0-i4",
  "label": "合計金額", "reason": "根拠", "confidence": 0.8}}],
 "debit_account": "", "credit_account": "", "tax_category": "",
 "notes": []}}

OCR結果:
{ocr_json}
"""


class LlmTemplateProposer:
    """LLMにテンプレート案を作らせる提案器（接続は注入式）。

    このクラス自体はネットワーク送信を行わない。client に
    ローカルVisionモデルや外部APIを呼ぶ callable を渡すのは利用者の判断。
    応答は検証・整形してから案として返す（そのまま保存はしない）。
    """

    name = "llm"

    def __init__(self, client: LlmClient) -> None:
        self.client = client

    def propose(self, pages: list[Page], vendor: str) -> TemplateProposal:
        prompt = _PROMPT_TEMPLATE.format(
            vendor=vendor, ocr_json=self._ocr_json(pages)
        )
        request = LlmRequest(
            prompt=prompt,
            image_paths=[p.image_path for p in pages if p.image_path],
        )
        response = self.client(request)
        return self._parse_response(response, vendor, pages)

    @staticmethod
    def _item_id(page_index: int, item_index: int) -> str:
        return f"p{page_index}-i{item_index}"

    @classmethod
    def _ocr_json(cls, pages: list[Page]) -> str:
        data = []
        for page in pages:
            width, height = page.size or (1, 1)
            items = []
            for index, item in enumerate(page.items):
                x0, y0, x1, y1 = item.bbox
                items.append(
                    {
                        "item_id": cls._item_id(page.index, index),
                        "text": item.text,
                        "region": [
                            round(x0 / width, 4) if width else 0,
                            round(y0 / height, 4) if height else 0,
                            round(x1 / width, 4) if width else 0,
                            round(y1 / height, 4) if height else 0,
                        ],
                    }
                )
            data.append({"role": page.role.value, "items": items})
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def _parse_response(
        cls, response: str, vendor: str, pages: list[Page]
    ) -> TemplateProposal:
        match = re.search(r"\{.*\}", response, re.DOTALL)
        if not match:
            raise ValueError("LLM応答からJSONを取り出せませんでした")
        data = json.loads(match.group(0))
        proposal = TemplateProposal(
            vendor=vendor,
            debit_account=str(data.get("debit_account", "")),
            credit_account=str(data.get("credit_account", "")),
            tax_category=str(data.get("tax_category", "")),
            notes=[str(n) for n in data.get("notes", [])],
        )
        # item_id -> (ページ, OCR項目) の対応表
        item_map = {
            cls._item_id(page.index, index): (page, item)
            for page in pages
            for index, item in enumerate(page.items)
        }
        for entry in data.get("fields", []):
            if not isinstance(entry, dict) or not entry.get("field"):
                continue
            field_name = str(entry["field"])
            reason = str(entry.get("reason", "LLM提案"))
            confidence = float(entry.get("confidence", 0.5))
            item_id = entry.get("item_id")
            region = None
            page_selector = str(entry.get("page", "any"))
            sample_text = ""
            if item_id in item_map:
                # 枠座標はOCR項目の座標から導出する（幻覚防止）
                page, item = item_map[item_id]
                region = cls._region_from_item(page, item)
                sample_text = item.text
                if page_selector == "any" and page.role is not PageRole.UNKNOWN:
                    page_selector = page.role.value
            elif entry.get("region") is not None:
                # item_id が無い/不正な場合のみ座標を受け付けるが、
                # 幻覚の可能性があるため確信度を下げて明示する
                region = _clamp_region(entry["region"])
                confidence = min(confidence, 0.4)
                reason += "（座標直接指定のため要確認）"
            else:
                proposal.notes.append(
                    f"{field_name}: 対応するOCR項目が見つからず提案から除外"
                )
                continue
            spec = FieldSpec(
                field=field_name,
                label=entry.get("label"),
                region=region,
                page=page_selector,
                sample_text=sample_text,
            )
            proposal.fields.append(
                ProposalField(spec=spec, reason=reason, confidence=confidence)
            )
        return proposal

    @staticmethod
    def _region_from_item(page: Page, item) -> list[float] | None:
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


def _clamp_region(region) -> list[float] | None:
    try:
        values = [float(v) for v in region]
    except (TypeError, ValueError):
        return None
    if len(values) != 4:
        return None
    left, top, right, bottom = values
    left, right = sorted([left, right])
    top, bottom = sorted([top, bottom])
    clamp = lambda v: round(min(1.0, max(0.0, v)), 4)  # noqa: E731
    return [clamp(left), clamp(top), clamp(right), clamp(bottom)]
