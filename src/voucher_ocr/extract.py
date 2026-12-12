"""テンプレート抽出と汎用抽出。

OCR自体はページ全体を一度読む。テンプレートは「読んだ結果の
どこを、どの項目として採用するか」を教えるもの。

抽出方式はレジストリで拡張できる。新しい方式を足す場合は
``Extractor`` プロトコルを満たすクラスを書き、
``register_extractor("方式名", ...)`` で登録すればよい。
FieldSpec.kind がそのキーになる。
"""

from __future__ import annotations

import inspect
import re
from datetime import datetime
from typing import Any, Protocol

from .models import (
    FieldSpec,
    OcrItem,
    Page,
    PageRole,
    PageSize,
    Template,
    TemplateOptions,
)

# ---------------------------------------------------------------------------
# ページ役割判定
# ---------------------------------------------------------------------------

PAGE_ROLE_KEYWORDS: list[tuple[PageRole, list[str]]] = [
    (PageRole.COVER, ["表紙", "送付状", "ご案内"]),
    (PageRole.INVOICE, ["請求書", "ご請求金額", "請求金額"]),
    (PageRole.DETAIL, ["明細", "内訳"]),
    (PageRole.RECEIPT, ["領収書"]),
]


def classify_page(text: str) -> PageRole:
    """ページの役割をキーワードで判定する。"""
    for role, keywords in PAGE_ROLE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return role
    return PageRole.UNKNOWN


# ---------------------------------------------------------------------------
# 抽出方式（拡張可能）
# ---------------------------------------------------------------------------


class Extractor(Protocol):
    """1項目分の抽出方式。値が取れなければ None を返す。

    ``options`` はテンプレート全体の抽出オプション。
    旧来の3引数シグネチャのカスタム方式も登録できる
    （呼び出し側が引数の数を見て振り分ける）。
    """

    def extract(
        self,
        items: list[OcrItem],
        spec: FieldSpec,
        page_size: PageSize,
        options: TemplateOptions | None = None,
    ) -> Any:
        ...


class LabelExtractor:
    """ラベル方式: ラベルの右（または下）にある値を取る。

    レイアウトが多少ずれても効く。まずはこれが基本。
    """

    def extract(
        self,
        items: list[OcrItem],
        spec: FieldSpec,
        page_size: PageSize,
        options: TemplateOptions | None = None,
    ) -> str | None:
        label = spec.label or spec.field
        for item in items:
            if label not in item.text:
                continue
            # ラベルと同じ行に値が含まれていればそれを優先
            rest = item.text.split(label, 1)[1]
            if re.search(r"[\d,]+", rest) and any(ch.isdigit() for ch in rest):
                return rest.strip()
            lx0, ly0, lx1, ly1 = item.bbox
            best: tuple[float, str] | None = None
            for other in items:
                if other is item:
                    continue
                cx, cy = other.center
                if spec.direction == "right" and cx > lx1 and ly0 - 10 <= cy <= ly1 + 10:
                    candidate = (cx - lx1, other.text)
                elif spec.direction == "below" and cy > ly1 and lx0 - 10 <= cx <= lx1 + 200:
                    candidate = (cy - ly1, other.text)
                else:
                    continue
                if best is None or candidate[0] < best[0]:
                    best = candidate
            return best[1] if best else None
        return None


class RegionExtractor:
    """領域方式: 相対座標の枠の中の文字を取る。

    様式が固定の会社で強い。スキャンのずれに弱いので枠は広めに。
    """

    def extract(
        self,
        items: list[OcrItem],
        spec: FieldSpec,
        page_size: PageSize,
        options: TemplateOptions | None = None,
    ) -> str | None:
        if not spec.region:
            return None
        width, height = page_size
        rx0 = spec.region[0] * width
        ry0 = spec.region[1] * height
        rx1 = spec.region[2] * width
        ry1 = spec.region[3] * height
        hits: list[tuple[float, float, str]] = []
        for item in items:
            cx, cy = item.center
            if rx0 <= cx <= rx1 and ry0 <= cy <= ry1:
                hits.append((cy, cx, item.text))
        hits.sort()
        return " ".join(text for _, _, text in hits) or None



# ---------------------------------------------------------------------------
# 値の整形・型変換
# ---------------------------------------------------------------------------

_CURRENCY_SYMBOLS = "¥\\$€£円"
_DEFAULT_DATE_FORMATS = [
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y年%m月%d日",
    "%Y.%m.%d",
]


def apply_replace(text: str, pairs: list[list[str]]) -> str:
    """置換ペア [パターン, 置換後] を順に正規表現置換する。"""
    for pair in pairs:
        if len(pair) == 2:
            text = re.sub(pair[0], pair[1], text)
    return text


def preprocess_text(text: str, options: TemplateOptions | None) -> str:
    """マッチ前のテキスト整形（options.replace / remove_whitespace）。"""
    if options is None:
        return text
    text = apply_replace(text, options.replace)
    if options.remove_whitespace:
        # 改行は行構造（lines方式の区間切り）のため残す
        text = re.sub(r"[ \t\u3000]+", "", text)
    return text


