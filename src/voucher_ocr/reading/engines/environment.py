"""実行環境（GPU・ONNX Runtimeプロバイダ）の判定。

会社PC（Windows）での導入パッケージの目安（排他なので1つだけ入れる）:
  CPUのみ       : pip install rapidocr onnxruntime
  Intel/AMD内蔵 : pip install rapidocr onnxruntime-directml
  NVIDIA搭載    : pip install rapidocr onnxruntime-gpu
"""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
from dataclasses import dataclass, field


@dataclass
class Environment:
    os_name: str
    gpus: list[str] = field(default_factory=list)
    vendor: str = "none"  # nvidia / intel / amd / apple / unknown / none
    providers: list[str] = field(default_factory=list)
    selected_route: str = "cpu"  # cuda / directml / coreml / openvino / cpu

    @property
    def install_hint(self) -> str:
        return {
            "nvidia": "pip install rapidocr onnxruntime-gpu",
            "intel": "pip install rapidocr onnxruntime-directml",
            "amd": "pip install rapidocr onnxruntime-directml",
            "apple": "pip install rapidocr onnxruntime",
        }.get(self.vendor, "pip install rapidocr onnxruntime")

    def to_dict(self) -> dict:
        return {
            "os": self.os_name,
            "gpus": self.gpus,
            "vendor": self.vendor,
            "onnxruntime_providers": self.providers,
            "selected_route": self.selected_route,
            "install_hint": self.install_hint,
        }


def _run(cmd: list[str], timeout: int = 20) -> str:
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
        return result.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def detect_gpus() -> list[str]:
    """GPU名のリストを返す。取得できなければ空リスト。"""
    system = platform.system()
    names: list[str] = []
    if system == "Windows":
        out = _run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_VideoController | "
                "Select-Object -ExpandProperty Name",
            ]
        )
        names = [line.strip() for line in out.splitlines() if line.strip()]
        if not names and shutil.which("wmic"):
            out = _run(["wmic", "path", "win32_VideoController", "get", "name"])
            names = [
                line.strip()
                for line in out.splitlines()
                if line.strip() and line.strip().lower() != "name"
            ]
    elif system == "Linux":
        if shutil.which("lspci"):
            out = _run(["lspci"])
            names = [
                line.split(":", 2)[-1].strip()
                for line in out.splitlines()
                if re.search(r"VGA|3D controller|Display controller", line)
            ]
        if shutil.which("nvidia-smi"):
            out = _run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"])
            names += [line.strip() for line in out.splitlines() if line.strip()]
    elif system == "Darwin":
        out = _run(["system_profiler", "SPDisplaysDataType"])
        names = [
            line.split(":", 1)[1].strip()
            for line in out.splitlines()
            if "Chipset Model" in line
        ]
    # 重複除去（順序維持）
    seen: set[str] = set()
    unique: list[str] = []
    for name in names:
        if name not in seen:
            seen.add(name)
            unique.append(name)
    return unique


def classify_vendor(gpu_names: list[str]) -> str:
    text = " ".join(gpu_names).lower()
    if any(k in text for k in ("nvidia", "geforce", "quadro", "rtx")):
        return "nvidia"
    if any(k in text for k in ("intel", "iris", "uhd graphics", "arc")):
        return "intel"
    if "amd" in text or "radeon" in text:
        return "amd"
    if "apple" in text:
        return "apple"
    return "unknown" if gpu_names else "none"


def _select_route(providers: list[str]) -> str:
    if "CUDAExecutionProvider" in providers:
        return "cuda"
    if "DmlExecutionProvider" in providers:
        return "directml"
    if "CoreMLExecutionProvider" in providers:
        return "coreml"
    if "OpenVINOExecutionProvider" in providers:
        return "openvino"
    return "cpu"


def detect_environment() -> Environment:
    gpus = detect_gpus()
    try:
        import onnxruntime as ort

        providers = list(ort.get_available_providers())
    except Exception:  # noqa: BLE001 任意依存の初期化失敗はCPU経路に落とす
        providers = []
    return Environment(
        os_name=platform.system(),
        gpus=gpus,
        vendor=classify_vendor(gpus),
        providers=providers,
        selected_route=_select_route(providers),
    )
