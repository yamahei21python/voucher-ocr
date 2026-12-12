"""OCR前の画像前処理（任意）。

撮影・スキャンで傾いた伝票は、そのままでは行の対応付けや
枠抽出が崩れる。ここでは傾き角の推定と回転補正だけを行う。
画像処理は PIL が入っている場合のみ有効で、無ければ素通しする。
"""

from __future__ import annotations

import math
import statistics
from pathlib import Path

from ..domain import OcrItem


def estimate_skew_angle(items: list[OcrItem]) -> float:
    """OCR項目の上辺の傾きから、ページ全体の傾き角（度）を推定する。

    各項目の左上→右上のベクトルの角度の中央値を取る。
    座標が無い、または項目が少ない場合は 0 を返す。
    """
    angles: list[float] = []
    for item in items:
        if len(item.box) < 2:
            continue
        (x0, y0), (x1, y1) = item.box[0], item.box[1]
        if x1 - x0 < 20:  # 短い項目は角度が不安定
            continue
        angles.append(math.degrees(math.atan2(y1 - y0, x1 - x0)))
    if len(angles) < 3:
        return 0.0
    return statistics.median(angles)


def deskew_image(image_path: Path, angle_degrees: float, out_path: Path) -> Path:
    """画像を傾きと逆向きに回転して保存する。PIL必須（任意依存）。

    角度が小さい（0.3度未満）場合は補正せず元のパスを返す。
    """
    if abs(angle_degrees) < 0.3:
        return image_path
    from PIL import Image

    with Image.open(image_path) as image:
        # PILのrotateは反時計回りが正。傾き角の符号を反転して戻す
        rotated = image.rotate(
            angle_degrees,
            resample=Image.Resampling.BICUBIC,
            expand=True,
            fillcolor="white",
        )
        rotated.save(out_path)
    return out_path
