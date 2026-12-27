from __future__ import annotations

import pytest

from toonforge.core.errors import ValidationError
from toonforge.core.models import (
    Capability,
    HardwareProfileName,
    ProviderResources,
    ProviderSpec,
    VoiceDesign,
)
from toonforge.env.hardware import HardwareInfo
from toonforge.library.repository import LibraryRepository
from toonforge.library.voices import VoiceService
from toonforge.providers.registry import ProviderRegistry
from toonforge.providers.resolver import ProviderResolver


def _hardware() -> HardwareInfo:
    return HardwareInfo(
        platform="Linux",
        ram_gb=16,
        disk_gb=100,
        internet=True,
        profile=HardwareProfileName.STANDARD,
    )


def test_voice_suggestions_use_feasible_provider_and_fallback(
    repository: LibraryRepository, series_env
) -> None:
    user, series = series_env
    character = repository.add_character(user.id, series.id, "Provider User")
    registry = ProviderRegistry()
    bad = ProviderSpec(
        name="bad-catalog",
        capabilities=[Capability.VOICE_CATALOG],
        kind="api",
        requires_api_key=True,
        resources=ProviderResources(needs_internet=True),
    )
    good = bad.model_copy(update={"name": "good-catalog"})

    class BadCatalog:
        def list_voices(self) -> list[VoiceDesign]:
            raise RuntimeError("catalog unavailable")

    class GoodCatalog:
        def list_voices(self) -> list[VoiceDesign]:
            return [
                VoiceDesign(
                    name="Good voice",
                    voice_id="good-voice",
                    languages=["en"],
                    description="bright and cheerful",
                )
            ]

    registry.register_instance(bad, BadCatalog())
    registry.register_instance(good, GoodCatalog())
    resolver = ProviderResolver(registry, _hardware(), secret_getter=lambda _provider: "key")
    candidates = VoiceService(repository).suggest_from_providers(
        user.id, series.id, character.id, registry, resolver, count=1
    )
    assert len(candidates) == 1
    assert candidates[0].design.provider == "good-catalog"
    assert "good-catalog is feasible" in candidates[0].explanation
    assert "bad-catalog" in candidates[0].explanation


def test_voice_suggestions_fail_closed_without_feasible_catalog(
    repository: LibraryRepository, series_env
) -> None:
    user, series = series_env
    character = repository.add_character(user.id, series.id, "Offline User")
    registry = ProviderRegistry()
    spec = ProviderSpec(
        name="offline-catalog",
        capabilities=[Capability.VOICE_CATALOG],
        kind="api",
        requires_api_key=True,
        resources=ProviderResources(needs_internet=True),
    )
    registry.register_instance(spec, object())
    resolver = ProviderResolver(registry, _hardware(), secret_getter=lambda _provider: None)
    with pytest.raises(ValidationError, match="No feasible voice catalog"):
        VoiceService(repository).suggest_from_providers(
            user.id, series.id, character.id, registry, resolver
        )
