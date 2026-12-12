"""レイアウト解析の自前ヒューリスティック。

OCR項目（文字＋座標）から、領域種別・読み順・表構造を推定する。
学習モデルは使わず、座標と文字サイズの規則だけで判定する。
伝票のような定型文書では、これで十分に効く場面が多い。

- 領域種別: 見出し / 本文 / 表セル / ヘッダー / フッター / 縦書き
- 読み順: XYカット法（段組みを縦の空白で割り、行を横の空白で割る）
- 表構造: 行・列クラスタリングで明細表をセル格子にする
- Key-Value: 同じ行で左がラベル・右が値の組を拾う
"""

from __future__ import annotations

import statistics
from dataclasses import replace
from enum import Enum

from ..domain import OcrItem, PageSize


class RegionKind(str, Enum):
    """OCR項目のレイアウト上の役割。"""

    HEADING = "見出し"
    BODY = "本文"
    TABLE_CELL = "表セル"
    HEADER = "ヘッダー"
    FOOTER = "フッター"
    VERTICAL = "縦書き"
    UNKNOWN = "不明"


def _width(item: OcrItem) -> float:
    left, _, right, _ = item.bbox
    return max(right - left, 0.0)


def _height(item: OcrItem) -> float:
    _, top, _, bottom = item.bbox
    return max(bottom - top, 0.0)


def is_vertical(item: OcrItem) -> bool:
    """縦書きらしい項目か（高さが幅の2倍超で、複数文字）。"""
    return len(item.text) >= 2 and _height(item) > _width(item) * 2


def cluster_rows(items: list[OcrItem]) -> list[list[OcrItem]]:
    """縦方向に重なる項目を同じ行としてまとめる（上から順）。"""
    rows: list[list[OcrItem]] = []
    for item in sorted(items, key=lambda i: i.center[1]):
        placed = False
        for row in rows:
            ref = row[0]
            overlap = min(item.bbox[3], ref.bbox[3]) - max(item.bbox[1], ref.bbox[1])
            if overlap > min(_height(item), _height(ref)) * 0.5:
                row.append(item)
                placed = True
                break
        if not placed:
            rows.append([item])
    for row in rows:
        row.sort(key=lambda i: i.bbox[0])
    rows.sort(key=lambda r: min(i.bbox[1] for i in r))
    return rows


def _column_centers(rows: list[list[OcrItem]], tolerance: float) -> list[float]:
    """行群から列の中心位置を推定する。"""
    centers: list[float] = []
    for row in rows:
        for item in row:
            cx = item.center[0]
            if not any(abs(cx - c) <= tolerance for c in centers):
                centers.append(cx)
    return sorted(centers)


def table_grid(items: list[OcrItem]) -> list[list[str]]:
    """項目群を行・列クラスタリングで表の格子（文字列の2次元配列）にする。

    明細表のように行と列がそろった領域を想定する。列が1つしか
    無い場合は表とみなさず空リストを返す。
    """
    boxed = [i for i in items if i.box]
    if len(boxed) < 4:
        return []
    rows = cluster_rows(boxed)
    if len(rows) < 2:
        return []
    median_w = statistics.median(_width(i) for i in boxed) or 1.0
    columns = _column_centers(rows, tolerance=max(median_w * 0.6, 20.0))
    if len(columns) < 2:
        return []
    grid: list[list[str]] = []
    for row in rows:
        cells = [""] * len(columns)
        for item in row:
            col = min(range(len(columns)),
                      key=lambda c: abs(columns[c] - item.center[0]))
            cells[col] = (cells[col] + " " + item.text).strip()
        grid.append(cells)
    return grid


def _in_table(item: OcrItem, rows: list[list[OcrItem]]) -> bool:
    """3列以上そろった行が2行以上ある領域に属するか。"""
    wide_rows = [r for r in rows if len(r) >= 3]
    if len(wide_rows) < 2:
        return False
    return any(item in row for row in wide_rows)


def estimate_layout(items: list[OcrItem],
                    page_size: PageSize = (0, 0)) -> list[OcrItem]:
    """各項目に領域種別（layout）を付けて返す。

    判定材料は文字の高さ（見出しは本文より大きい）、ページ内の
    位置（上下端はヘッダー/フッター）、行の列数（表セル）、
    縦横比（縦書き）。
    """
    boxed = [i for i in items if i.box and _height(i) > 0]
    if not boxed:
        return list(items)
    median_h = statistics.median(_height(i) for i in boxed)
    page_h = page_size[1] or max(i.bbox[3] for i in boxed)
    rows = cluster_rows(boxed)
    result: list[OcrItem] = []
    for item in items:
        if not item.box:
            result.append(item)
            continue
        top, bottom = item.bbox[1], item.bbox[3]
        if is_vertical(item):
            kind = RegionKind.VERTICAL
        elif page_h and bottom <= page_h * 0.06:
            kind = RegionKind.HEADER
        elif page_h and top >= page_h * 0.94:
            kind = RegionKind.FOOTER
        elif _in_table(item, rows):
            kind = RegionKind.TABLE_CELL
        elif _height(item) >= median_h * 1.5 and len(item.text) <= 30:
            kind = RegionKind.HEADING
        else:
            kind = RegionKind.BODY
        result.append(replace(item, layout=kind.value))
    return result


