from __future__ import annotations

import pytest

from toonforge.audio_fx.catalog import get_builtin
from toonforge.audio_fx.compiler import compile_visual_chain
from toonforge.core.errors import NotFoundError
from toonforge.core.models import (
    Capability,
    HardwareProfileName,
    ProviderResources,
    ProviderSpec,
    VisualEffectChain,
    VisualEffectNode,
    VisualEffectType,
)
from toonforge.env import hardware as hardware_module
from toonforge.env.hardware import EnvironmentDetector, GPUInfo, HardwareInfo
from toonforge.providers.registry import ProviderRegistry
from toonforge.providers.resolver import ProviderResolver


def test_visual_compiler_all_nodes_and_clamp() -> None:
    chain = VisualEffectChain(
        nodes=[
            VisualEffectNode(kind=VisualEffectType.FADE),
            VisualEffectNode(kind=VisualEffectType.SHAKE),
            VisualEffectNode(kind=VisualEffectType.ZOOM),
            VisualEffectNode(kind=VisualEffectType.COLOR_GRADE),
            VisualEffectNode(kind=VisualEffectType.VIGNETTE),
            VisualEffectNode(kind=VisualEffectType.SPEED_RAMP),
        ]
    )
    assert compile_visual_chain(chain)
    clamped = __import__(
        "toonforge.audio_fx.validator", fromlist=["validate_visual_chain"]
    ).validate_visual_chain(
        VisualEffectChain(
            nodes=[VisualEffectNode(kind=VisualEffectType.FADE, parameters={"duration": 1000})]
        ),
        clamp=True,
    )
    assert clamped.nodes[0].parameters["duration"] == 30


def test_builtin_lookup_errors() -> None:
    assert get_builtin("Robot").name == "Robot"
    with pytest.raises(KeyError):
        get_builtin("missing")


def test_hardware_nvidia_fallback(monkeypatch) -> None:
    monkeypatch.setattr(hardware_module, "_torch_gpus", lambda: [])
    monkeypatch.setattr(hardware_module, "_nvidia_gpus", lambda: [GPUInfo("T4", 16)])
    hardware = EnvironmentDetector(environ={}, internet_probe=lambda: True).detect(
        check_internet=True
    )
    assert hardware.gpus[0].name == "T4"
    assert hardware.profile.value == "GPU_16GB"


def test_resolver_resource_branches() -> None:
    registry = ProviderRegistry()
    specs = [
        ProviderSpec(
            name="gpu",
            capabilities=[Capability.IMAGE],
            kind="local",
            resources=ProviderResources(needs_gpu=True, vram_gb=8),
        ),
        ProviderSpec(
            name="ram",
            capabilities=[Capability.IMAGE],
            kind="local",
            resources=ProviderResources(ram_gb=100),
        ),
        ProviderSpec(
            name="disk",
            capabilities=[Capability.IMAGE],
            kind="local",
            resources=ProviderResources(disk_gb=1000),
        ),
    ]
    for spec in specs:
        registry.register_instance(spec, object())
    hardware = HardwareInfo(
        platform="Linux", ram_gb=8, disk_gb=10, profile=HardwareProfileName.STANDARD
    )
    result = ProviderResolver(registry, hardware).resolve(Capability.IMAGE)
    assert not result.chain
    assert (
        "needs a GPU" in result.explanation
        and "RAM" in result.explanation
        and "disk" in result.explanation
    )


def test_registry_errors() -> None:
    registry = ProviderRegistry()
    with pytest.raises(NotFoundError):
        registry.get("missing")
    with pytest.raises(NotFoundError):
        registry.spec("missing")
