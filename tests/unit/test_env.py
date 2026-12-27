from __future__ import annotations

from toonforge.core.models import HardwareProfileName
from toonforge.env.doctor import run_doctor
from toonforge.env.hardware import EnvironmentDetector, GPUInfo, HardwareInfo, map_profile


def test_hardware_profile_mapping() -> None:
    assert map_profile(4, []) == HardwareProfileName.LITE
    assert map_profile(16, []) == HardwareProfileName.STANDARD
    assert map_profile(16, [GPUInfo("T4", 16)]) == HardwareProfileName.GPU_16GB
    assert map_profile(16, [GPUInfo("A", 8), GPUInfo("B", 8)]) == HardwareProfileName.MULTI_GPU
    assert map_profile(16, [GPUInfo("A", 24)]) == HardwareProfileName.GPU_16GB


def test_detector_colab_kaggle_and_doctor(monkeypatch) -> None:
    detector = EnvironmentDetector(
        environ={"COLAB_RELEASE_TAG": "yes"}, internet_probe=lambda: False
    )
    hardware = detector.detect(check_internet=False)
    assert hardware.environment == "colab"
    assert hardware.internet is False
    checks = run_doctor(hardware)
    assert any(check.name == "FFmpeg" for check in checks)
    assert all(check.status in {"PASS", "WARN", "FAIL"} for check in checks)


def test_doctor_json_shape() -> None:
    hardware = HardwareInfo(
        platform="Linux", ram_gb=4, disk_gb=100, profile=HardwareProfileName.LITE
    )
    assert run_doctor(hardware)[0].as_dict()["status"] == "PASS"
