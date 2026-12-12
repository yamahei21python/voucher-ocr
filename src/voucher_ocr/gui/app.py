"""伝票OCRツール GUI。

流れ:
  1. PDF/画像をウィンドウにドラッグ&ドロップ
  2. テキスト層があればそれを、なければOCRで会社名候補を読み取る
  3. 会社名入力欄に候補を入れて表示（人間が確認・修正）
  4. OKで companies/<会社名>/ フォルダへ保存し、テンプレート抽出・
     検算・2エンジン照合・仕訳案（下書き）出力まで行う
  5. 新規の会社ならフォルダとテンプレート雛形を自動作成

業務ロジックは pipeline 層にあり、ここは表示と入力だけを担う。
"""

from __future__ import annotations

import json
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    HAS_DND = True
except ImportError:  # tkinterdnd2 は任意依存
    HAS_DND = False

from ..config import Settings
from ..domain import Document
from ..pipeline import VoucherPipeline
from .editor import open_template_editor


class App:
    def __init__(self, root: tk.Misc, pipeline: VoucherPipeline) -> None:
        self.root = root
        self.pipeline = pipeline
        self.current_file: Path | None = None
        self.current_document: Document | None = None
        self.guessed_vendor = ""
        root.title("伝票OCRツール")
        root.geometry("640x560")

        drop = tk.Label(
            root,
            text="ここにPDF / 画像をドラッグ&ドロップ",
            relief="ridge",
            height=5,
            font=("", 14),
        )
        drop.pack(fill="x", padx=12, pady=12)
        if HAS_DND:
            drop.drop_target_register(DND_FILES)  # type: ignore[attr-defined]
            drop.dnd_bind("<<Drop>>", self.on_drop)  # type: ignore[attr-defined]
        else:
            drop.config(
                text="ドラッグ&ドロップ未対応（tkinterdnd2未導入）\n"
                "下のボタンで選択してください"
            )
        ttk.Button(root, text="ファイルを選択", command=self.on_select).pack()

        self.status = tk.Label(root, text="待機中", anchor="w")
        self.status.pack(fill="x", padx=12, pady=6)

        frame = ttk.Frame(root)
        frame.pack(fill="x", padx=12, pady=6)
        ttk.Label(frame, text="会社名:").pack(side="left")
        self.vendor_var = tk.StringVar()
        ttk.Entry(frame, textvariable=self.vendor_var, width=36).pack(
            side="left", padx=6
        )
        ttk.Button(frame, text="OK（この会社で処理）", command=self.on_ok).pack(
            side="left"
        )
        ttk.Button(
            frame, text="テンプレート登録（枠で囲む）", command=self.on_template
        ).pack(side="left", padx=6)
        self.ensemble_var = tk.BooleanVar(
            value=pipeline.settings.ensemble_default
        )
        ttk.Checkbutton(
            root, text="2エンジン照合（精度優先）", variable=self.ensemble_var
        ).pack(anchor="w", padx=12)

        self.output = tk.Text(root, height=18)
        self.output.pack(fill="both", expand=True, padx=12, pady=12)

    # -- 表示 ---------------------------------------------------------------

    def log(self, message: str) -> None:
        self.output.insert("end", message + "\n")
        self.output.see("end")

    # -- 入力 ---------------------------------------------------------------

    def on_drop(self, event: tk.Event) -> None:
        paths = self.root.tk.splitlist(event.data)  # type: ignore[attr-defined]
        if paths:
            self.load_file(Path(paths[0]))

    def on_select(self) -> None:
        path = filedialog.askopenfilename(
            filetypes=[("PDF/画像", "*.pdf *.png *.jpg *.jpeg")]
        )
        if path:
            self.load_file(Path(path))

    def load_file(self, path: Path) -> None:
        self.current_file = path
        self.status.config(text=f"読み取り中: {path.name}")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.current_file is not None
        try:
            document, guessed, route_result = self.pipeline.read_and_guess(
                self.current_file
            )
        except Exception as exc:
            self.root.after(
                0, lambda: self.status.config(text=f"エラー: {exc}")
            )
            return
        self.current_document = document

        def update() -> None:
            self.guessed_vendor = guessed
            self.vendor_var.set(guessed)
            self.status.config(
                text=f"読み取り完了（{document.method}）。"
                "会社名を確認してOKを押してください"
            )
            self.log(f"--- 読み取り結果（{document.method}）---")
            self.log(document.text[:1500])
            if route_result.vendor_name_name_id:
                self.log(
                    f"ルーティング: {route_result.vendor_name_name}"
                    f"（確信度 {route_result.confidence:.2f} / "
                    f"{', '.join(route_result.reasons)}）"
                )
            else:
                self.log(
                    "ルーティング: 未知の会社（要確認）。会社名を入力してください"
                )

        self.root.after(0, update)

    # -- 操作 ---------------------------------------------------------------

    def on_template(self) -> None:
        vendor = self.vendor_var.get().strip()
        if not self.current_file or not vendor:
            messagebox.showwarning("未入力", "PDFと会社名を先に入れてください")
            return
        self.pipeline.store.ensure_company(vendor)
        template = self.pipeline.store.load_template(vendor)
        layout_items, page_size = self._layout_context()
        if template.fields:
            open_template_editor(
                self.root,
                self.pipeline.store,
                self.pipeline.settings,
                self.current_file,
                vendor,
                layout_items=layout_items,
                page_size=page_size,
            )
            return
        # 新規の会社: テンプレート案を作ってエディタに「案」として出す。
        # 保存は人間が確認したときだけ（自動保存しない）。
        self.status.config(text="テンプレート案を作成中…")
        threading.Thread(
            target=self._propose_and_open, args=(vendor,), daemon=True
        ).start()

    def _layout_context(self):
        """レイアウト推定の参考表示用に、先頭ページのOCR項目を返す。"""
        if self.current_document and self.current_document.pages:
            page = self.current_document.pages[0]
            return page.items, page.size
        return [], (0, 0)

    def _propose_and_open(self, vendor: str) -> None:
        assert self.current_file is not None
        try:
            proposal = self.pipeline.propose_template(
                self.current_file, vendor
            )
        except Exception as exc:
            self.root.after(
                0, lambda: self.status.config(text=f"提案エラー: {exc}")
            )
            return

        def open_editor() -> None:
            self.status.config(
                text="テンプレート案を表示しています（未保存）。"
                "確認・修正して保存してください"
            )
            for note in proposal.notes:
                self.log(f"提案メモ: {note}")
            open_template_editor(
                self.root,
                self.pipeline.store,
                self.pipeline.settings,
                self.current_file,  # type: ignore[arg-type]
                vendor,
                proposal=proposal,
                layout_items=self._layout_context()[0],
                page_size=self._layout_context()[1],
            )

        self.root.after(0, open_editor)

    def on_ok(self) -> None:
        vendor = self.vendor_var.get().strip()
        if not self.current_file:
            messagebox.showwarning("未選択", "先にPDFを入れてください")
            return
        if not vendor:
            messagebox.showwarning("会社名なし", "会社名を入力してください")
            return
        duplicate = self.pipeline.check_duplicate(vendor, self.current_file)
        allow_duplicate = False
        if duplicate:
            if not messagebox.askyesno(
                "重複の可能性",
                f"同じ内容のファイルが処理済みです（{duplicate}）。続けますか？",
            ):
                return
            allow_duplicate = True
        self.status.config(text="処理中…")
        threading.Thread(
            target=self._process,
            args=(vendor, allow_duplicate),
            daemon=True,
        ).start()

    def _process(self, vendor: str, allow_duplicate: bool) -> None:
        assert self.current_file is not None
        try:
            result = self.pipeline.process(
                self.current_file,
                vendor,
                document=self.current_document,
                guessed_vendor=self.guessed_vendor,
                use_ensemble=self.ensemble_var.get(),
                allow_duplicate=allow_duplicate,
            )
        except Exception as exc:
            self.root.after(
                0, lambda: self.status.config(text=f"エラー: {exc}")
            )
            return

        def update() -> None:
            for line in result.log:
                self.log(line)
            self.log(
                "抽出結果: " + json.dumps(result.fields, ensure_ascii=False)
            )
            if result.journal_entry:
                entry = result.journal_entry
                self.log(
                    "仕訳案（下書き）: "
                    f"{entry.date} 借方:{entry.debit_account or '未設定'} "
                    f"貸方:{entry.credit_account or '未設定'} "
                    f"金額:{entry.amount} 税区分:{entry.tax_category or '未設定'}"
                )
            if result.review_reasons:
                self.log("要確認: " + " / ".join(result.review_reasons))
            self.status.config(text=f"完了: {result.result_path}")

        self.root.after(0, update)


def run_gui(settings: Settings | None = None) -> None:
    pipeline = VoucherPipeline(settings=settings)
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    App(root, pipeline)
    root.mainloop()


def main() -> None:
    run_gui()


if __name__ == "__main__":
    main()
