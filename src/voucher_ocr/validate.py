"""抽出結果の検算。

スクリプトで確かめられる整合性だけをここで判定し、
問題があれば「要確認」の理由として返す。判定そのものはしない。
"""

from __future__ import annotations

from typing import Any


def validate_fields(
    fields: dict[str, Any], tax_rates: tuple[float, ...] = (0.10, 0.08)
) -> list[str]:
    """必須項目と税額の整合性をチェックし、要確認理由のリストを返す。

    空リストなら問題なし。
    """
    reasons: list[str] = []
    total = fields.get("合計金額")
    tax = fields.get("消費税額")

    if total is None:
        reasons.append("合計金額が取れていない")
    if total and tax:
        # 税込合計に対する税額が、いずれかの税率と整合するか
        ok = any(
            abs(total - round((total - tax) * (1 + rate))) <= 2
            for rate in tax_rates
        )
        if not ok:
            reasons.append(f"税額検算が合わない（合計 {total} / 税額 {tax}）")
    if not fields.get("取引日"):
        reasons.append("取引日が取れていない")
    return reasons