def _largest_gap(items: list[OcrItem], axis: int) -> tuple[float, float] | None:
    """指定軸（0=横方向の空白で縦に割る / 1=縦方向の空白で横に割る）の
    最大の空白区間 (開始, 終了) を返す。空白が無ければ None。"""
    spans = sorted(
        (i.bbox[axis], i.bbox[axis + 2]) for i in items if i.box
    )
    if len(spans) < 2:
        return None
    best: tuple[float, float] | None = None
    covered_end = spans[0][1]
    for start, end in spans[1:]:
        if start > covered_end:
            gap = (covered_end, start)
            if best is None or gap[1] - gap[0] > best[1] - best[0]:
                best = gap
        covered_end = max(covered_end, end)
    return best


def reading_order(items: list[OcrItem]) -> list[OcrItem]:
    """人間が読む順に項目を並べ替える（XYカット法）。

    ページを最も大きな空白で再帰的に割り、段組みでは左段を
    読み終えてから右段へ進む。縦書きが多数派の場合は列を
    右から左へ読む。座標の無い項目は末尾に元の順で残す。
    """
    boxed = [i for i in items if i.box]
    unboxed = [i for i in items if not i.box]
    if len(boxed) <= 1:
        return list(items)
    vertical_majority = (
        sum(1 for i in boxed if is_vertical(i)) > len(boxed) / 2
    )
    return _xy_cut(boxed, vertical_majority) + unboxed


def _xy_cut(items: list[OcrItem], vertical: bool) -> list[OcrItem]:
    if len(items) <= 1:
        return list(items)
    median_h = statistics.median(_height(i) for i in items) or 1.0
    gap_x = _largest_gap(items, axis=0)  # 縦の空白（段の境目）
    gap_y = _largest_gap(items, axis=1)  # 横の空白（行・段落の境目）
    # 段の境目が十分広ければ、行の境目より優先して段で割る
    if gap_x and gap_x[1] - gap_x[0] >= median_h * 1.5:
        boundary = (gap_x[0] + gap_x[1]) / 2
        left = [i for i in items if i.center[0] < boundary]
        right = [i for i in items if i.center[0] >= boundary]
        if left and right:
            first, second = (right, left) if vertical else (left, right)
            return _xy_cut(first, vertical) + _xy_cut(second, vertical)
    if gap_y and gap_y[1] - gap_y[0] >= median_h * 0.3:
        boundary = (gap_y[0] + gap_y[1]) / 2
        upper = [i for i in items if i.center[1] < boundary]
        lower = [i for i in items if i.center[1] >= boundary]
        if upper and lower:
            return _xy_cut(upper, vertical) + _xy_cut(lower, vertical)
    # 割れない場合は行単位で左から右（縦書きは右から左）
    ordered: list[OcrItem] = []
    for row in cluster_rows(items):
        ordered.extend(reversed(row) if vertical else row)
    return ordered


def key_value_pairs(items: list[OcrItem]) -> list[tuple[str, str]]:
    """同じ行で「ラベル 値」の並びになっている組を拾う。

    帳票の項目名→値の対応を、テンプレート無しでも拾えるようにする。
    2項目の行で、左が数字で終わらず右に数字を含むものを組とみなす。
    """
    pairs: list[tuple[str, str]] = []
    for row in cluster_rows([i for i in items if i.box]):
        if len(row) != 2:
            continue
        label, value = row[0].text.strip(), row[1].text.strip()
        if label and value and any(ch.isdigit() for ch in value):
            pairs.append((label, value))
    return pairs


def to_markdown(items: list[OcrItem], page_size: PageSize = (0, 0)) -> str:
    """構造を保ったMarkdownに変換する。

    見出しは ``#``、表セル領域はMarkdown表、それ以外は読み順の行。
    人間が確認用に読むための出力で、抽出の正本ではない。
    """
    laid = estimate_layout(reading_order(items), page_size)
    lines: list[str] = []
    table_items = [i for i in laid if i.layout == RegionKind.TABLE_CELL.value]
    grid = table_grid(table_items) if table_items else []
    table_done = False
    for item in laid:
        if item.layout == RegionKind.TABLE_CELL.value:
            if grid and not table_done:
                lines.append("| " + " | ".join(grid[0]) + " |")
                lines.append("|" + " --- |" * len(grid[0]))
                for row in grid[1:]:
                    lines.append("| " + " | ".join(row) + " |")
                table_done = True
            continue
        if item.layout == RegionKind.HEADING.value:
            lines.append("# " + item.text)
        elif item.layout in (RegionKind.HEADER.value, RegionKind.FOOTER.value):
            continue
        else:
            lines.append(item.text)
    return "\n".join(lines)
