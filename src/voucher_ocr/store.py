"""保存まわり: 会社フォルダ・登録簿・テンプレート・台帳・重複チェック。

ファイル配置は Settings の docstring を参照。
「教えた内容はファイルに残る」ことがこのツールの核なので、
保存形式は人間が直接読める JSON / CSV にしている。
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from .config import Settings
from .models import FieldSpec, Template, VendorEntry
from .router import DEFAULT_REGISTRY

_UNSAFE_CHARS = re.compile(r'[\\/:*?"<>|]')


def sanitize_folder_name(vendor: str) -> str:
    return _UNSAFE_CHARS.sub("_", vendor)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


class CompanyStore:
    """会社ごとのデータ配置を管理する。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    # -- 登録簿 -----------------------------------------------------------

    def load_registry(self) -> list[VendorEntry]:
        """登録簿を読む。無ければ初期登録簿を作って返す。"""
        path = self.settings.registry_path
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            return [VendorEntry.from_dict(item) for item in data]
        registry = [
            VendorEntry.from_dict(entry.to_dict()) for entry in DEFAULT_REGISTRY
        ]
        self.save_registry(registry)
        return registry

    def save_registry(self, registry: list[VendorEntry]) -> None:
        path = self.settings.registry_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                [entry.to_dict() for entry in registry],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def learn_alias(self, guessed: str, corrected: str) -> bool:
        """人間が会社名を修正したら、元の候補を別名として覚える。

        次回からは誤読表記でも同じ会社に判定できるようになる。
        学習したら True。
        """
        guessed = (guessed or "").strip()
        corrected = (corrected or "").strip()
        if not guessed or not corrected or guessed == corrected:
            return False
        registry = self.load_registry()
        for entry in registry:
            if entry.vendor == corrected:
                if guessed not in entry.aliases:
                    entry.aliases.append(guessed)
                    self.save_registry(registry)
                    return True
                return False
        return False

    # -- 会社フォルダとテンプレート ----------------------------------------

    def company_dir(self, vendor: str) -> Path:
        return self.settings.companies_dir / sanitize_folder_name(vendor)

    def ensure_company(self, vendor: str) -> Path:
        """会社フォルダとテンプレート雛形を用意し、登録簿にも追加する。"""
        folder = self.company_dir(vendor)
        (folder / "inbox").mkdir(parents=True, exist_ok=True)
        (folder / "results").mkdir(exist_ok=True)
        template_path = folder / "template.json"
        if not template_path.exists():
            self.save_template(vendor, Template(vendor=vendor))
        registry = self.load_registry()
        if not any(entry.vendor == vendor for entry in registry):
            registry.append(VendorEntry(id=vendor, vendor=vendor))
            self.save_registry(registry)
        return folder

    def load_template(self, vendor: str) -> Template:
        path = self.company_dir(vendor) / "template.json"
        if path.exists():
            return Template.from_dict(
                json.loads(path.read_text(encoding="utf-8"))
            )
        return Template(vendor=vendor)

    def save_template(self, vendor: str, template: Template) -> Path:
        folder = self.company_dir(vendor)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "template.json"
        path.write_text(
            json.dumps(template.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def save_field_template(
        self,
        vendor: str,
        field_name: str,
        region: list[float],
        image_path: Path,
        sample_text: str = "",
        page: str = "any",
    ) -> Path:
        """枠で囲んで教えた項目をテンプレートに保存する。

        見本の切り抜き画像も crops/ に残し、後から人間が
        「何を教えたか」を確認できるようにする。
        """
        folder = self.ensure_company(vendor)
        (folder / "crops").mkdir(exist_ok=True)
        crop_name: str | None = f"{field_name}.png"
        try:
            from PIL import Image

            with Image.open(image_path) as image:
                width, height = image.size
                crop = image.crop(
                    (
                        int(region[0] * width),
                        int(region[1] * height),
                        int(region[2] * width),
                        int(region[3] * height),
                    )
                )
                crop.save(folder / "crops" / crop_name)
        except Exception:
            crop_name = None

        template = self.load_template(vendor)
        template.fields = [s for s in template.fields if s.field != field_name]
        template.fields.append(
            FieldSpec(
                field=field_name,
                region=region,
                page=page,
                sample_crop=crop_name,
                sample_text=sample_text,
            )
        )
        return self.save_template(vendor, template)

    # -- 処理結果・重複・台帳 ----------------------------------------------

    def find_duplicate(self, vendor: str, digest: str) -> str | None:
        """同じ内容のファイルが処理済みなら結果ファイル名を返す。"""
        results = self.company_dir(vendor) / "results"
        if not results.exists():
            return None
        for json_path in results.glob("*.json"):
            try:
                data = json.loads(json_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if data.get("sha256") == digest:
                return json_path.name
        return None

    def store_original(self, vendor: str, source: Path) -> Path:
        """伝票原本を会社フォルダの inbox へ保存する。"""
        folder = self.ensure_company(vendor)
        dest = folder / "inbox" / source.name
        if source.resolve() != dest.resolve():
            shutil.copy2(source, dest)
        return dest

    def save_result(self, vendor: str, stem: str, result: dict[str, Any]) -> Path:
        folder = self.ensure_company(vendor)
        path = folder / "results" / f"{stem}.json"
        path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return path

    def append_ledger(
        self,
        vendor: str,
        fields: dict[str, Any],
        filename: str,
        needs_review: bool,
    ) -> Path:
        """全会社共通の台帳CSVに1行足す（経理ソフト取込の下地）。"""
        ledger = self.settings.ledger_path
        ledger.parent.mkdir(parents=True, exist_ok=True)
        is_new = not ledger.exists()
        with open(ledger, "a", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            if is_new:
                writer.writerow(
                    ["取引日", "取引先名", "合計金額", "消費税額",
                     "登録番号", "ファイル", "要確認"]
                )
            writer.writerow(
                [
                    fields.get("取引日", ""),
                    vendor,
                    fields.get("合計金額", ""),
                    fields.get("消費税額", ""),
                    fields.get("登録番号", ""),
                    filename,
                    "要確認" if needs_review else "",
                ]
            )
        return ledger
