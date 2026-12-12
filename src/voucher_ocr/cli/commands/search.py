"""検索系コマンド: 過去レコード検索と索引再構築。"""

from __future__ import annotations

import argparse
import json

from ...storage.records import RecordIndex
from ..context import settings_from_args
from ..registry import command


def _configure_search(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--vendor", help="取引先（部分一致）")
    parser.add_argument("--from", dest="date_from", help="取引日 YYYY-MM-DD 以降")
    parser.add_argument("--to", dest="date_to", help="取引日 YYYY-MM-DD 以前")
    parser.add_argument("--amount-min", type=int, help="金額の下限")
    parser.add_argument("--amount-max", type=int, help="金額の上限")
    parser.add_argument("--account", help="勘定科目（借方・貸方どちらか、部分一致）")
    parser.add_argument("--keyword", help="摘要・OCR生テキスト・取引先への部分一致")
    parser.add_argument("--needs-review", action="store_true", help="要確認のみ")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--json", action="store_true", help="JSONで出力")


@command("search", "過去の伝票レコードを検索", configure=_configure_search)
def search(args: argparse.Namespace) -> int:
    index = RecordIndex(settings_from_args(args))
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
        print(json.dumps([r.to_dict() for r in records], ensure_ascii=False, indent=2))
        return 0
    for record in records:
        mark = " [要確認]" if record.needs_review else ""
        print(
            f"{record.date} {record.vendor} ¥{record.total_amount} "
            f"借方:{record.debit_account or '未設定'} "
            f"税区分:{record.tax_category or '未設定'} "
            f"{record.summary}{mark}"
        )
        print(f"  証憑: {record.evidence_file}")
    print(f"# {len(records)} 件")
    return 0


@command("rebuild-index", "正本JSONから検索索引を作り直す")
def rebuild_index(args: argparse.Namespace) -> int:
    count = RecordIndex(settings_from_args(args)).rebuild()
    print(f"検索インデックスを再構築しました: {count} 件")
    return 0
