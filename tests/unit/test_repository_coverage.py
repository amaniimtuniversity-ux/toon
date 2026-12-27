from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from toonforge.core.errors import ValidationError
from toonforge.core.models import (
    ContinuityEntry,
    EffectChain,
    EffectNode,
    EffectPreset,
    EffectType,
    Episode,
    ProvenanceRecord,
    SeriesBible,
    VoiceProfile,
)
from toonforge.library.repository import LibraryRepository, diff_values
from toonforge.library.resolver import EntityResolver
from toonforge.storage.provenance import AssetStore
from toonforge.storage.workspace import Workspace


def _minimal_payload(repository: LibraryRepository, user_id: str, series_id: str) -> dict[str, Any]:
    AssetStore(repository.workspace).save(
        user_id,
        b"portable asset",
        series_id=series_id,
        provenance=ProvenanceRecord(provider="mock", model="test"),
        extension=".txt",
    )
    return repository.export_snapshot(user_id, series_id)


def test_full_series_snapshot_roundtrip_includes_all_record_families(
    tmp_path: Path, accounts, repository
) -> None:
    user = accounts.register("full-snapshot", "abcdefghijkl1")
    series = repository.create_series(user.id, "Full Snapshot", SeriesBible(title="Full Snapshot"))
    character = repository.add_character(user.id, series.id, "Full Character", languages=["hi"])
    location = repository.add_location(user.id, series.id, "Full Location")
    prop = repository.add_prop(user.id, series.id, "Full Prop")
    preset = EffectPreset(
        id="full-preset",
        series_id=series.id,
        name="Full preset",
        chain=EffectChain(nodes=[EffectNode(kind=EffectType.VOLUME, parameters={"gain_db": -6})]),
    )
    repository.add_effect_preset(user.id, series.id, preset)
    voice = VoiceProfile(
        id="full-voice",
        series_id=series.id,
        character_id=character.id,
        name="Full voice",
        default_effect_chain_id=preset.id,
    )
    repository.add_voice_profile(user.id, series.id, voice)
    repository.update_series(
        user.id,
        series.id,
        {"bible": series.bible.model_copy(update={"logline": "updated"})},
    )
    repository.update_character(user.id, series.id, character.id, {"visual_description": "new"})
    repository.update_location(user.id, series.id, location.id, {"description": "new"})
    repository.update_prop(user.id, series.id, prop.id, {"description": "new"})
    repository.update_voice_profile(user.id, series.id, voice.id, {"voice_prompt": "updated"})
    repository.update_effect_preset(user.id, series.id, preset.id, {"description": "updated"})
    resolved = EntityResolver(repository).resolve(user.id, series.id, "Full Character")
    assert resolved.context is not None
    episode = Episode(
        id="full-episode",
        user_id=user.id,
        series_id=series.id,
        name="Full episode",
        prompt="Full Character",
        resolved_context=resolved.context,
        entity_versions=resolved.context.pinned_versions,
    )
    repository.create_episode(episode)
    repository.append_continuity(
        user.id,
        series.id,
        ContinuityEntry(
            id="full-continuity",
            series_id=series.id,
            episode_id=episode.id,
            summary="Full snapshot",
        ),
    )
    _minimal_payload(repository, user.id, series.id)
    payload = repository.export_snapshot(user.id, series.id)
    other = LibraryRepository(Workspace(tmp_path / "imported").ensure())
    imported = other.import_snapshot(user.id, payload)
    assert imported.id == series.id
    assert len(other.list_characters(user.id, series.id)) == 1
    assert len(other.list_locations(user.id, series.id)) == 1
    assert len(other.list_props(user.id, series.id)) == 1
    assert len(other.list_voices(user.id, series.id)) == 1
    assert len(other.list_presets(user.id, series.id)) == 1
    assert len(other.list_episodes(user.id, series.id)) == 1
    assert len(other.list_continuity(user.id, series.id)) == 1
    assert len(other.character_history(user.id, series.id, character.id)) == 2
    assert len(other.voice_history(user.id, series.id, voice.id)) == 2
    assert len(other.preset_history(user.id, series.id, preset.id)) == 2
    assert len(other.location_history(user.id, series.id, location.id)) == 2
    assert len(other.prop_history(user.id, series.id, prop.id)) == 2


def test_import_snapshot_rejects_malformed_payloads_before_writing(
    tmp_path: Path, accounts, repository
) -> None:
    user = accounts.register("invalid-snapshot", "abcdefghijkl1")
    series = repository.create_series(
        user.id, "Invalid Snapshot", SeriesBible(title="Invalid Snapshot")
    )
    valid = _minimal_payload(repository, user.id, series.id)
    other = LibraryRepository(Workspace(tmp_path / "invalid-import").ensure())

    def rejected(mutator, message: str) -> None:
        payload = copy.deepcopy(valid)
        mutator(payload)
        with pytest.raises(ValidationError, match=message):
            other.import_snapshot(user.id, payload)

    with pytest.raises(ValidationError, match="object"):
        other.import_snapshot(user.id, [])  # type: ignore[arg-type]
    rejected(lambda value: value.clear(), "Unsupported")
    rejected(lambda value: value.update(schema_version=2), "Unsupported")
    rejected(lambda value: value.pop("series"), "Invalid series payload")
    rejected(lambda value: value.update(assets={}), "assets must be a list")
    rejected(lambda value: value.update(assets=[1]), "assets entries")
    rejected(lambda value: value.update(characters={}), "characters must be a list")
    rejected(lambda value: value.update(characters=[1]), "characters entries")
    rejected(lambda value: value.update(series_versions={}), "series_versions must be a list")
    rejected(lambda value: value.update(series_versions=[1]), "series_versions entries")

    def wrong_asset_series(value: dict[str, Any]) -> None:
        value["assets"][0]["series_id"] = "other-series"

    rejected(wrong_asset_series, "Asset series ID mismatch")

    def wrong_version_series(value: dict[str, Any]) -> None:
        value["series_versions"][0]["series_id"] = "other-series"

    rejected(wrong_version_series, "Series version ID mismatch")
    assert other.list_series(user.id) == []


def test_corrupt_records_are_skipped_and_diff_handles_nested_values(
    tmp_path: Path, accounts, repository
) -> None:
    user = accounts.register("corrupt-records", "abcdefghijkl1")
    first = repository.create_series(user.id, "First", SeriesBible(title="First"))
    second = repository.create_series(user.id, "Second", SeriesBible(title="Second"))
    first_path = repository.workspace.series_dir(user.id, first.id) / "series.json"
    second_path = repository.workspace.series_dir(user.id, second.id) / "series.json"
    first_path.write_text("{not json", encoding="utf-8")
    second_path.write_text("[]", encoding="utf-8")
    assert repository.list_series(user.id) == []
    assert diff_values({"a": [1, 2]}, {"a": [1, 3], "b": True}) == [
        {"path": "a", "before": "[1, 2]", "after": "[1, 3]"},
        {"path": "b", "before": "<missing>", "after": "true"},
    ]


def test_location_and_prop_removal(tmp_path: Path, accounts, repository) -> None:
    user = accounts.register("remove-records", "abcdefghijkl1")
    series = repository.create_series(
        user.id, "Remove Records", SeriesBible(title="Remove Records")
    )
    location = repository.add_location(user.id, series.id, "Location")
    prop = repository.add_prop(user.id, series.id, "Prop")
    repository.remove_location(user.id, series.id, location.id)
    repository.remove_prop(user.id, series.id, prop.id)
    assert repository.list_locations(user.id, series.id) == []
    assert repository.list_props(user.id, series.id) == []
