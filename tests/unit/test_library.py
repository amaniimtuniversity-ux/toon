from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from pydantic import ValidationError as PydanticValidationError

from toonforge.core.errors import BundleError
from toonforge.core.ids import new_id
from toonforge.core.models import (
    EffectChain,
    EffectNode,
    EffectPreset,
    EffectType,
    VoiceProfile,
)
from toonforge.library.bundle import SeriesBundleService
from toonforge.library.repository import LibraryRepository
from toonforge.library.resolver import EntityResolver
from toonforge.library.voices import VoiceService
from toonforge.providers.registry import ProviderRegistry
from toonforge.storage.workspace import Workspace


def _characters(repository: LibraryRepository, user_id: str, series_id: str):
    first = repository.add_character(
        user_id,
        series_id,
        "Chintu",
        aliases=["चिंटू", "Chintu ji"],
        languages=["hi", "en"],
        gender="male",
        age_group="child",
        personality_traits=["cheerful"],
    )
    second = repository.add_character(
        user_id,
        series_id,
        "Dadi",
        aliases=["दादी"],
        languages=["hi", "en"],
        gender="female",
        age_group="old",
    )
    repository.add_location(user_id, series_id, "Park", aliases=["पार्क"])
    return first, second


def test_character_version_diff_and_rollback(repository: LibraryRepository, series_env) -> None:
    user, series = series_env
    character, _ = _characters(repository, user.id, series.id)
    updated = repository.update_character(
        user.id, series.id, character.id, {"visual_description": "small and brave"}, "new look"
    )
    assert updated.current_version == 2
    assert len(repository.character_history(user.id, series.id, character.id)) == 2
    assert repository.diff_character(user.id, series.id, character.id, 1, 2)
    restored = repository.rollback_character(user.id, series.id, character.id, 1)
    assert restored.visual_description == ""
    assert restored.current_version == 3


def test_voice_and_preset_versions(repository: LibraryRepository, series_env) -> None:
    user, series = series_env
    character, _ = _characters(repository, user.id, series.id)
    profile = VoiceProfile(
        id=new_id("voice"), series_id=series.id, character_id=character.id, name="Warm"
    )
    repository.add_voice_profile(user.id, series.id, profile)
    repository.update_voice_profile(
        user.id, series.id, profile.id, {"voice_prompt": "warm and fast"}
    )
    assert len(repository.voice_history(user.id, series.id, profile.id)) == 2
    assert repository.diff_voice(user.id, series.id, profile.id, 1, 2)
    assert repository.rollback_voice(user.id, series.id, profile.id, 1).voice_prompt == ""
    preset = EffectPreset(
        id=new_id("preset"),
        series_id=series.id,
        name="Robot",
        chain=EffectChain(nodes=[EffectNode(kind=EffectType.RING_MOD)]),
    )
    repository.add_effect_preset(user.id, series.id, preset)
    repository.update_effect_preset(user.id, series.id, preset.id, {"description": "tunnel"})
    assert len(repository.preset_history(user.id, series.id, preset.id)) == 2
    assert repository.diff_preset(user.id, series.id, preset.id, 1, 2)
    assert repository.rollback_preset(user.id, series.id, preset.id, 1).description == ""


def test_resolver_multilingual_typos_unknown_and_ambiguity(
    repository: LibraryRepository, series_env
) -> None:
    user, series = series_env
    _characters(repository, user.id, series.id)
    resolver = EntityResolver(repository)
    for prompt in (
        "Chintu aur Dadi park jaate hain",
        "चिंटू और दादी पार्क जाते हैं",
        "Chintu and Ddadi",
    ):
        result = resolver.resolve(user.id, series.id, prompt)
        assert result.status == "resolved", (prompt, result.message)
        assert {c.name for c in result.context.characters} == {"Chintu", "Dadi"}
        if "park" in prompt.casefold() or "पार्क" in prompt:
            assert result.context.locations[0].name == "Park"
    unknown = resolver.resolve(user.id, series.id, "Chintu and Zog")
    assert unknown.status == "needs_clarification"
    assert unknown.unknown == ["Zog"]
    repository.add_character(user.id, series.id, "Other", aliases=["Shared"])
    repository.add_character(user.id, series.id, "Another", aliases=["Shared"])
    ambiguous = resolver.resolve(user.id, series.id, "Shared")
    assert ambiguous.status == "needs_clarification"
    assert ambiguous.ambiguities


def test_recommender_determinism_rejection_and_consent(
    repository: LibraryRepository, series_env, registry: ProviderRegistry
) -> None:
    user, series = series_env
    character, _ = _characters(repository, user.id, series.id)
    service = VoiceService(repository)
    available = registry.get("mock-voice-catalog").list_voices()
    first = service.suggest(user.id, series.id, character.id, available, count=2)
    second = service.suggest(user.id, series.id, character.id, available, count=2)
    assert [c.design.voice_id for c in first] == [c.design.voice_id for c in second]
    service.reject(user.id, series.id, first[0].id, "not for me")
    third = service.suggest(user.id, series.id, character.id, available, count=2)
    assert first[0].design.voice_id not in {c.design.voice_id for c in third}
    chosen = service.choose(user.id, series.id, first[1].id)
    assert chosen.character_id == character.id
    with pytest.raises(PydanticValidationError):
        VoiceProfile(id="bad", series_id=series.id, name="clone", cloned=True)
    with pytest.raises(PydanticValidationError):
        service.create_cloned_profile(
            user.id,
            series.id,
            VoiceProfile(
                id="bad2", series_id=series.id, name="clone", cloned=True, consent_flag=True
            ),
        )


def test_bundle_roundtrip_and_corruption(
    repository: LibraryRepository, series_env, tmp_path: Path
) -> None:
    user, series = series_env
    _characters(repository, user.id, series.id)
    bundle = SeriesBundleService(repository)
    path = bundle.export(user.id, series.id, tmp_path / "series.toonseries")
    assert path.exists()
    other_workspace = Workspace(tmp_path / "other").ensure()
    other_repository = LibraryRepository(other_workspace)
    imported = bundle.__class__(other_repository).import_bundle(user.id, path)
    assert imported.name == series.name
    assert len(other_repository.list_characters(user.id, imported.id)) == 2
    with zipfile.ZipFile(path) as archive:
        manifest = archive.read("manifest.json")
        assert b"payload.json" in manifest
    corrupt = tmp_path / "corrupt.toonseries"
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(corrupt, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "payload.json":
                data += b" "
            target.writestr(name, data)
    with pytest.raises(BundleError):
        bundle.__class__(other_repository).import_bundle(user.id, corrupt)


def test_zip_slip_is_rejected(repository: LibraryRepository, series_env, tmp_path: Path) -> None:
    user, series = series_env
    path = tmp_path / "evil.toonseries"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "manifest.json", '{"format":"toonseries","schema_version":1,"files":{"../evil": "x"}}'
        )
        archive.writestr("../evil", "bad")
    with pytest.raises(BundleError):
        SeriesBundleService(repository).import_bundle(user.id, path)
