"""汎用抽出（フォールバック）。

テンプレートで取れなかった項目だけを埋めるための最後の手段であり、
正本ではない。合流の優先順位は extraction.fields.merge_fields が決める。
入力は正準テキスト。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from ..domain.template import Template
from .values import preprocess_text



def extract_generic_fields(text: str, template: Template) -> dict[str, Any]:
    """OCRテキスト全体から、ラベル近傍の正規表現で基本項目を取る。"""
    fields: dict[str, Any] = {}
    text = preprocess_text(text, template.options)

    # 明示の日付フォーマットがあれば優先する
    for fmt in template.options.date_formats:
        pattern = re.escape(fmt)
        for token, group in [
            ("%Y", r"(\d{4})"),
            ("%m", r"(\d{1,2})"),
            ("%d", r"(\d{1,2})"),
        ]:
            pattern = pattern.replace(re.escape(token), group)
        match = re.search(pattern, text)
        if match:
            try:
                fields["取引日"] = datetime.strptime(
                    match.group(0), fmt
                ).strftime("%Y-%m-%d")
            except ValueError:
                pass
            break

    match = re.search(r"(\d{4})[/年](\d{1,2})[/月](\d{1,2})", text)
    if match and "取引日" not in fields:
        fields["取引日"] = "%s-%02d-%02d" % (
            match.group(1),
            int(match.group(2)),
            int(match.group(3)),
        )

    for key, label in [
        ("合計金額", template.total_label),
        ("消費税額", template.tax_label),
    ]:
        match = re.search(
            re.escape(label) + r"[^0-9¥\\]{0,10}[¥\\]?\s*([\d,]+)", text
        )
        if match:
            fields[key] = int(match.group(1).replace(",", ""))

    if "合計金額" not in fields:
        amounts = [
            int(a.replace(",", ""))
            for a in re.findall(r"[¥\\]\s*([\d,]+)", text)
        ]
        if amounts:
            fields["合計金額"] = max(amounts)

    match = re.search(r"T\d{13}", text)
    if match:
        fields["登録番号"] = match.group(0)

    return fields
