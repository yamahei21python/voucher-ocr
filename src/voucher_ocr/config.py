"""設定。dataclass で一元管理し、各部品へ注入する。"""

from __future__ import annotations

from dataclasses import dataclass, field
from os import environ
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

    def __post_init__(self) -> None:
        """設定値の妥当性を入口で検証する（誤設定を後段で踏まない）。"""
        if self.ocr_model not in ("medium", "small"):
            raise ValueError(f"ocr_model が不正です: {self.ocr_model}")
        if self.ocr_profile not in ("auto", "cpu", "gpu"):
            raise ValueError(f"ocr_profile が不正です: {self.ocr_profile}")
        if self.proposer not in ("rule", "llm"):
            raise ValueError(f"proposer が不正です: {self.proposer}")
        if not 72 <= self.pdf_dpi <= 600:
            raise ValueError(f"pdf_dpi は72〜600で指定してください: {self.pdf_dpi}")
        for name in ("route_threshold", "route_margin"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} は0〜1で指定してください: {value}")
        if not self.tax_rates or any(not 0.0 <= r < 1.0 for r in self.tax_rates):
            raise ValueError(f"tax_rates が不正です: {self.tax_rates}")
        self.data_dir = Path(self.data_dir)

    @classmethod
    def from_env(cls, data_dir: Path | str | None = None) -> Settings:
        """環境変数 VOUCHER_OCR_DATA_DIR を既定値として読む。

        引数で明示された data_dir が優先。外部送信に関わる設定は
        環境変数では変えられない（既定で外部送信しない原則を守る）。
        """
        if data_dir is not None:
            return cls(data_dir=Path(data_dir))
        env_dir = environ.get("VOUCHER_OCR_DATA_DIR")
        return cls(data_dir=Path(env_dir)) if env_dir else cls()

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
