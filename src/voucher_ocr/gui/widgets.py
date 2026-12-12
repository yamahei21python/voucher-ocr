"""メイン画面の部品。tkinter依存はこのモジュールと app/editor に閉じる。

部品はコールバックで外へ通知するだけにし、業務処理は持たない。
画面要求が増えたら、部品を足して app で組み立てる。
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, ttk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    HAS_DND = True
except ImportError:  # tkinterdnd2 は任意依存
    HAS_DND = False
    TkinterDnD = None


def create_root() -> tk.Tk:
    """ドラッグ&ドロップ対応があればそれを使い、無ければ通常のTkを返す。"""
    if HAS_DND:
        return TkinterDnD.Tk()  # type: ignore[no-any-return]
    return tk.Tk()


class DropArea(tk.Label):
    """PDF/画像のドラッグ&ドロップ受け付け部品。"""

    def __init__(self, parent: tk.Misc, on_file: Callable[[Path], None]) -> None:
        super().__init__(
            parent,
            text="ここにPDF / 画像をドラッグ&ドロップ",
            relief="ridge",
            height=5,
            font=("", 14),
        )
        self._on_file = on_file
        if HAS_DND:
            self.drop_target_register(DND_FILES)  # type: ignore[attr-defined]
            self.dnd_bind("<<Drop>>", self._on_drop)  # type: ignore[attr-defined]
        else:
            self.config(
                text="ドラッグ&ドロップ未対応（tkinterdnd2未導入）\n"
                "下のボタンで選択してください"
            )

    def _on_drop(self, event: tk.Event) -> None:
        paths = self.tk.splitlist(event.data)  # type: ignore[attr-defined]
        if paths:
            self._on_file(Path(paths[0]))


class FileSelectButton(ttk.Button):
    """ファイル選択ダイアログを開くボタン。"""

    def __init__(self, parent: tk.Misc, on_file: Callable[[Path], None]) -> None:
        super().__init__(parent, text="ファイルを選択", command=self._select)
        self._on_file = on_file

    def _select(self) -> None:
        path = filedialog.askopenfilename(
            filetypes=[("PDF/画像", "*.pdf *.png *.jpg *.jpeg")]
        )
        if path:
            self._on_file(Path(path))


class StatusBar(tk.Label):
    """1行の状態表示。"""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, text="待機中", anchor="w")

    def set(self, message: str) -> None:
        self.config(text=message)


class VendorBar(ttk.Frame):
    """会社名入力欄と操作ボタン群。"""

    def __init__(
        self,
        parent: tk.Misc,
        on_ok: Callable[[], None],
        on_template: Callable[[], None],
        ensemble_default: bool,
    ) -> None:
        super().__init__(parent)
        ttk.Label(self, text="会社名:").pack(side="left")
        self.vendor_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.vendor_var, width=36).pack(
            side="left", padx=6
        )
        ttk.Button(self, text="OK（この会社で処理）", command=on_ok).pack(side="left")
        ttk.Button(self, text="テンプレート登録（枠で囲む）", command=on_template).pack(
            side="left", padx=6
        )
        self.ensemble_var = tk.BooleanVar(value=ensemble_default)

    @property
    def vendor(self) -> str:
        return self.vendor_var.get().strip()

    def set_vendor(self, vendor: str) -> None:
        self.vendor_var.set(vendor)

    @property
    def use_ensemble(self) -> bool:
        return bool(self.ensemble_var.get())

    def ensemble_check(self, parent: tk.Misc) -> ttk.Checkbutton:
        """2エンジン照合のチェックボックス（配置は呼び出し側）。"""
        return ttk.Checkbutton(
            parent, text="2エンジン照合（精度優先）", variable=self.ensemble_var
        )


class LogView(tk.Text):
    """処理ログの表示欄。"""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, height=18)

    def log(self, message: str) -> None:
        self.insert("end", message + "\n")
        self.see("end")
