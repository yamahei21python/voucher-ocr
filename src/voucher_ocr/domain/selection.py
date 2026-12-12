"""除外判定の入口を1箇所に集約する選択ポリシー。

粒度の違う2つの判定を型で分ける:
  - ページ役割（PageRole）: ページ単位。表紙は抽出・提案の対象外
  - レイアウト領域（RegionKind）: 項目単位。ヘッダー/フッターは
    提案候補の材料からだけ外す。確定抽出では除外しない（枠が正本）

「どの目的で、どのページ・項目を見るか」は Purpose で明示し、
判定はこのモジュールの関数だけが行う。各所に if を散らさない。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .document import OcrItem, Page, PageRole, RegionKind


class Purpose(str, Enum):
    """ページ・項目を選ぶ目的。除外の効き方が目的で決まる。"""

    EXTRACTION = "抽出"      # テンプレートによる確定抽出（正本）
    PROPOSAL = "提案"        # テンプレート案の材料集め（推定）
    ROUTING = "会社判定"     # 会社判定の材料
    DISPLAY = "表示"         # 人間への表示


@dataclass(frozen=True)
class PageSelector:
    """見るページの指定。テンプレート項目の page 文字列から作る。"""

    kind: str = "any"  # "any" / "first" / "last" / "role"
    role: PageRole | None = None

    @classmethod
    def parse(cls, value: str | None) -> "PageSelector":
        if not value or value == "any":
            return cls("any")
        if value in ("first", "last"):
            return cls(value)
        for role in PageRole:
            if role.value == value:
                return cls("role", role)
        return cls("any")

    @property
    def explicit(self) -> bool:
        """明示指定か。明示なら表紙でも見る。"""
        return self.kind != "any"


def page_visible(
    page: Page,
    index: int,
    page_count: int,
    selector: PageSelector,
    purpose: Purpose,
) -> bool:
    """このページをこの目的で見てよいか。除外判定の唯一の入口（ページ単位）。"""
    if selector.kind == "first":
        return index == 0
    if selector.kind == "last":
        return index == page_count - 1
    if selector.kind == "role":
        return page.role is selector.role
    # any: 表紙は抽出・提案の既定対象外（表紙の数字を拾わないため）。
    # 会社判定と表示では表紙も材料になる。
    if purpose in (Purpose.EXTRACTION, Purpose.PROPOSAL):
        return not (page.role is PageRole.COVER and page_count > 1)
    return True


def select_pages(
    pages: list[Page],
    selector: PageSelector,
    purpose: Purpose,
) -> list[Page]:
    return [
        page
        for index, page in enumerate(pages)
        if page_visible(page, index, len(pages), selector, purpose)
    ]


def item_visible(item: OcrItem, purpose: Purpose) -> bool:
    """この項目をこの目的の材料にしてよいか。除外判定の唯一の入口（項目単位）。

    ヘッダー/フッター推定で外すのは提案の材料だけ。確定抽出では
    レイアウト推定に依存しないため、常に見える。
    """
    if purpose is Purpose.PROPOSAL:
        return item.layout not in (RegionKind.HEADER, RegionKind.FOOTER)
    return True


def visible_items(page: Page, purpose: Purpose) -> list[OcrItem]:
    return [item for item in page.items if item_visible(item, purpose)]
