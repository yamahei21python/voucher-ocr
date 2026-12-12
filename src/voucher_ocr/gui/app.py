"""伝票OCRツール GUI のメイン画面（組み立てのみ）。

流れ:
  1. PDF/画像をウィンドウにドラッグ&ドロップ
  2. テキスト層があればそれを、なければOCRで会社名候補を読み取る
  3. 会社名入力欄に候補を入れて表示（人間が確認・修正）
  4. OKで companies/<会社名>/ フォルダへ保存し、テンプレート抽出・
     検算・2エンジン照合・仕訳案（下書き）出力まで行う
  5. 新規の会社ならフォルダとテンプレート雛形を自動作成

責務分担:
  - widgets: 画面部品（tkinter依存はここに閉じる）
  - state: 画面の状態
  - controller: 入力イベントと pipeline の橋渡し
  - app: 部品の組み立てと View の実装だけ

業務ロジックは pipeline 層にあり、GUIは pipeline だけを呼ぶ。
画面要求が増えたら部品を足し、ここで組み立てる。
"""

from __future__ import annotations

import tkinter as tk

from ..config import Settings
from ..pipeline import VoucherPipeline
from .controller import MainController
from .state import AppState
from .widgets import (
    DropArea,
    FileSelectButton,
    LogView,
    StatusBar,
    VendorBar,
    create_root,
)


class App:
    """メイン画面。部品を組み立て、コントローラへ入力を渡す。"""

    def __init__(self, root: tk.Tk, pipeline: VoucherPipeline) -> None:
        self.root = root
        self.state = AppState()
        self.controller = MainController(self, pipeline, self.state)
        root.title("伝票OCRツール")
        root.geometry("640x560")

        drop = DropArea(root, on_file=self.controller.load_file)
        drop.pack(fill="x", padx=12, pady=12)
        FileSelectButton(root, on_file=self.controller.load_file).pack()

        self._status = StatusBar(root)
        self._status.pack(fill="x", padx=12, pady=6)

        self._vendor_bar = VendorBar(
            root,
            on_ok=self.controller.process,
            on_template=self.controller.open_template,
            ensemble_default=pipeline.settings.ensemble_default,
        )
        self._vendor_bar.pack(fill="x", padx=12, pady=6)
        self._vendor_bar.ensemble_check(root).pack(anchor="w", padx=12)

        self._log_view = LogView(root)
        self._log_view.pack(fill="both", expand=True, padx=12, pady=12)

    # -- MainView の実装 -----------------------------------------------------

    @property
    def vendor(self) -> str:
        return self._vendor_bar.vendor

    @property
    def use_ensemble(self) -> bool:
        return self._vendor_bar.use_ensemble

    def set_vendor(self, vendor: str) -> None:
        self._vendor_bar.set_vendor(vendor)

    def set_status(self, message: str) -> None:
        self._status.set(message)

    def log(self, message: str) -> None:
        self._log_view.log(message)


def run_gui(settings: Settings | None = None) -> None:
    pipeline = VoucherPipeline(settings=settings)
    root = create_root()
    App(root, pipeline)
    root.mainloop()


def main() -> None:
    run_gui()


if __name__ == "__main__":
    main()