def convert_value(
    value: Any, type_name: str | None, options: TemplateOptions | None = None
) -> Any:
    """抽出値を指定型に変換する。変換できなければ元の値を返す。

    - int / float: 通貨記号・カンマ・空白を取り除いて数値化
    - date: options.date_formats（なければ既定候補）で読み、ISO形式文字列にする
    - str: 文字列化して前後空白を除去
    """
    if value is None or type_name is None:
        return value
    if type_name == "str":
        return str(value).strip()
    if type_name in ("int", "float"):
        if isinstance(value, (int, float)):
            return int(value) if type_name == "int" else float(value)
        cleaned = re.sub(
            r"[\s,，%s]" % re.escape(_CURRENCY_SYMBOLS), "", str(value)
        )
        if options and options.currency:
            cleaned = cleaned.replace(options.currency, "")
        match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
        if not match:
            return value
        number = float(match.group(0))
        return int(number) if type_name == "int" else number
    if type_name == "date":
        text = str(value).strip()
        formats = list(options.date_formats) if options else []
        for fmt in formats + _DEFAULT_DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        match = re.search(r"(\d{4})[/年.-](\d{1,2})[/月.-](\d{1,2})", text)
        if match:
            return "%s-%02d-%02d" % (
                match.group(1),
                int(match.group(2)),
                int(match.group(3)),
            )
        return value
    return value


def _full_text(items: list[OcrItem], options: TemplateOptions | None) -> str:
    """OCR項目を結合した全文（regex / lines 方式の対象）。"""
    return preprocess_text("\n".join(item.text for item in items), options)


class RegexExtractor:
    """regex方式: OCR全文に正規表現を当てる。

    ``spec.regex`` は複数パターン可で、レイアウト変更に備えた代替として
    先にマッチしたパターンを使う。キャプチャグループがあれば第1グループ、
    なければマッチ全体を値とする。複数マッチ時は ``spec.group`` で集約し、
    ``spec.replace`` で整形してから ``spec.type`` で型変換する。
    """

    def extract(
        self,
        items: list[OcrItem],
        spec: FieldSpec,
        page_size: PageSize,
        options: TemplateOptions | None = None,
    ) -> Any:
        text = _full_text(items, options)
        for pattern in spec.regex:
            values = [
                match.group(1) if match.groups() else match.group(0)
                for match in re.finditer(pattern, text, re.MULTILINE)
            ]
            if not values:
                continue
            values = [apply_replace(v, spec.replace) for v in values]
            return self._aggregate(values, spec, options)
        return None

    @staticmethod
    def _aggregate(
        values: list[str], spec: FieldSpec, options: TemplateOptions | None
    ) -> Any:
        group = spec.group or "first"
        if group == "last":
            return convert_value(values[-1], spec.type, options)
        if group == "join":
            return convert_value(" ".join(values), spec.type, options)
        if group in ("sum", "min", "max"):
            numbers = [
                convert_value(v, spec.type or "float", options) for v in values
            ]
            numbers = [n for n in numbers if isinstance(n, (int, float))]
            if not numbers:
                return None
            result = {"sum": sum, "min": min, "max": max}[group](numbers)
            if spec.type == "int" or all(
                isinstance(n, int) for n in numbers
            ):
                return int(result)
            return result
        return convert_value(values[0], spec.type, options)


class StaticExtractor:
    """static方式: 会社ごとに常に同じ固定値を返す。"""

    def extract(
        self,
        items: list[OcrItem],
        spec: FieldSpec,
        page_size: PageSize,
        options: TemplateOptions | None = None,
    ) -> Any:
        return convert_value(spec.static_value, spec.type, options)


class LinesExtractor:
    """lines方式: 明細・税率内訳表の行抽出。

    ``spec.lines`` はルール dict（またはそのリスト）:
      - ``start`` / ``end``: 区間を切る正規表現（省略可）
      - ``line``: 1行分の正規表現。名前付きキャプチャが列名になる
      - ``types``: 列名 -> 型名 の対応（省略可）
    戻り値は行 dict のリスト。複数ルールは結果を連結する。
    """

    def extract(
        self,
        items: list[OcrItem],
        spec: FieldSpec,
        page_size: PageSize,
        options: TemplateOptions | None = None,
    ) -> list[dict[str, Any]] | None:
        text = _full_text(items, options)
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
                section = section[match.end():]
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


_EXTRACTORS: dict[str, Extractor] = {
    "label": LabelExtractor(),
    "region": RegionExtractor(),
    "regex": RegexExtractor(),
    "static": StaticExtractor(),
    "lines": LinesExtractor(),
}


def register_extractor(kind: str, extractor: Extractor) -> None:
    """抽出方式を登録する（既存の方式名は上書き）。"""
    _EXTRACTORS[kind] = extractor


