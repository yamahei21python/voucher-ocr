"""設定。dataclass で一元管理し、各部品へ注入する。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    """ツール全体の設定。

    データ配置（data_dir 配下）:
      - registry.json           会社判定の登録簿
      - companies/<会社名>/     会社ごとのフォルダ
          inbox/    取り込んだ伝票原本
          results/  抽出結果JSON
          crops/    テンプレート枠の見本切り抜き
          template.json
      - companies/ledger.csv    全会社共通の台帳
    """

    data_dir: Path = field(default_factory=lambda: Path("."))
    ocr_model: str = "medium"  # PP-OCRv6 日本語モデル: "medium" / "small"
    ocr_profile: str = "auto"  # "auto"（実測して最速）/ "cpu" / "gpu"
    pdf_dpi: int = 200
    ensemble_default: bool = True  # 2エンジン照合を既定で有効にするか
    deskew: bool = False  # 傾き補正を読み取り最前段で行うか（座標系は補正後画像が正準）
    route_threshold: float = 0.6  # 会社判定の採用スコア下限
    route_margin: float = 0.15  # 1位と2位のスコア差の下限
    tax_rates: tuple[float, ...] = (0.10, 0.08)  # 税額検算で許容する税率
    export_format: str = "generic-csv"  # 仕訳案の出力形式（exporters レジストリ）
    export_journal: bool = True  # 処理のたびに仕訳案を追記出力するか
    proposer: str = "rule"  # テンプレート提案器: "rule"（既定）/ "llm"（要・接続注入）

    @property
    def registry_path(self) -> Path:
        return self.data_dir / "registry.json"

    @property
    def companies_dir(self) -> Path:
        return self.data_dir / "companies"

    @property
    def ledger_path(self) -> Path:
        return self.companies_dir / "ledger.csv"

    @property
    def tune_cache_path(self) -> Path:
        return self.data_dir / ".ocr_tune_cache.json"

    @property
    def index_path(self) -> Path:
        """検索インデックス（SQLite）。正本JSONから再構築可能。"""
        return self.companies_dir / "index.db"

    @property
    def journal_path(self) -> Path:
        """仕訳案（下書き）の追記先。経理ソフト取込は人間が行う。"""
        return self.companies_dir / "journal.csv"
