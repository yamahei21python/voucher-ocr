"""コマンドライン入口。

使い方:
  voucher-ocr gui                          GUIを起動
  voucher-ocr route "関西電力"              会社判定だけ試す
  voucher-ocr route --list                 登録簿の一覧
  voucher-ocr detect                       GPUと実行経路の判定
  voucher-ocr ocr 伝票.png [--ensemble]    OCRだけ実行
  voucher-ocr process 伝票.pdf --vendor 関西電力
  voucher-ocr edit-template 伝票.pdf --vendor 関西電力
  voucher-ocr propose-template 伝票.pdf --vendor 新規会社   # テンプレート案を表示（保存しない）
  voucher-ocr search --vendor 関西電力 --from 2026-11-01 --keyword 電気
  voucher-ocr rebuild-index                # 正本JSONから検索索引を作り直す
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import Settings
from .errors import VoucherOcrError
from .reading.engines.environment import detect_environment
from .reading.engines.ensemble import EnsembleChecker
from .reading.engines.ndlocr import NdlocrEngine
from .reading.engines.rapidocr import RapidOcrEngine
from .pipeline import VoucherPipeline
from .routing import VendorRouter
from .storage.companies import CompanyStore


def _settings(args: argparse.Namespace) -> Settings:
    return Settings(data_dir=Path(args.data_dir))


def _cmd_gui(args: argparse.Namespace) -> int:
    from .gui.app import run_gui

    run_gui(_settings(args))
    return 0


def _cmd_route(args: argparse.Namespace) -> int:
    store = CompanyStore(_settings(args))
    registry = store.load_registry()
    if args.list:
        for entry in registry:
            print(entry.id, entry.name, entry.aliases)
        return 0
    text = ""
    if args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8")
    elif args.text:
        text = " ".join(args.text)
    else:
        text = sys.stdin.read()
    result = VendorRouter(registry).route(text)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


def _cmd_detect(args: argparse.Namespace) -> int:
    print(json.dumps(detect_environment().to_dict(), ensure_ascii=False, indent=2))
    return 0


def _cmd_ocr(args: argparse.Namespace) -> int:
    settings = _settings(args)
    engine = RapidOcrEngine(
        model=args.model,
        profile=args.profile,
        cache_path=settings.tune_cache_path,
        retune=args.retune,
    )
    for image in args.images:
        path = Path(image)
        if args.ensemble:
            secondary = NdlocrEngine()
            checker = EnsembleChecker(
                engine, secondary if secondary.available() else None
            )
            result = checker.check(path)
            print(f"--- {image} verdict={result.verdict} route={engine.route}")
            print(engine.recognize_text(path))
            if result.reasons:
                print("要確認:", " / ".join(result.reasons))
        else:
            print(engine.recognize_text(path))
            print(f"# route={engine.route}", file=sys.stderr)
    return 0


def _cmd_process(args: argparse.Namespace) -> int:
    settings = _settings(args)
    if args.export_format:
        settings.export_format = args.export_format
    pipeline = VoucherPipeline(settings=settings)
    path = Path(args.file)
    document, guessed, _ = pipeline.read_and_guess(path)
    vendor = args.vendor or guessed
    if not vendor:
        print("会社名を判定できませんでした。--vendor で指定してください",
              file=sys.stderr)
        return 1
    result = pipeline.process(
        path,
        vendor,
        document=document,
        guessed_vendor=guessed,
        use_ensemble=not args.no_ensemble,
        allow_duplicate=args.force,
    )
    if result.duplicate_of:
        print(f"重複のため中止（処理済み: {result.duplicate_of}）。"
              "続ける場合は --force", file=sys.stderr)
        return 1
    for line in result.log:
        print(line)
    print("抽出結果:", json.dumps(result.fields, ensure_ascii=False))
    if result.journal_entry:
        print("仕訳案（下書き）:",
              json.dumps(result.journal_entry.to_dict(), ensure_ascii=False))
    if result.review_reasons:
        print("要確認:", " / ".join(result.review_reasons))
    return 0


def _cmd_propose_template(args: argparse.Namespace) -> int:
    pipeline = VoucherPipeline(settings=_settings(args))
    proposal = pipeline.propose_template(Path(args.file), args.vendor)
    print(json.dumps(proposal.to_dict(), ensure_ascii=False, indent=2))
    print("# これは案です。保存は枠登録エディタで確認してから行ってください",
          file=sys.stderr)
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    from .storage.records import RecordIndex

    index = RecordIndex(_settings(args))
    records = index.search(
        vendor=args.vendor,
        date_from=args.date_from,
        date_to=args.date_to,
        amount_min=args.amount_min,
        amount_max=args.amount_max,
        account=args.account,
        keyword=args.keyword,
        needs_review_only=args.needs_review,
        limit=args.limit,
    )
    if args.json:
        print(json.dumps([r.to_dict() for r in records],
                         ensure_ascii=False, indent=2))
        return 0
    for r in records:
        mark = " [要確認]" if r.needs_review else ""
        print(
            f"{r.date} {r.vendor} ¥{r.total_amount} "
            f"借方:{r.debit_account or '未設定'} 税区分:{r.tax_category or '未設定'} "
            f"{r.summary}{mark}"
        )
        print(f"  証憑: {r.evidence_file}")
    print(f"# {len(records)} 件")
    return 0


def _cmd_rebuild_index(args: argparse.Namespace) -> int:
    from .storage.records import RecordIndex

    count = RecordIndex(_settings(args)).rebuild()
    print(f"検索インデックスを再構築しました: {count} 件")
    return 0


def _cmd_edit_template(args: argparse.Namespace) -> int:
    import tkinter as tk

    from .gui.editor import open_template_editor

    settings = _settings(args)
    store = CompanyStore(settings)
    store.ensure_company(args.vendor)
    root = tk.Tk()
    root.withdraw()
    editor = open_template_editor(
        root, store, settings, Path(args.file), args.vendor
    )
    editor.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="voucher-ocr", description="伝票OCRツール")
    parser.add_argument(
        "--data-dir", default=".",
        help="データ配置の起点（companies/ と registry.json を置く場所）",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("gui", help="GUIを起動")

    route = sub.add_parser("route", help="会社判定だけ試す")
    route.add_argument("text", nargs="*")
    route.add_argument("--text-file")
    route.add_argument("--list", action="store_true", help="登録簿の一覧")

    sub.add_parser("detect", help="GPUと実行経路の判定")

    ocr = sub.add_parser("ocr", help="OCRだけ実行")
    ocr.add_argument("images", nargs="+")
    ocr.add_argument("--profile", choices=["auto", "cpu", "gpu"], default="auto")
    ocr.add_argument("--model", choices=["small", "medium"], default="medium")
    ocr.add_argument("--retune", action="store_true", help="最速経路を再実測")
    ocr.add_argument("--ensemble", action="store_true", help="2エンジン照合")

    process = sub.add_parser("process", help="伝票1件を処理して仕訳案まで出す")
    process.add_argument("file")
    process.add_argument("--vendor", help="会社名（省略時は自動判定）")
    process.add_argument("--no-ensemble", action="store_true")
    process.add_argument("--force", action="store_true", help="重複でも処理する")
    process.add_argument("--export-format", help="仕訳案の出力形式（既定 generic-csv）")

    propose = sub.add_parser(
        "propose-template", help="テンプレート案を表示（保存しない）"
    )
    propose.add_argument("file")
    propose.add_argument("--vendor", required=True)

    search = sub.add_parser("search", help="過去の伝票レコードを検索")
    search.add_argument("--vendor", help="取引先（部分一致）")
    search.add_argument("--from", dest="date_from", help="取引日 YYYY-MM-DD 以降")
    search.add_argument("--to", dest="date_to", help="取引日 YYYY-MM-DD 以前")
    search.add_argument("--amount-min", type=int, help="金額の下限")
    search.add_argument("--amount-max", type=int, help="金額の上限")
    search.add_argument("--account", help="勘定科目（借方・貸方どちらか、部分一致）")
    search.add_argument("--keyword", help="摘要・OCR生テキスト・取引先への部分一致")
    search.add_argument("--needs-review", action="store_true", help="要確認のみ")
    search.add_argument("--limit", type=int, default=100)
    search.add_argument("--json", action="store_true", help="JSONで出力")

    sub.add_parser("rebuild-index", help="正本JSONから検索索引を作り直す")

    edit = sub.add_parser("edit-template", help="枠登録エディタを開く")
    edit.add_argument("file")
    edit.add_argument("--vendor", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "gui": _cmd_gui,
        "route": _cmd_route,
        "detect": _cmd_detect,
        "ocr": _cmd_ocr,
        "process": _cmd_process,
        "edit-template": _cmd_edit_template,
        "propose-template": _cmd_propose_template,
        "search": _cmd_search,
        "rebuild-index": _cmd_rebuild_index,
    }
    handler = handlers.get(args.command or "gui")
    if handler is None:
        parser.print_help()
        return 2
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    try:
        return handler(args)
    except VoucherOcrError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
