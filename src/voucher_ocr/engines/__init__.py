"""OCRエンジン群。

エンジンは ``OcrEngine`` プロトコルで抽象化されており、
RapidOCR / NDLOCR-Lite 以外のエンジンも同じ形で差し替えられる。
"""

from .base import OcrEngine, items_to_text
from .ensemble import EnsembleChecker, extract_numbers
from .environment import Environment, classify_vendor, detect_environment, detect_gpus
from .ndlocr import NdlocrEngine
from .rapidocr_engine import RapidOcrEngine

__all__ = [
    "OcrEngine",
    "items_to_text",
    "EnsembleChecker",
    "extract_numbers",
    "Environment",
    "classify_vendor",
    "detect_environment",
    "detect_gpus",
    "NdlocrEngine",
    "RapidOcrEngine",
]
