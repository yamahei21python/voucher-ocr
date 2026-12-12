"""枠登録エディタの座標変換。表示座標と相対座標の対応だけを担う。"""

from __future__ import annotations


def region_from_drag(
    x0: float, y0: float, x1: float, y1: float, disp_w: float, disp_h: float
) -> list[float]:
    """表示上のドラッグ座標を相対座標 [left, top, right, bottom] に変換する。"""
    left, right = sorted([x0, x1])
    top, bottom = sorted([y0, y1])
    return [
        round(left / disp_w, 4),
        round(top / disp_h, 4),
        round(right / disp_w, 4),
        round(bottom / disp_h, 4),
    ]
