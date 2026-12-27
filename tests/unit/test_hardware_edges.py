from __future__ import annotations

import subprocess
import sys
import types

from toonforge.env import hardware as module
from toonforge.env.hardware import (
    EnvironmentDetector,
    _internet_check,
    _nvidia_gpus,
    _torch_gpus,
    detect_hardware,
)


def test_nvidia_smi_success_and_failures(monkeypatch) -> None:
    monkeypatch.setattr(module.shutil, "which", lambda _: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: types.SimpleNamespace(
            returncode=0, stdout="T4, 16384\nA100, 40960\n"
        ),
    )
    assert [gpu.vram_gb for gpu in _nvidia_gpus()] == [16, 40]
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: types.SimpleNamespace(returncode=1, stdout=""),
    )
    assert _nvidia_gpus() == []

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("nvidia-smi", 3)

    monkeypatch.setattr(module.subprocess, "run", timeout)
    assert _nvidia_gpus() == []
    monkeypatch.setattr(module.shutil, "which", lambda _: None)
    assert _nvidia_gpus() == []


def test_torch_lazy_success_and_unavailable(monkeypatch) -> None:
    fake = types.SimpleNamespace()
    fake.cuda = types.SimpleNamespace(
        is_available=lambda: True,
        device_count=lambda: 1,
        get_device_name=lambda index: "Fake GPU",
        get_device_properties=lambda index: types.SimpleNamespace(total_memory=16 * 1024**3),
    )
    monkeypatch.setitem(sys.modules, "torch", fake)
    assert _torch_gpus()[0].vram_gb == 16
    fake.cuda.is_available = lambda: False
    assert _torch_gpus() == []


def test_internet_and_detector_fallbacks(monkeypatch, tmp_path) -> None:
    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: Response())
    assert _internet_check()
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("offline"))
    )
    assert not _internet_check()
    monkeypatch.setattr(module, "_torch_gpus", lambda: [])
    monkeypatch.setattr(module, "_nvidia_gpus", lambda: [])
    monkeypatch.setattr(
        module, "find_ffmpeg", lambda: (_ for _ in ()).throw(RuntimeError("missing"))
    )
    monkeypatch.setattr(
        module.shutil, "disk_usage", lambda _: (_ for _ in ()).throw(OSError("no disk"))
    )
    # The fallback also uses disk_usage; use a working path for this detector.
    monkeypatch.setattr(
        module.shutil, "disk_usage", lambda _: types.SimpleNamespace(free=10 * 1024**3)
    )
    hardware = EnvironmentDetector(
        environ={"KAGGLE_KERNEL_RUN_TYPE": "interactive"}, internet_probe=lambda: True
    ).detect()
    assert hardware.environment == "kaggle" and hardware.ffmpeg is None
    assert detect_hardware(check_internet=False).internet is False