def get_extractor(kind: str) -> Extractor:
    return _EXTRACTORS[kind]


# ---------------------------------------------------------------------------
# テンプレート適用（複数ページ対応）
# ---------------------------------------------------------------------------


def _page_selected(spec: FieldSpec, index: int, page: Page, page_count: int) -> bool:
    selector = spec.page
    if selector == "first":
        return index == 0
    if selector == "last":
        return index == page_count - 1
    if selector != "any":
        return page.role.value == selector
    # "any" のとき、表紙ページは既定で抽出対象から外す
    # （表紙の数字を拾わないため。page="表紙" と明示した場合のみ見る）
    return not (page.role is PageRole.COVER and page_count > 1)


def _call_extractor(
    extractor: Extractor,
    page: Page,
    spec: FieldSpec,
    options: TemplateOptions,
) -> Any:
    """options 対応の方式には渡し、旧来の3引数方式には渡さない。"""
    params = inspect.signature(extractor.extract).parameters
    if "options" in params or len(params) >= 4:
        return extractor.extract(page.items, spec, page.size, options)
    return extractor.extract(page.items, spec, page.size)  # type: ignore[call-arg]


def _coerce_template_value(
    value: Any, spec: FieldSpec, options: TemplateOptions
) -> Any:
    """抽出値の最終整形。

    型指定があればそれに従い、なければ金額らしい文字列だけ int 化する
    （日付文字列などを数字に潰さないため）。
    """
    if isinstance(value, str):
        value = apply_replace(value, spec.replace) if spec.kind in (
            "label",
            "region",
        ) else value
        if spec.type:
            return convert_value(value, spec.type, options)
        if "¥" in value or "\\" in value or re.fullmatch(
            r"[\d,]+\s*円?", value.strip()
        ):
            amount = parse_amount(value)
            if amount is not None:
                return amount
    return value


def extract_template_fields(
    pages: list[Page], template: Template
) -> dict[str, Any]:
    """テンプレートの各項目を、指定ページから抽出する。

    同じ項目が複数ページで取れたら先に取れた値を優先する。
    static方式はページに依存しないため、ページが無くても値を返す。
    """
    merged: dict[str, Any] = {}
    for spec in template.fields:
        extractor = get_extractor(spec.kind)
        if spec.kind == "static":
            value = _call_extractor(
                extractor, Page(index=0), spec, template.options
            )
            if value is not None and value != "":
                merged[spec.field] = value
            continue
        for index, page in enumerate(pages):
            if not _page_selected(spec, index, page, len(pages)):
                continue
            value = _call_extractor(extractor, page, spec, template.options)
            if value is not None and value != "" and value != []:
                merged[spec.field] = _coerce_template_value(
                    value, spec, template.options
                )
                break
    return merged


# ---------------------------------------------------------------------------
# 汎用抽出（テンプレートが無い／足りない場合のフォールバック）
# ---------------------------------------------------------------------------


def parse_amount(value: Any) -> int | None:
    """文字列から最初の金額らしい数字を取り出す。"""
    if value is None:
        return None
    match = re.search(r"[\d,]+", str(value))
    return int(match.group(0).replace(",", "")) if match else None


def extract_generic_fields(text: str, template: Template) -> dict[str, Any]:
    """OCRテキスト全体から、ラベル近傍の正規表現で基本項目を取る。"""
    fields: dict[str, Any] = {}
    text = preprocess_text(text, template.options)

    # 明示の日付フォーマットがあれば優先する
    for fmt in template.options.date_formats:
        pattern = re.escape(fmt)
        for token, group in [
            ("%Y", r"(\d{4})"),
            ("%m", r"(\d{1,2})"),
            ("%d", r"(\d{1,2})"),
        ]:
            pattern = pattern.replace(re.escape(token), group)
        match = re.search(pattern, text)
        if match:
            try:
                fields["取引日"] = datetime.strptime(
                    match.group(0), fmt
                ).strftime("%Y-%m-%d")
            except ValueError:
                pass
            break

    match = re.search(r"(\d{4})[/年](\d{1,2})[/月](\d{1,2})", text)
    if match and "取引日" not in fields:
        fields["取引日"] = "%s-%02d-%02d" % (
            match.group(1),
            int(match.group(2)),
            int(match.group(3)),
        )

    for key, label in [
        ("合計金額", template.total_label),
        ("消費税額", template.tax_label),
    ]:
        match = re.search(
            re.escape(label) + r"[^0-9¥\\]{0,10}[¥\\]?\s*([\d,]+)", text
        )
        if match:
            fields[key] = int(match.group(1).replace(",", ""))

    if "合計金額" not in fields:
        amounts = [
            int(a.replace(",", ""))
            for a in re.findall(r"[¥\\]\s*([\d,]+)", text)
        ]
        if amounts:
            fields["合計金額"] = max(amounts)

    match = re.search(r"T\d{13}", text)
    if match:
        fields["登録番号"] = match.group(0)

    return fields
