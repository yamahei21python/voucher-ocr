"""会社テンプレートのデータ型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

@dataclass
class FieldSpec:
    """テンプレートにおける1項目の抽出指定。

    教え方は大きく分けて次の通り（``parser`` で明示もできる）:
      - ラベル方式: ``label`` の右/下にある値を取る
      - 領域方式: ``region``（相対座標 [left, top, right, bottom]）の中の文字を取る
      - regex方式: OCR全文に正規表現を当てる（``regex`` は複数パターン可。
        レイアウト変更に備えた代替パターンで、先に当たったものを使う）
      - static方式: 固定値（``static_value``）をそのまま返す
      - lines方式: 明細表の区間を切り、行ごとに名前付きキャプチャで dict 化する
    ``page`` は見るページの指定。"any" / "first" / "last" / 役割名（例: "請求書"）。

    ``type`` は値の型変換（"int" / "float" / "date" / "str"）。
    ``group`` は regex が複数マッチしたときの集約
    （"first" / "last" / "sum" / "min" / "max" / "join"）。
    ``replace`` は抽出値への置換ペアのリスト（正規表現置換）。
    """

    name: str
    label: str | None = None
    region: list[float] | None = None
    direction: str = "right"
    page: str = "any"
    sample_crop: str | None = None
    sample_text: str = ""
    # regex / static / lines 方式
    parser: str | None = None
    regex: list[str] = field(default_factory=list)
    type: str | None = None
    group: str | None = None
    replace: list[list[str]] = field(default_factory=list)
    static_value: Any = None
    lines: dict[str, Any] | list[dict[str, Any]] | None = None

    def __post_init__(self) -> None:
        """抽出方式を確定させる（明示が無ければ指定内容から決める）。"""
        if not self.parser:
            if self.lines:
                self.parser = "lines"
            elif self.regex:
                self.parser = "regex"
            elif self.static_value is not None:
                self.parser = "static"
            elif self.region:
                self.parser = "region"
            else:
                self.parser = "label"

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"name": self.name, "parser": self.parser}
        if self.label:
            data["label"] = self.label
            data["direction"] = self.direction
        if self.region:
            data["region"] = self.region
        if self.regex:
            data["regex"] = self.regex
        if self.type:
            data["type"] = self.type
        if self.group:
            data["group"] = self.group
        if self.replace:
            data["replace"] = self.replace
        if self.static_value is not None:
            data["static"] = self.static_value
        if self.lines:
            data["lines"] = self.lines
        if self.page != "any":
            data["page"] = self.page
        if self.sample_crop:
            data["sample_crop"] = self.sample_crop
        if self.sample_text:
            data["sample_text"] = self.sample_text
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FieldSpec":
        regex = data.get("regex") or []
        if isinstance(regex, str):
            regex = [regex]
        return cls(
            name=data["name"],
            label=data.get("label"),
            region=data.get("region"),
            direction=data.get("direction", "right"),
            page=data.get("page", "any"),
            sample_crop=data.get("sample_crop"),
            sample_text=data.get("sample_text", ""),
            parser=data.get("parser"),
            regex=list(regex),
            type=data.get("type"),
            group=data.get("group"),
            replace=[list(pair) for pair in data.get("replace", [])],
            static_value=data.get("static"),
            lines=data.get("lines"),
        )


@dataclass
class TemplateOptions:
    """テンプレート全体に効く抽出オプション。

    - ``currency``: 金額の通貨コード（既定 "JPY"）。金額変換時に
      通貨記号・コードを取り除く材料にする
    - ``date_formats``: 日付として読む明示フォーマット（strptime 形式）。
      指定があれば汎用の日付推測より優先する
    - ``remove_whitespace``: マッチ前に空白（半角・全角・タブ）を取り除く。
      OCRが文字間に空白を入れる様式で効く。改行は行構造のため残す
    - ``replace``: マッチ前のテキスト全体への置換ペア（正規表現置換）。
      OCRの誤読癖（例: ¥ を \\ と読む）を吸収する用途
    """

    currency: str = "JPY"
    date_formats: list[str] = field(default_factory=list)
    remove_whitespace: bool = False
    replace: list[list[str]] = field(default_factory=list)

    @property
    def is_default(self) -> bool:
        return self == TemplateOptions()

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if self.currency != "JPY":
            data["currency"] = self.currency
        if self.date_formats:
            data["date_formats"] = self.date_formats
        if self.remove_whitespace:
            data["remove_whitespace"] = True
        if self.replace:
            data["replace"] = self.replace
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TemplateOptions":
        data = data or {}
        return cls(
            currency=data.get("currency", "JPY"),
            date_formats=list(data.get("date_formats", [])),
            remove_whitespace=bool(data.get("remove_whitespace", False)),
            replace=[list(pair) for pair in data.get("replace", [])],
        )


@dataclass
class Template:
    """会社ごとの抽出テンプレート。

    抽出指定に加え、仕訳案のための既定値（勘定科目・税区分・摘要）を持つ。
    会社ごとに科目が決まる運用を想定し、未設定の場合は仕訳案に
    「要確認」として残る（自動で科目を決め打ちしない）。
    """

    vendor: str
    total_label: str = "合計金額"
    tax_label: str = "消費税"
    date_label: str = "発行日"
    fields: list[FieldSpec] = field(default_factory=list)
    # 仕訳案の既定値
    debit_account: str = ""  # 借方科目（例: 通信費、水道光熱費）
    credit_account: str = ""  # 貸方科目（例: 未払金、現金、普通預金）
    tax_category: str = ""  # 税区分（例: 課税仕入10%、課税仕入8%）
    summary_template: str = ""  # 摘要の雛形。{vendor} 等を差し込める
    # 必須項目。空なら既定の必須チェック（合計金額・取引日）を使う
    required_fields: list[str] = field(default_factory=list)
    options: TemplateOptions = field(default_factory=TemplateOptions)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "schema_version": 1,
            "vendor": self.vendor,
            "total_label": self.total_label,
            "tax_label": self.tax_label,
            "date_label": self.date_label,
            "fields": [spec.to_dict() for spec in self.fields],
        }
        accounting = {
            key: value
            for key, value in {
                "debit_account": self.debit_account,
                "credit_account": self.credit_account,
                "tax_category": self.tax_category,
                "summary_template": self.summary_template,
            }.items()
            if value
        }
        if accounting:
            data["accounting"] = accounting
        if self.required_fields:
            data["required_fields"] = self.required_fields
        if not self.options.is_default:
            data["options"] = self.options.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Template":
        specs = [
            FieldSpec.from_dict(item)
            for item in data.get("fields", [])
            if isinstance(item, dict) and item.get("name")
        ]
        accounting = data.get("accounting") or {}
        return cls(
            vendor=data.get("vendor", ""),
            total_label=data.get("total_label", "合計金額"),
            tax_label=data.get("tax_label", "消費税"),
            date_label=data.get("date_label", "発行日"),
            fields=specs,
            debit_account=accounting.get("debit_account", ""),
            credit_account=accounting.get("credit_account", ""),
            tax_category=accounting.get("tax_category", ""),
            summary_template=accounting.get("summary_template", ""),
            required_fields=list(data.get("required_fields", [])),
            options=TemplateOptions.from_dict(data.get("options")),
        )


