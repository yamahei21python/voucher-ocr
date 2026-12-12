"""メイン画面のコントローラ: 入力イベントと pipeline の橋渡し。

画面部品への参照は View プロトコル経由にし、業務処理は pipeline
だけを呼ぶ。重い処理はスレッドで回し、結果は ``after`` で画面へ戻す。
想定外エラーは握り潰さず、状態欄とログに理由を出す。
"""

from __future__ import annotations

import json
import logging
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from typing import Protocol

from ..pipeline import VoucherPipeline
from .editor import open_template_editor
from .state import AppState

logger = logging.getLogger(__name__)


class MainView(Protocol):
    """コントローラが必要とする画面操作。"""

    root: tk.Tk

    @property
    def vendor(self) -> str: ...

    @property
    def use_ensemble(self) -> bool: ...

    def set_vendor(self, vendor: str) -> None: ...

    def set_status(self, message: str) -> None: ...

    def log(self, message: str) -> None: ...


class MainController:
    """ファイル読み取り・処理・テンプレート登録の進行を担う。"""

    def __init__(
        self, view: MainView, pipeline: VoucherPipeline, state: AppState
    ) -> None:
        self.view = view
        self.pipeline = pipeline
        self.state = state

    # -- 読み取り -----------------------------------------------------------

    def load_file(self, path: Path) -> None:
        self.state.current_file = path
        self.view.set_status(f"読み取り中: {path.name}")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        path = self.state.current_file
        if path is None:
            return
        try:
            document, guessed, route_result = self.pipeline.read_and_guess(path)
        except Exception as exc:  # 画面に理由を出して止める
            logger.exception("伝票の読み取りに失敗")
            self._post_status(f"エラー: {exc}")
            return
        self.state.current_document = document

        def update() -> None:
            self.state.guessed_vendor = guessed
            self.view.set_vendor(guessed)
            self.view.set_status(
                f"読み取り完了（{document.method}）。会社名を確認してOKを押してください"
            )
            self.view.log(f"--- 読み取り結果（{document.method}）---")
            self.view.log(document.text[:1500])
            if route_result.vendor_id:
                self.view.log(
                    f"ルーティング: {route_result.vendor_name}"
                    f"（確信度 {route_result.confidence:.2f} / "
                    f"{', '.join(route_result.reasons)}）"
                )
            else:
                self.view.log(
                    "ルーティング: 未知の会社（要確認）。会社名を入力してください"
                )

        self.view.root.after(0, update)

    # -- テンプレート登録 ---------------------------------------------------

    def open_template(self) -> None:
        vendor = self.view.vendor
        if not self.state.current_file or not vendor:
            messagebox.showwarning("未入力", "PDFと会社名を先に入れてください")
            return
        self.pipeline.store.ensure_company(vendor)
        template = self.pipeline.store.load_template(vendor)
        layout_items, page_size = self.state.layout_context()
        if template.fields:
            open_template_editor(
                self.view.root,
                self.pipeline.store,
                self.pipeline.settings,
                self.state.current_file,
                vendor,
                layout_items=layout_items,
                page_size=page_size,
            )
            return
        # 新規の会社: テンプレート案を作ってエディタに「案」として出す。
        # 保存は人間が確認したときだけ（自動保存しない）。
        self.view.set_status("テンプレート案を作成中…")
        threading.Thread(
            target=self._propose_and_open, args=(vendor,), daemon=True
        ).start()

    def _propose_and_open(self, vendor: str) -> None:
        path = self.state.current_file
        if path is None:
            return
        try:
            proposal = self.pipeline.propose_template(path, vendor)
        except Exception as exc:
            logger.exception("テンプレート提案に失敗")
            self._post_status(f"提案エラー: {exc}")
            return

        def open_editor() -> None:
            self.view.set_status(
                "テンプレート案を表示しています（未保存）。"
                "確認・修正して保存してください"
            )
            for note in proposal.notes:
                self.view.log(f"提案メモ: {note}")
            layout_items, page_size = self.state.layout_context()
            open_template_editor(
                self.view.root,
                self.pipeline.store,
                self.pipeline.settings,
                path,
                vendor,
                proposal=proposal,
                layout_items=layout_items,
                page_size=page_size,
            )

        self.view.root.after(0, open_editor)

    # -- 処理 ---------------------------------------------------------------

    def process(self) -> None:
        vendor = self.view.vendor
        if not self.state.current_file:
            messagebox.showwarning("未選択", "先にPDFを入れてください")
            return
        if not vendor:
            messagebox.showwarning("会社名なし", "会社名を入力してください")
            return
        duplicate = self.pipeline.check_duplicate(vendor, self.state.current_file)
        allow_duplicate = False
        if duplicate:
            if not messagebox.askyesno(
                "重複の可能性",
                f"同じ内容のファイルが処理済みです（{duplicate}）。続けますか？",
            ):
                return
            allow_duplicate = True
        self.view.set_status("処理中…")
        threading.Thread(
            target=self._process,
            args=(vendor, allow_duplicate),
            daemon=True,
        ).start()

    def _process(self, vendor: str, allow_duplicate: bool) -> None:
        path = self.state.current_file
        if path is None:
            return
        try:
            result = self.pipeline.process(
                path,
                vendor,
                document=self.state.current_document,
                guessed_vendor=self.state.guessed_vendor,
                use_ensemble=self.view.use_ensemble,
                allow_duplicate=allow_duplicate,
            )
        except Exception as exc:
            logger.exception("伝票処理に失敗")
            self._post_status(f"エラー: {exc}")
            return

        def update() -> None:
            for line in result.log:
                self.view.log(line)
            self.view.log("抽出結果: " + json.dumps(result.fields, ensure_ascii=False))
            if result.journal_entry:
                entry = result.journal_entry
                self.view.log(
                    "仕訳案（下書き）: "
                    f"{entry.date} 借方:{entry.debit_account or '未設定'} "
                    f"貸方:{entry.credit_account or '未設定'} "
                    f"金額:{entry.amount} 税区分:{entry.tax_category or '未設定'}"
                )
            if result.review_reasons:
                self.view.log("要確認: " + " / ".join(result.review_reasons))
            self.view.set_status(f"完了: {result.result_path}")

        self.view.root.after(0, update)

    # -- 共通 ---------------------------------------------------------------

    def _post_status(self, message: str) -> None:
        self.view.root.after(0, lambda: self.view.set_status(message))
