import math

from voucher_ocr.domain import OcrItem, RegionKind
from voucher_ocr.extraction.primitives import key_value_pairs
from voucher_ocr.reading.layout import (
    estimate_layout,
    reading_order,
    table_grid,
    to_markdown,
)
from voucher_ocr.reading.preprocess import estimate_skew_angle


def item(text, x, y, w=100, h=20):
    return OcrItem(text=text, box=((x, y), (x + w, y), (x + w, y + h), (x, y + h)))


def test_heading_and_header_footer():
    items = [
        item("ページ1", 500, 5, w=60, h=12),
        item("請求書", 200, 60, w=200, h=48),
        item("本文です", 100, 200),
        item("もう一行", 100, 240),
        item("備考", 100, 280),
        item("フッター", 500, 950, w=80, h=12),
    ]
    laid = {i.text: i.layout for i in estimate_layout(items, (640, 1000))}
    assert laid["請求書"] == RegionKind.HEADING
    assert laid["ページ1"] == RegionKind.HEADER
    assert laid["フッター"] == RegionKind.FOOTER
    assert laid["本文です"] == RegionKind.BODY


def test_reading_order_two_columns():
    # 左段2行・右段2行。行単位で混ぜず、左段を読み終えてから右段
    items = [
        item("右1", 400, 100),
        item("左2", 50, 150),
        item("右2", 400, 150),
        item("左1", 50, 100),
    ]
    assert [i.text for i in reading_order(items)] == ["左1", "左2", "右1", "右2"]


def test_reading_order_vertical_right_to_left():
    items = [
        OcrItem(text="左列", box=((50, 100), (80, 100), (80, 300), (50, 300))),
        OcrItem(text="右列", box=((400, 100), (430, 100), (430, 300), (400, 300))),
    ]
    assert [i.text for i in reading_order(items)] == ["右列", "左列"]


def test_table_grid_and_markdown():
    items = [item("請求書", 200, 20, w=200, h=44)]
    rows = [["品目", "数量", "金額"], ["用紙", "5", "3000"], ["インク", "2", "1200"]]
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            items.append(item(cell, 50 + c * 200, 150 + r * 40, w=120))
    grid = table_grid(items[1:])
    assert grid == rows
    md = to_markdown(items, (640, 860))
    assert "# 請求書" in md
    assert "| 品目 | 数量 | 金額 |" in md
    assert "| 用紙 | 5 | 3000 |" in md


def test_key_value_pairs():
    items = [
        item("合計金額", 50, 100),
        item("¥3,300", 300, 100),
        item("消費税", 50, 150),
        item("¥300", 300, 150),
        item("単独の行", 50, 200),
    ]
    assert key_value_pairs(items) == [("合計金額", "¥3,300"), ("消費税", "¥300")]


def test_estimate_skew_angle():
    angle = math.radians(3.0)
    items = []
    for i in range(5):
        x, y, w, h = 50, 100 + i * 50, 200, 20
        dx, dy = w * math.cos(angle), w * math.sin(angle)
        items.append(
            OcrItem(
                text="行",
                box=((x, y), (x + dx, y + dy), (x + dx, y + dy + h), (x, y + h)),
            )
        )
    assert abs(estimate_skew_angle(items) - 3.0) < 0.1
    assert estimate_skew_angle([]) == 0.0
