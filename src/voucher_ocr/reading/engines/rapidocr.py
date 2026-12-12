"""RapidOCR（PP-OCRv6 日本語）エンジン。

- CPU / DirectML（Intel・AMD内蔵GPU）/ CUDA（NVIDIA）/ CoreML を自動判定
- profile="auto" では利用可能な経路を初回に実測し、一番速い経路を選ぶ。
  同じモデルで比べるので、速度のために精度は落とさない。
  実測結果は環境の指紋と一緒にキャッシュされ、GPUやドライバが
  変われば自動で再実測する。
- GPU初期化に失敗したら CPU にフォールバックする。

注意: PP-OCRv5 には日本語モデルが無い。v6 small/medium を使うこと。
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

from ...domain import OcrItem
from .base import items_to_text
from .environment import Environment, detect_environment

logger = logging.getLogger(__name__)


def _build_rapidocr(route: str, model: str) -> Any:
    from rapidocr import RapidOCR
    from rapidocr.utils.typings import LangRec, ModelType, OCRVersion

    params = {
        "Rec.lang_type": LangRec.JAPAN,
        "Rec.ocr_version": OCRVersion.PPOCRV6,
        "Rec.model_type": ModelType.MEDIUM if model == "medium" else ModelType.SMALL,
        "EngineConfig.onnxruntime.use_cuda": route == "cuda",
        "EngineConfig.onnxruntime.use_dml": route == "directml",
        "EngineConfig.onnxruntime.use_coreml": route == "coreml",
    }
    return RapidOCR(params=params)


class RapidOcrEngine:
    """RapidOCR を OcrEngine プロトコルに合わせたラッパー。"""

    name = "rapidocr"

    def __init__(
        self,
        model: str = "medium",
        profile: str = "auto",
        cache_path: Path | None = None,
        retune: bool = False,
    ) -> None:
        self.model = model
        self.profile = profile
        self.cache_path = cache_path
        self.retune = retune
        self.route: str | None = None
        self._engine: Any = None

    # -- 経路選択 ---------------------------------------------------------

    def _fingerprint(self, env: Environment) -> str:
        raw = json.dumps(
            {"gpus": env.gpus, "providers": env.providers, "model": self.model},
            sort_keys=True,
        )
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def _sample_image(self) -> Path:
        """ベンチマーク用の伝票風サンプル画像を生成してパスを返す。"""
        from PIL import Image, ImageDraw

        base = self.cache_path.parent if self.cache_path else Path(".")
        base.mkdir(parents=True, exist_ok=True)
        path = base / ".ocr_bench_sample.png"
        if path.exists():
            return path
        image = Image.new("RGB", (900, 1200), "white")
        draw = ImageDraw.Draw(image)
        lines = [
            "RECEIPT 2026-11-04",
            "Sample Store Tokyo",
            "Item A  3,300 yen",
            "Tax 300 yen",
            "Total 3,300 yen",
            "Thank you",
        ]
        y = 120
        for line in lines * 4:
            draw.text((80, y), line, fill="black")
            y += 48
        image.save(path)
        return path

    def benchmark_routes(self, repeats: int = 2) -> tuple[list[dict], list[dict]]:
        """利用可能な経路を実測し、(速い順の成功結果, 全結果) を返す。"""
        env = detect_environment()
        routes = ["cpu"]
        if env.selected_route != "cpu":
            routes.append(env.selected_route)
        sample = self._sample_image()
        results: list[dict] = []
        for route in routes:
            try:
                engine = _build_rapidocr(route, self.model)
                engine(str(sample))  # ウォームアップ（モデル読み込みを除く）
                times = []
                for _ in range(repeats):
                    start = time.time()
                    result = engine(str(sample))
                    times.append(time.time() - start)
                    if not getattr(result, "txts", None):
                        raise RuntimeError("OCR結果が空")
                results.append({"route": route, "sec_per_page": round(min(times), 3)})
            except Exception as exc:  # noqa: BLE001 経路ごとの失敗は記録して次へ
                results.append({"route": route, "error": str(exc)[:200]})
        ok = [r for r in results if "sec_per_page" in r]
        ok.sort(key=lambda r: r["sec_per_page"])
        return ok, results

    def fastest_route(self) -> tuple[str, list[dict]]:
        """最速経路を返す。初回だけ実測し、環境が同じ間はキャッシュを使う。"""
        env = detect_environment()
        fingerprint = self._fingerprint(env)
        if not self.retune and self.cache_path and self.cache_path.exists():
            try:
                cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if cache.get("fingerprint") == fingerprint and cache.get("best_route"):
                    return cache["best_route"], cache.get("benchmark", [])
            except (OSError, ValueError) as exc:
                logger.debug("経路キャッシュを読めませんでした: %s", exc)
        ok, results = self.benchmark_routes()
        best = ok[0]["route"] if ok else "cpu"
        if self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(
                json.dumps(
                    {
                        "fingerprint": fingerprint,
                        "best_route": best,
                        "benchmark": results,
                        "gpus": env.gpus,
                        "providers": env.providers,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        return best, results

    def _resolve_route(self) -> str:
        env = detect_environment()
        if self.profile == "cpu":
            return "cpu"
        if self.profile == "gpu":
            return env.selected_route
        route, _ = self.fastest_route()  # auto: 実測して最速
        return route

    def _ensure_engine(self) -> Any:
        if self._engine is None:
            route = self._resolve_route()
            try:
                self._engine = _build_rapidocr(route, self.model)
            except Exception:
                if route == "cpu":
                    raise
                route = "cpu"  # GPU初期化失敗時はCPUへ
                self._engine = _build_rapidocr(route, self.model)
            self.route = route
        return self._engine

    # -- OcrEngine プロトコル ---------------------------------------------

    def recognize(self, image_path: Path) -> list[OcrItem]:
        engine = self._ensure_engine()
        result = engine(str(image_path))
        texts = getattr(result, "txts", None)
        texts = list(texts) if texts is not None else []
        boxes = getattr(result, "boxes", None)
        boxes = list(boxes) if boxes is not None else [()] * len(texts)
        scores = getattr(result, "scores", None)
        scores = list(scores) if scores is not None else [None] * len(texts)
        items: list[OcrItem] = []
        for text, box, score in zip(texts, boxes, scores, strict=False):
            points = (
                tuple((float(p[0]), float(p[1])) for p in box)
                if box is not None
                else ()
            )
            items.append(
                OcrItem(
                    text=text,
                    box=points,
                    score=float(score) if score is not None else None,
                )
            )
        return items

    def recognize_text(self, image_path: Path) -> str:
        return items_to_text(self.recognize(image_path))
