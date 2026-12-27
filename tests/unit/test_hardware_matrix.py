from __future__ import annotations

from toonforge.core.models import HardwareProfileName
from toonforge.env import hardware as hardware_module
from toonforge.env.hardware import EnvironmentDetector, GPUInfo, map_profile


def test_profile_matrix_for_cpu_and_gpu_resources() -> None:
    assert map_profile(4, []) == HardwareProfileName.LITE
    assert map_profile(16, []) == HardwareProfileName.STANDARD
    assert map_profile(16, [GPUInfo("T4", 16)]) == HardwareProfileName.GPU_16GB
    assert map_profile(16, [GPUInfo("T4", 12)]) == HardwareProfileName.GPU_12GB
    assert map_profile(16, [GPUInfo("T4", 16), GPUInfo("T4", 16)]) == HardwareProfileName.MULTI_GPU
    assert map_profile(16, [GPUInfo("RTX", 24)]) == HardwareProfileName.GPU_16GB


def test_colab_and_kaggle_hardware_detection(monkeypatch) -> None:
    monkeypatch.setattr(hardware_module, "_torch_gpus", lambda: [])
    monkeypatch.setattr(hardware_module, "_nvidia_gpus", lambda: [GPUInfo("T4", 16)])
    colab = EnvironmentDetector(
        environ={"COLAB_RELEASE_TAG": "test"}, internet_probe=lambda: False
    ).detect(check_internet=False)
    assert colab.environment == "colab"
    assert colab.cloud_provider == "colab"
    assert colab.gpus[0].name == "T4"
    assert colab.profile == HardwareProfileName.GPU_16GB

    monkeypatch.setattr(
        hardware_module,
        "_nvidia_gpus",
        lambda: [GPUInfo("T4", 16, 0), GPUInfo("T4", 16, 1)],
    )
    kaggle = EnvironmentDetector(
        environ={"KAGGLE_KERNEL_RUN_TYPE": "interactive"}, internet_probe=lambda: True
    ).detect(check_internet=False)
    assert kaggle.environment == "kaggle"
    assert len(kaggle.gpus) == 2
    assert kaggle.profile == HardwareProfileName.MULTI_GPU


def test_explicit_hosted_environment_precedes_colab_mount(monkeypatch) -> None:
    class ContentPath:
        def __init__(self, value: str) -> None:
            self.value = value

        def exists(self) -> bool:
            return self.value == "/content"

    monkeypatch.setattr(hardware_module, "Path", ContentPath)
    cases = [
        ({"KAGGLE_KERNEL_RUN_TYPE": "interactive"}, "kaggle"),
        ({"AWS_EXECUTION_ENV": "AWS_Lambda"}, "aws"),
        ({"AZURE_FUNCTIONS_ENVIRONMENT": "production"}, "azure"),
        ({"K_SERVICE": "toonforge"}, "gcp"),
    ]
    for environ, expected in cases:
        assert hardware_module._detect_environment(environ) == (expected, expected)
    assert hardware_module._detect_environment({}) == ("colab", "colab")


def test_other_cloud_and_offline_detection(monkeypatch) -> None:
    monkeypatch.setattr(hardware_module, "_torch_gpus", lambda: [])
    monkeypatch.setattr(hardware_module, "_nvidia_gpus", lambda: [])
    for environment, provider in (("aws", "aws"), ("azure", "azure"), ("gcp", "gcp")):
        variable = {
            "aws": "AWS_EXECUTION_ENV",
            "azure": "AZURE_FUNCTIONS_ENVIRONMENT",
            "gcp": "K_SERVICE",
        }[environment]
        detected = EnvironmentDetector(
            environ={variable: "test"}, internet_probe=lambda: False
        ).detect(check_internet=False)
        assert detected.environment == environment
        assert detected.cloud_provider == provider
        assert detected.internet is False
