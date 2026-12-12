"""テンプレート登録エディタ。

伝票画像を表示し、項目の場所をドラッグで囲んで教える。
囲んだ枠は相対座標として会社フォルダの template.json に保存され、
切り抜き画像（見本）も crops/ に残る。登録済みの枠は色分け表示する。

テンプレート案（ルールベース／LLM提案）が渡された場合は、破線の枠で
「案」として表示する。案は自動保存されず、人間が「提案を採用して保存」
を押すか、枠を囲み直して修正したときに初めて保存される。

表示の区別（混同防止）:
  - 実線・色付き: 登録済みのテンプレート枠（会社固有の正本）
  - 破線・橙: テンプレート案（未保存）
  - 点線・灰: レイアウト推定（汎用的な文書理解の参考情報。
    既定では非表示で、チェックで表示を切り替える。
    推定が外れていても枠抽出には影響しない）
"""

from __future__ import annotations

import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog

from ..config import Settings
from ..reading.reader import render_pdf_pages
from ..extraction.proposal import TemplateProposal
from ..domain import OcrItem
from ..storage.companies import CompanyStore

_COLORS = ["red", "blue", "green", "orange", "purple", "brown"]


class TemplateEditor(tk.Toplevel):
    """枠で囲んで項目を教えるウィンドウ。"""

    def __init__(
        self,
        parent: tk.Misc,
        store: CompanyStore,
        settings: Settings,
        source: Path,
        vendor: str,
        proposal: TemplateProposal | None = None,
        layout_items: list[OcrItem] | None = None,
        page_size: tuple[int, int] = (0, 0),
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.vendor = vendor
        self.proposal = proposal
        self.layout_items = layout_items or []
        self.page_size = page_size
        self.title(f"テンプレート登録: {vendor}")

        image_path = source
        if source.suffix.lower() == ".pdf":
            tmp = Path(tempfile.mkdtemp(prefix="voucher-ocr-"))
            image_path = render_pdf_pages(source, settings.pdf_dpi, tmp)[0]
        self.image_path = image_path

        from PIL import Image, ImageTk

        image = Image.open(image_path)
        scale = min(900 / image.width, 1100 / image.height, 1.0)
        self.display = image.resize(
            (int(image.width * scale), int(image.height * scale))
        )
        self._photo = ImageTk.PhotoImage(self.display)
        self.canvas = tk.Canvas(
            self, width=self.display.width, height=self.display.height
        )
        self.canvas.pack()
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)
        self._draw_existing_fields()
        self._draw_proposal_fields()
        tk.Label(
            self,
            text="項目の場所をドラッグで囲んでください"
            "（実線=登録済み枠 / 破線=案 / 点線・灰=レイアウト推定・参考）",
        ).pack()
        self._show_layout = tk.BooleanVar(value=False)
        tk.Checkbutton(
            self,
            text="レイアウト推定を表示（参考情報・抽出には影響しません）",
            variable=self._show_layout,
            command=self._toggle_layout_layer,
        ).pack()
        if self.proposal and self.proposal.fields:
            notes = " / ".join(
                f"{pf.spec.name}: {pf.reason}" for pf in self.proposal.fields
            )
            tk.Label(
                self, text=f"提案（破線・未保存）: {notes}", wraplength=880
            ).pack()
            tk.Button(
                self,
                text="提案を採用して保存",
                command=self._adopt_proposal,
            ).pack(pady=4)

        self._start: tuple[int, int] | None = None
        self._rect: int | None = None
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

    def _draw_existing_fields(self) -> None:
        """登録済みの枠を項目ごとに色分けして重ねて表示する。"""
        template = self.store.load_template(self.vendor)
        for index, spec in enumerate(template.fields):
            if not spec.region:
                continue
            color = _COLORS[index % len(_COLORS)]
            r = spec.region
            self.canvas.create_rectangle(
                r[0] * self.display.width,
                r[1] * self.display.height,
                r[2] * self.display.width,
                r[3] * self.display.height,
                outline=color,
                width=2,
            )
            self.canvas.create_text(
                r[0] * self.display.width + 4,
                r[1] * self.display.height + 8,
                anchor="nw",
                text=spec.name,
                fill=color,
            )

    def _draw_proposal_fields(self) -> None:
        """提案の枠を破線で表示する（未保存であることが分かる形）。"""
        if not self.proposal:
            return
        for proposal_field in self.proposal.fields:
            region = proposal_field.spec.region
            if not region:
                continue
            self.canvas.create_rectangle(
                region[0] * self.display.width,
                region[1] * self.display.height,
                region[2] * self.display.width,
                region[3] * self.display.height,
                outline="orange",
                width=2,
                dash=(6, 3),
                tags="proposal",
            )
            self.canvas.create_text(
                region[0] * self.display.width + 4,
                region[1] * self.display.height + 8,
                anchor="nw",
                text=f"{proposal_field.spec.name}（案）",
                fill="orange",
                tags="proposal",
            )

    def _toggle_layout_layer(self) -> None:
        self.canvas.delete("layout")
        if self._show_layout.get():
            self._draw_layout_layer()

    def _draw_layout_layer(self) -> None:
        """レイアウト推定を点線・灰で描く（参考表示のみ）。"""
        if not self.page_size[0] or not self.page_size[1]:
            return
        sx = self.display.width / self.page_size[0]
        sy = self.display.height / self.page_size[1]
        for item in self.layout_items:
            if not item.box or not item.layout:
                continue
            x0, y0, x1, y1 = item.bbox
            self.canvas.create_rectangle(
                x0 * sx, y0 * sy, x1 * sx, y1 * sy,
                outline="gray", width=1, dash=(2, 2), tags="layout",
            )
            self.canvas.create_text(
                x0 * sx + 2, y0 * sy + 6, anchor="nw",
                text=item.layout, fill="gray", tags="layout",
                font=("", 8),
            )

    def _adopt_proposal(self) -> None:
        """人間が確認した提案を保存する。ここで初めてファイルに書く。"""
        if not self.proposal:
            return
        template = self.store.load_template(self.vendor)
        proposed = self.proposal.to_template()
        existing = {spec.name for spec in template.fields}
        for spec in proposed.fields:
            if spec.name not in existing:
                template.fields.append(spec)
        if proposed.debit_account and not template.debit_account:
            template.debit_account = proposed.debit_account
        if proposed.credit_account and not template.credit_account:
            template.credit_account = proposed.credit_account
        if proposed.tax_category and not template.tax_category:
            template.tax_category = proposed.tax_category
        path = self.store.save_template(self.vendor, template)
        self.canvas.delete("proposal")
        self.proposal = None
        self._draw_existing_fields()
        messagebox.showinfo("保存", f"提案を保存しました\n{path}", parent=self)

    def _on_press(self, event: tk.Event) -> None:
        self._start = (event.x, event.y)
        self._rect = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline="red", width=2
        )

    def _on_drag(self, event: tk.Event) -> None:
        if self._rect is not None and self._start is not None:
            x0, y0 = self._start
            self.canvas.coords(self._rect, x0, y0, event.x, event.y)

    def _on_release(self, event: tk.Event) -> None:
        if self._start is None:
            return
        x0, y0 = self._start
        region = region_from_drag(
            x0, y0, event.x, event.y, self.display.width, self.display.height
        )
        field_name = simpledialog.askstring(
            "項目名",
            "この枠は何の項目ですか？（例: 合計金額）",
            parent=self,
        )
        if field_name:
            path = self.store.save_field_template(
                self.vendor, field_name.strip(), region, self.image_path
            )
            if self.proposal:
                self.proposal.fields = [
                    pf for pf in self.proposal.fields
                    if pf.spec.name != field_name.strip()
                ]
                self.canvas.delete("proposal")
                self._draw_proposal_fields()
            messagebox.showinfo(
                "保存", f"{field_name.strip()} を保存しました\n{path}", parent=self
            )
            self._draw_existing_fields()


def open_template_editor(
    parent: tk.Misc,
    store: CompanyStore,
    settings: Settings,
    source: Path,
    vendor: str,
    proposal: TemplateProposal | None = None,
    layout_items: list[OcrItem] | None = None,
    page_size: tuple[int, int] = (0, 0),
) -> TemplateEditor:
    return TemplateEditor(
        parent, store, settings, source, vendor, proposal,
        layout_items=layout_items, page_size=page_size,
    )

def region_from_drag(
    x0: float, y0: float, x1: float, y1: float, disp_w: float, disp_h: float
) -> list[float]:
    """表示上のドラッグ座標を相対座標 [left, top, right, bottom] に変換する。"""
    left, right = sorted([x0, x1])
    top, bottom = sorted([y0, y1])
    return [round(left / disp_w, 4), round(top / disp_h, 4),
            round(right / disp_w, 4), round(bottom / disp_h, 4)]
