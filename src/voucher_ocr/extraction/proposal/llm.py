"""LLMによるテンプレート提案（任意接続）。

伝票画像とOCR結果を渡し、OCR項目への対応付けを答えさせる。
接続（ローカルVisionモデル／外部API）は利用者が注入する。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ...domain import FieldSpec, Page, PageRole
from .base import ProposalField, TemplateProposal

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
{{"fields": [{{"name": "合計金額", "item_id": "p0-i4",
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
            if not isinstance(entry, dict) or not entry.get("name"):
                continue
            field_name = str(entry["name"])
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
                name=field_name,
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
