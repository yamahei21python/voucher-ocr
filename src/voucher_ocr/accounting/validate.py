"""抽出結果の検算。

スクリプトで確かめられる整合性だけをここで判定し、
問題があれば「要確認」の理由として返す。判定そのものはしない。
"""

from __future__ import annotations

from typing import Any


# 既定の必須項目（テンプレートで required_fields を指定しない場合）
DEFAULT_REQUIRED_FIELDS = ["合計金額", "取引日"]


def validate_fields(
    fields: dict[str, Any],
    tax_rates: tuple[float, ...] = (0.10, 0.08),
    required_fields: list[str] | None = None,
) -> list[str]:
    """必須項目と税額の整合性をチェックし、要確認理由のリストを返す。

    空リストなら問題なし。``required_fields`` を指定すると
    既定の必須チェックの代わりにその項目一覧で判定する。
    """
    reasons: list[str] = []
    total = fields.get("合計金額")
    tax = fields.get("消費税額")

    for name in required_fields or DEFAULT_REQUIRED_FIELDS:
        value = fields.get(name)
        if value is None or value == "" or value == []:
            reasons.append(f"{name}が取れていない")
    if total and tax:
        # 税込合計に対する税額が、いずれかの税率と整合するか
        ok = any(
            abs(total - round((total - tax) * (1 + rate))) <= 2
            for rate in tax_rates
        )
        if not ok:
            reasons.append(f"税額検算が合わない（合計 {total} / 税額 {tax}）")
    return reasons
