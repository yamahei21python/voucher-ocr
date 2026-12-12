"""抽出の原始操作。

「ラベルの右/下の値を取る」はここに1つだけ置く。
  - 確定抽出（ラベル方式）は、テンプレートで指定されたラベルに対して使う
  - 提案（テンプレート無し）は、ラベル候補の発見に使う
  - Key-Value発見は、ラベル不明のまま組を列挙する用途
いずれも同じ原始操作の使い方の違いであり、実装は共有する。
レイアウト推定には依存しない（座標と文字だけを見る）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..domain.document import OcrItem


@dataclass(frozen=True)
class LabeledValue:
    """ラベルと、その右/下で見つかった値の組。"""

    label: str
    label_item: OcrItem
    value_text: str
    value_item: OcrItem | None = None  # 同行に値が含まれる場合は None


def _same_row_value(
    items: list[OcrItem], label_item: OcrItem, label: str
) -> LabeledValue | None:
    """ラベル項目自体に値が含まれている場合（例:「合計金額 ¥3,300」）。"""
    if label not in label_item.text:
        return None
    rest = label_item.text.split(label, 1)[1].strip()
    if rest and any(ch.isdigit() for ch in rest):
        return LabeledValue(label, label_item, rest, None)
    return None


def value_near_label(
    items: list[OcrItem], label: str, direction: str = "right"
) -> LabeledValue | None:
    """ラベルを含む項目を探し、その右（または下）にある値を返す。

    ラベルと同じ項目に値が含まれていればそれを優先する。
    見つからなければ None。
    """
    for item in items:
        if label not in item.text:
            continue
        same = _same_row_value(items, item, label)
        if same:
            return same
        lx0, ly0, lx1, ly1 = item.bbox
        best: tuple[float, OcrItem] | None = None
        for other in items:
            if other is item:
                continue
            cx, cy = other.center
            if direction == "right" and cx > lx1 and ly0 - 10 <= cy <= ly1 + 10:
                candidate = (cx - lx1, other)
            elif direction == "below" and cy > ly1 and lx0 - 10 <= cx <= lx1 + 200:
                candidate = (cy - ly1, other)
            else:
                continue
            if best is None or candidate[0] < best[0]:
                best = candidate
        if best:
            return LabeledValue(label, item, best[1].text, best[1])
        return None
    return None


def discover_key_values(items: list[OcrItem]) -> list[LabeledValue]:
    """ラベル不明のまま「ラベル 値」の組を列挙する（提案の材料用）。

    各項目をラベル候補として原始操作を当て、右に数字を含む値が
    ある組だけを残す。値として使われた項目はラベル候補から外す。
    """
    pairs: list[LabeledValue] = []
    used_as_value: set[int] = set()
    for item in items:
        label = item.text.strip()
        if not label or id(item) in used_as_value:
            continue
        if any(ch.isdigit() for ch in label):
            continue
        found = value_near_label(items, label, "right")
        if found is None or found.value_item is None:
            continue
        if not any(ch.isdigit() for ch in found.value_text):
            continue
        # 値がラベルの直右にある組だけを採る（行の対応付けを崩さない）
        pairs.append(found)
        used_as_value.add(id(found.value_item))
    return pairs


def key_value_pairs(items: list[OcrItem]) -> list[tuple[str, str]]:
    """発見した組を (ラベル, 値) の文字列ペアで返す。"""
    return [(pair.label, pair.value_text) for pair in discover_key_values(items)]


def region_around(
    page_size: tuple[int, int], item: OcrItem
) -> list[float] | None:
    """OCR項目の外接矩形を少し広げて相対座標の枠にする（提案用）。"""
    width, height = page_size
    if not width or not height or not item.box:
        return None
    x0, y0, x1, y1 = item.bbox
    pad_x, pad_y = width * 0.03, height * 0.02
    return [
        round(max(0.0, (x0 - pad_x) / width), 4),
        round(max(0.0, (y0 - pad_y) / height), 4),
        round(min(1.0, (x1 + pad_x) / width), 4),
        round(min(1.0, (y1 + pad_y) / height), 4),
    ]
