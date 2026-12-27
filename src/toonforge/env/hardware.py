"""Best-effort environment and hardware detection without mandatory torch."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from toonforge.core.ffmpeg import find_ffmpeg
from toonforge.core.models import HardwareProfileName


@dataclass(frozen=True)
class GPUInfo:
    "Hardware metadata contract for GPUInfo."

    name: str
    vram_gb: float
    index: int = 0


@dataclass(frozen=True)
class HardwareInfo:
    "Hardware metadata contract for HardwareInfo."

    platform: str
    environment: str = "local"
    cloud_provider: str = "local"
    cpu_count: int = 1
    ram_gb: float = 0.0
    disk_gb: float = 0.0
    gpus: tuple[GPUInfo, ...] = ()
    internet: bool = False
    ffmpeg: str | None = None
    profile: HardwareProfileName = HardwareProfileName.LITE
    colab_drive_mounted: bool = False
    kaggle_working: bool = False
    details: dict[str, str] = field(default_factory=dict)


def map_profile(ram_gb: float, gpus: list[GPUInfo] | tuple[GPUInfo, ...]) -> HardwareProfileName:
    """Map measured resources to one of the five supported profiles."""
    if len(gpus) > 1:
        return HardwareProfileName.MULTI_GPU
    if not gpus:
        return HardwareProfileName.LITE if ram_gb < 8 else HardwareProfileName.STANDARD
    vram = max(gpu.vram_gb for gpu in gpus)
    if vram <= 12:
        return HardwareProfileName.GPU_12GB
    return HardwareProfileName.GPU_16GB


def _nvidia_gpus() -> list[GPUInfo]:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return []
    try:
        result = subprocess.run(
            [executable, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if result.returncode != 0:
            return []
        gpus: list[GPUInfo] = []
        for index, line in enumerate(result.stdout.splitlines()):
            name, memory = line.rsplit(",", 1)
            gpus.append(GPUInfo(name.strip(), float(memory.strip()) / 1024, index))
        return gpus
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def _torch_gpus() -> list[GPUInfo]:
    # Import lazily: importing the CLI or detecting CPU-only machines must not
    # require torch or initialize a CUDA runtime.
    try:
        import torch  # type: ignore[import-not-found]

        if not torch.cuda.is_available():
            return []
        return [
            GPUInfo(
                torch.cuda.get_device_name(index),
                float(torch.cuda.get_device_properties(index).total_memory) / 1024**3,
                index,
            )
            for index in range(torch.cuda.device_count())
        ]
    except (ImportError, RuntimeError, OSError):
        return []


def _internet_check(timeout: float = 1.0) -> bool:
    import urllib.request

    request = urllib.request.Request("https://example.com", method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return bool(200 <= int(response.status) < 400)
    except Exception:
        return False


def _detect_environment(environ: Mapping[str, str]) -> tuple[str, str]:
    """Return a stable environment name and cloud provider label."""
    explicit = environ.get("TOONFORGE_CLOUD") or environ.get("TOONFORGE_ENVIRONMENT")
    if explicit:
        return explicit.strip().lower(), explicit.strip().lower()
    # Explicit hosted variables must win over mount probes.  In particular,
    # /content exists in Colab and must not misclassify injected Kaggle or
    # other-cloud environments during tests or bootstrap.
    if "COLAB_RELEASE_TAG" in environ or "COLAB_GPU" in environ:
        return "colab", "colab"
    if "KAGGLE_KERNEL_RUN_TYPE" in environ:
        return "kaggle", "kaggle"
    if "AWS_EXECUTION_ENV" in environ or "AWS_LAMBDA_FUNCTION_NAME" in environ:
        return "aws", "aws"
    if "AZURE_FUNCTIONS_ENVIRONMENT" in environ or "FUNCTIONS_WORKER_RUNTIME" in environ:
        return "azure", "azure"
    if "K_SERVICE" in environ or "FUNCTION_TARGET" in environ or "GAE_ENV" in environ:
        return "gcp", "gcp"
    # Filesystem probes are fallbacks for the actual runtime, not overrides
    # for an explicitly supplied environment mapping.
    if Path("/kaggle/working").exists():
        return "kaggle", "kaggle"
    if Path("/content").exists():
        return "colab", "colab"
    return "local", "local"


class EnvironmentDetector:
    """Detect local, hosted, and other-cloud environments with injectable probes."""

    def __init__(
        self,
        *,
        environ: Mapping[str, str] | None = None,
        internet_probe: Callable[[], bool] | None = None,
    ) -> None:
        self.environ = os.environ if environ is None else environ
        self.internet_probe = internet_probe or _internet_check

    def detect(self, *, check_internet: bool = True) -> HardwareInfo:
        "Perform the detect operation."
        environ = self.environ
        environment, cloud_provider = _detect_environment(environ)
        is_colab = environment == "colab"
        is_kaggle = environment == "kaggle"
        ram_gb = psutil.virtual_memory().total / 1024**3
        try:
            disk_gb = (
                shutil.disk_usage(
                    Path("/kaggle/working")
                    if is_kaggle
                    else Path("/content") if is_colab else Path.cwd()
                ).free
                / 1024**3
            )
        except OSError:
            disk_gb = shutil.disk_usage(Path.cwd()).free / 1024**3
        # Prefer torch when it is already installed, then nvidia-smi.  No torch
        # import is needed on the normal CPU-only path.
        gpus = _torch_gpus() or _nvidia_gpus()
        try:
            ffmpeg = find_ffmpeg()
        except Exception:
            ffmpeg = None
        return HardwareInfo(
            platform=platform.system(),
            environment=environment,
            cloud_provider=cloud_provider,
            cpu_count=os.cpu_count() or 1,
            ram_gb=ram_gb,
            disk_gb=disk_gb,
            gpus=tuple(gpus),
            internet=self.internet_probe() if check_internet else False,
            ffmpeg=ffmpeg,
            profile=map_profile(ram_gb, gpus),
            colab_drive_mounted=is_colab and Path("/content/drive").exists(),
            kaggle_working=is_kaggle and Path("/kaggle/working").exists(),
            details={
                "colab": str(is_colab),
                "kaggle": str(is_kaggle),
                "cloud_provider": cloud_provider,
                "torch_available": str(any(gpu.name for gpu in gpus)),
            },
        )


def detect_hardware(*, check_internet: bool = True) -> HardwareInfo:
    "Return hardware."
    return EnvironmentDetector().detect(check_internet=check_internet)
