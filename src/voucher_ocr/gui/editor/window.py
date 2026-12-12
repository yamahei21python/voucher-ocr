"""枠登録エディタのウィンドウ。

伝票画像を表示し、項目の場所をドラッグで囲んで教える。
囲んだ枠は相対座標として会社フォルダの template.json に保存され、
切り抜き画像（見本）も crops/ に残る。

テンプレート案が渡された場合は破線の枠で「案」として表示する。
案は自動保存されず、人間が「提案を採用して保存」を押すか、
枠を囲み直して修正したときに初めて保存される。

描画は layers、座標変換は geometry に分け、ここは画面の組み立てと
入力イベント、保存の呼び出しだけを担う。
"""

from __future__ import annotations

import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog

from ...config import Settings
from ...domain import OcrItem
from ...extraction.proposal import TemplateProposal, approve_proposal
from ...reading.reader import render_pdf_pages
from ...storage.companies import CompanyStore
from .geometry import region_from_drag
from .layers import EditorLayers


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
        self.layers = EditorLayers(self.canvas, self.display.width, self.display.height)
        self._refresh_layers()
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
            tk.Label(self, text=f"提案（破線・未保存）: {notes}", wraplength=880).pack()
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

    # -- 描画 ---------------------------------------------------------------

    def _refresh_layers(self) -> None:
        self.layers.draw_existing(self.store.load_template(self.vendor))
        self.layers.draw_proposal(self.proposal)

    def _toggle_layout_layer(self) -> None:
        if self._show_layout.get():
            self.layers.draw_layout(self.layout_items, self.page_size)
        else:
            self.layers.clear_layout()

    # -- 操作 ---------------------------------------------------------------

    def _adopt_proposal(self) -> None:
        """人間が確認した提案を保存する。ここで初めてファイルに書く。"""
        if not self.proposal:
            return
        template = approve_proposal(
            self.proposal, existing=self.store.load_template(self.vendor)
        )
        path = self.store.save_template(self.vendor, template)
        self.proposal = None
        self._refresh_layers()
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
            name = field_name.strip()
            path = self.store.save_field_template(
                self.vendor, name, region, self.image_path
            )
            if self.proposal:
                self.proposal.fields = [
                    pf for pf in self.proposal.fields if pf.spec.name != name
                ]
            self._refresh_layers()
            messagebox.showinfo("保存", f"{name} を保存しました\n{path}", parent=self)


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
        parent,
        store,
        settings,
        source,
        vendor,
        proposal,
        layout_items=layout_items,
        page_size=page_size,
    )
