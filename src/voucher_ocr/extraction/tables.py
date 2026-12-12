"""明細表の抽出と突き合わせ。

明細には2つの読み方がある:
  - lines: 正準テキストの行に対する正規表現（テンプレートで確定）
  - grid:  座標クラスタリングによるセル格子（レイアウト推定が材料）

どちらか一方を正とするのではなく、lines を確定抽出とし、grid は
検算として正式に組み込む。両方で取れた数字が食い違えば要確認にする。
grid の生成自体は読み取り層（reading.layout.table_grid）が担い、
ここでは結果の突き合わせだけを行う（抽出層は推定に依存しない）。
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from ..domain.template import FieldSpec, Template, TemplateOptions
from .values import apply_replace, convert_value, preprocess_text


def parse_lines(
    canonical_text: str, spec: FieldSpec, options: TemplateOptions | None
) -> list[dict[str, Any]] | None:
    """lines方式の本体。正準テキストから明細行を dict のリストで返す。"""
    text = preprocess_text(canonical_text, options)
    rules = spec.lines if isinstance(spec.lines, list) else [spec.lines]
    rows: list[dict[str, Any]] = []
    for rule in rules:
        if not rule or not rule.get("line"):
            continue
        section = text
        if rule.get("start"):
            match = re.search(rule["start"], section)
            if not match:
                continue
            section = section[match.end() :]
        if rule.get("end"):
            match = re.search(rule["end"], section)
            if match:
                section = section[: match.start()]
        types = rule.get("types") or {}
        for match in re.finditer(rule["line"], section, re.MULTILINE):
            row = {
                name: convert_value(
                    apply_replace(value, spec.replace)
                    if isinstance(value, str)
                    else value,
                    types.get(name),
                    options,
                )
                for name, value in match.groupdict().items()
                if value is not None
            }
            if row:
                rows.append(row)
    return rows or None


def _numbers_in_rows(rows: list[dict[str, Any]]) -> Counter:
    numbers: Counter = Counter()
    for row in rows:
        for value in row.values():
            if isinstance(value, (int, float)):
                numbers[int(value)] += 1
            elif isinstance(value, str):
                for token in re.findall(r"[\d,]+", value):
                    numbers[int(token.replace(",", ""))] += 1
    return numbers


def _numbers_in_grid(grid: list[list[str]]) -> Counter:
    numbers: Counter = Counter()
    for row in grid:
        for cell in row:
            for token in re.findall(r"[\d,]+", cell):
                numbers[int(token.replace(",", ""))] += 1
    return numbers


def cross_check_detail(
    fields: dict[str, Any],
    template: Template,
    grids: list[list[list[str]]],
) -> list[str]:
    """lines抽出と表格子の数字を突き合わせ、不一致を要確認理由にする。

    grid が取れない、または lines 項目が無い場合は検算しない
    （材料が無いことを不一致とは扱わない）。
    """
    reasons: list[str] = []
    grid_numbers: Counter = Counter()
    for grid in grids:
        grid_numbers += _numbers_in_grid(grid)
    if not grid_numbers:
        return reasons
    for spec in template.fields:
        if spec.parser != "lines":
            continue
        rows = fields.get(spec.name)
        if not isinstance(rows, list) or not rows:
            continue
        line_numbers = _numbers_in_rows(rows)
        # 明細の数字が格子側に無いものがあれば、どちらかが読み違えている
        missing = line_numbers - grid_numbers
        # 日付・数量などの小さい数字は格子外にも出るため、金額級だけ見る
        missing_amounts = sorted(n for n in missing if n >= 100)
        if missing_amounts:
            reasons.append(
                f"明細「{spec.name}」の数字が表格子と一致しない: {missing_amounts}"
            )
    return reasons
