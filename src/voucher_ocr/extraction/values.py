"""抽出値の整形・型変換。抽出方式に依らない共通部品。"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from ..domain.template import TemplateOptions

_CURRENCY_SYMBOLS = "¥\\$€£円"
_DEFAULT_DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%Y年%m月%d日", "%Y.%m.%d"]


def apply_replace(text: str, pairs: list[list[str]]) -> str:
    """置換ペア [パターン, 置換後] を順に正規表現置換する。"""
    for pair in pairs:
        if len(pair) == 2:
            text = re.sub(pair[0], pair[1], text)
    return text


def preprocess_text(text: str, options: TemplateOptions | None) -> str:
    """マッチ前のテキスト整形（options.replace / remove_whitespace）。

    対象は正準テキスト。改行は行構造（lines方式の区間切り）のため残す。
    """
    if options is None:
        return text
    text = apply_replace(text, options.replace)
    if options.remove_whitespace:
        text = re.sub(r"[ \t　]+", "", text)
    return text


def parse_amount(value: Any) -> int | None:
    """文字列から最初の金額らしい数字を取り出す。"""
    if value is None:
        return None
    match = re.search(r"[\d,]+", str(value))
    return int(match.group(0).replace(",", "")) if match else None


def convert_value(
    value: Any, type_name: str | None, options: TemplateOptions | None = None
) -> Any:
    """抽出値を指定型に変換する。変換できなければ元の値を返す。"""
    if value is None or type_name is None:
        return value
    if type_name == "str":
        return str(value).strip()
    if type_name in ("int", "float"):
        if isinstance(value, (int, float)):
            return int(value) if type_name == "int" else float(value)
        cleaned = re.sub(
            r"[\s,，%s]" % re.escape(_CURRENCY_SYMBOLS), "", str(value)
        )
        if options and options.currency:
            cleaned = cleaned.replace(options.currency, "")
        match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
        if not match:
            return value
        number = float(match.group(0))
        return int(number) if type_name == "int" else number
    if type_name == "date":
        text = str(value).strip()
        formats = list(options.date_formats) if options else []
        for fmt in formats + _DEFAULT_DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        match = re.search(r"(\d{4})[/年.-](\d{1,2})[/月.-](\d{1,2})", text)
        if match:
            return "%s-%02d-%02d" % (
                match.group(1), int(match.group(2)), int(match.group(3))
            )
        return value
    return value
