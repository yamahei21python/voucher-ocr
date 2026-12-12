"""枠登録エディタの描画レイヤー。

表示の区別（混同防止）:
  - 実線・色付き: 登録済みのテンプレート枠（会社固有の正本）
  - 破線・橙: テンプレート案（未保存）
  - 点線・灰: レイアウト推定（汎用的な文書理解の参考情報。
    推定が外れていても枠抽出には影響しない）

描画だけを担い、保存や業務処理は持たない。
"""

from __future__ import annotations

import tkinter as tk
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...domain import OcrItem, Template
    from ...extraction.proposal import TemplateProposal

_COLORS = ["red", "blue", "green", "orange", "purple", "brown"]


class EditorLayers:
    """キャンバス上の3レイヤー（登録済み枠／案／レイアウト推定）の描画。"""

    def __init__(self, canvas: tk.Canvas, width: int, height: int) -> None:
        self.canvas = canvas
        self.width = width
        self.height = height

    def _rectangle(
        self,
        region: list[float],
        *,
        outline: str,
        dash: tuple[int, int] | None = None,
        tags: str = "",
    ) -> None:
        if dash is None:
            self.canvas.create_rectangle(
                region[0] * self.width,
                region[1] * self.height,
                region[2] * self.width,
                region[3] * self.height,
                outline=outline,
                width=2,
                tags=tags,
            )
        else:
            self.canvas.create_rectangle(
                region[0] * self.width,
                region[1] * self.height,
                region[2] * self.width,
                region[3] * self.height,
                outline=outline,
                width=2,
                dash=dash,
                tags=tags,
            )

    def _label(
        self, region: list[float], text: str, *, fill: str, tags: str = ""
    ) -> None:
        self.canvas.create_text(
            region[0] * self.width + 4,
            region[1] * self.height + 8,
            anchor="nw",
            text=text,
            fill=fill,
            tags=tags,
        )

    def draw_existing(self, template: Template) -> None:
        """登録済みの枠を項目ごとに色分けして重ねて表示する。"""
        for index, spec in enumerate(template.fields):
            if not spec.region:
                continue
            color = _COLORS[index % len(_COLORS)]
            self._rectangle(spec.region, outline=color)
            self._label(spec.region, spec.name, fill=color)

    def draw_proposal(self, proposal: TemplateProposal | None) -> None:
        """提案の枠を破線で表示する（未保存であることが分かる形）。"""
        self.canvas.delete("proposal")
        if not proposal:
            return
        for proposal_field in proposal.fields:
            region = proposal_field.spec.region
            if not region:
                continue
            self._rectangle(region, outline="orange", dash=(6, 3), tags="proposal")
            self._label(
                region,
                f"{proposal_field.spec.name}（案）",
                fill="orange",
                tags="proposal",
            )

    def draw_layout(self, items: list[OcrItem], page_size: tuple[int, int]) -> None:
        """レイアウト推定を点線・灰で描く（参考表示のみ）。"""
        self.canvas.delete("layout")
        if not page_size[0] or not page_size[1]:
            return
        sx = self.width / page_size[0]
        sy = self.height / page_size[1]
        for item in items:
            if not item.box or not item.layout:
                continue
            x0, y0, x1, y1 = item.bbox
            self.canvas.create_rectangle(
                x0 * sx,
                y0 * sy,
                x1 * sx,
                y1 * sy,
                outline="gray",
                width=1,
                dash=(2, 2),
                tags="layout",
            )
            self.canvas.create_text(
                x0 * sx + 2,
                y0 * sy + 6,
                anchor="nw",
                text=item.layout.value,
                fill="gray",
                tags="layout",
                font=("", 8),
            )

    def clear_layout(self) -> None:
        self.canvas.delete("layout")
