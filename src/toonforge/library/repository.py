"""Persistent Series Memory with immutable entity versions.

JSON is used deliberately: it is inspectable, atomic, relocatable, and easy to
embed in Colab/Kaggle workspaces.  IDs, not display names, are used in paths.
"""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from toonforge.core.errors import AlreadyExistsError, NotFoundError, ValidationError
from toonforge.core.ids import new_id
from toonforge.core.models import (
    Asset,
    Character,
    CharacterVersion,
    ContinuityEntry,
    EffectPreset,
    EffectPresetVersion,
    Episode,
    Location,
    LocationVersion,
    Prop,
    PropVersion,
    Series,
    SeriesBible,
    SeriesVersion,
    VoiceProfile,
    VoiceProfileVersion,
)
from toonforge.storage.atomic import atomic_write_json
from toonforge.storage.workspace import Workspace

Clock = Callable[[], datetime]
ModelT = TypeVar("ModelT", bound=BaseModel)


def now() -> datetime:
    "Perform the now operation."
    return datetime.now(timezone.utc)


def normalize_name(value: str) -> str:
    "Perform the normalize name operation."
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def validate_entity_name(value: str) -> str:
    """Reject names that could become unsafe artifact path components."""
    if (
        not value.strip()
        or value in {".", ".."}
        or any(char in value for char in "/\\\x00")
        or any(unicodedata.category(char).startswith("C") for char in value)
    ):
        raise ValidationError("Entity name contains unsupported path or control characters")
    return value


def snapshot(model: BaseModel) -> dict[str, Any]:
    "Perform the snapshot operation."
    return model.model_dump(mode="json")


def diff_values(before: Any, after: Any, path: str = "") -> list[dict[str, str]]:
    """Return a deterministic, human-readable recursive diff."""
    if isinstance(before, dict) and isinstance(after, dict):
        result: list[dict[str, str]] = []
        for key in sorted(set(before) | set(after)):
            child = f"{path}.{key}" if path else key
            if key not in before:
                result.append(
                    {
                        "path": child,
                        "before": "<missing>",
                        "after": json.dumps(after[key], ensure_ascii=False, default=str),
                    }
                )
            elif key not in after:
                result.append(
                    {
                        "path": child,
                        "before": json.dumps(before[key], ensure_ascii=False, default=str),
                        "after": "<missing>",
                    }
                )
            else:
                result.extend(diff_values(before[key], after[key], child))
        return result
    if before != after:
        return [{"path": path or "value", "before": str(before), "after": str(after)}]
    return []


class LibraryRepository:
    """Own all series, entity, episode, and continuity persistence."""

    def __init__(self, workspace: Workspace, clock: Clock = now) -> None:
        self.workspace = workspace
        self.clock = clock

    def _read(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            raise NotFoundError(f"Record not found: {path.name}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Corrupt JSON record: {path}") from exc
        if not isinstance(value, dict):
            raise ValidationError(f"Invalid record root: {path}")
        return value

    def _write(self, path: Path, model: BaseModel) -> None:
        atomic_write_json(path, snapshot(model))

    def _series_path(self, user_id: str, series_id: str) -> Path:
        return self.workspace.series_dir(user_id, series_id) / "series.json"

    def create_series(self, user_id: str, name: str, bible: SeriesBible) -> Series:
        "Persist the series operation."
        validate_entity_name(name)
        normalized = normalize_name(name)
        for existing in self.list_series(user_id):
            if existing.normalized_name == normalized:
                raise AlreadyExistsError("A series with this name already exists")
        if bible.title != name:
            bible = bible.model_copy(update={"title": name})
        series = Series(
            id=new_id("series"),
            user_id=user_id,
            name=name,
            normalized_name=normalized,
            bible=bible,
            created_at=self.clock(),
            updated_at=self.clock(),
        )
        directory = self.workspace.ensure_series_dir(user_id, series.id)
        self._write(self._series_path(user_id, series.id), series)
        self._write(directory / "bible" / "series_bible.json", bible)
        version = SeriesVersion(
            series_id=series.id,
            version=1,
            changelog="Initial series bible",
            snapshot=snapshot(series),
        )
        self._write(directory / "bible" / "series_version_1.json", version)
        return series

    def list_series(self, user_id: str) -> list[Series]:
        "Return series."
        root = self.workspace.ensure_user_dir(user_id) / "series"
        result: list[Series] = []
        for path in sorted(root.glob("*/series.json")):
            try:
                result.append(Series.model_validate(self._read(path)))
            except (NotFoundError, ValidationError):
                continue
        return sorted(result, key=lambda item: item.name.casefold())

    def get_series(self, user_id: str, reference: str) -> Series:
        "Return series."
        try:
            direct = self.workspace.series_dir(user_id, reference) / "series.json"
        except ValidationError:
            direct = None
        if direct is not None and direct.exists():
            series = Series.model_validate(self._read(direct))
            if series.user_id != user_id:
                raise NotFoundError("Series not found")
            return series
        normalized = normalize_name(reference)
        for series in self.list_series(user_id):
            if series.normalized_name == normalized:
                return series
        raise NotFoundError(f"Series not found: {reference}")

    def _write_series_version(self, series: Series, changelog: str) -> None:
        """Persist the current series and its immutable version snapshot."""
        self._write(self._series_path(series.user_id, series.id), series)
        directory = self.workspace.series_dir(series.user_id, series.id)
        self._write(directory / "bible" / "series_bible.json", series.bible)
        self._write(
            directory / "bible" / f"series_version_{series.current_version}.json",
            SeriesVersion(
                series_id=series.id,
                version=series.current_version,
                changelog=changelog,
                snapshot=snapshot(series),
                created_at=self.clock(),
            ),
        )

    def save_series(self, series: Series, changelog: str = "Updated series bible") -> Series:
        """Save a new series revision and retain the previous revision."""
        current = self.get_series(series.user_id, series.id)
        values = snapshot(series)
        values["id"] = current.id
        values["user_id"] = current.user_id
        values["current_version"] = current.current_version + 1
        values["updated_at"] = self.clock().isoformat()
        updated = Series.model_validate(values)
        self._write_series_version(updated, changelog)
        return updated

    def update_series(
        self,
        user_id: str,
        series_reference: str,
        changes: dict[str, Any],
        changelog: str = "Updated series bible",
    ) -> Series:
        """Update mutable series/bible fields without changing its identity."""
        current = self.get_series(user_id, series_reference)
        if {"id", "user_id", "current_version", "created_at"}.intersection(changes):
            raise ValidationError("Immutable series fields cannot be changed")
        if "name" in changes:
            validate_entity_name(str(changes["name"]))
        if "name" in changes and normalize_name(str(changes["name"])) != current.normalized_name:
            for other in self.list_series(user_id):
                if other.id != current.id and other.normalized_name == normalize_name(
                    str(changes["name"])
                ):
                    raise AlreadyExistsError("A series with this name already exists")
        values = snapshot(current)
        values.update(changes)
        if "name" in changes:
            values["normalized_name"] = normalize_name(str(changes["name"]))
        values["current_version"] = current.current_version + 1
        values["updated_at"] = self.clock().isoformat()
        updated = Series.model_validate(values)
        self._write_series_version(updated, changelog)
        return updated

    def series_history(self, user_id: str, series_reference: str) -> list[SeriesVersion]:
        """Return all series revisions in ascending version order."""
        series = self.get_series(user_id, series_reference)
        root = self.workspace.series_dir(user_id, series.id) / "bible"
        paths = list(root.glob("series_version_*.json"))
        return [
            SeriesVersion.model_validate(self._read(path))
            for path in sorted(paths, key=lambda p: int(p.stem.rsplit("_", 1)[-1]))
        ]

    def diff_series(
        self,
        user_id: str,
        series_reference: str,
        from_version: int,
        to_version: int,
    ) -> list[dict[str, str]]:
        """Return a deterministic diff between two series revisions."""
        versions = {item.version: item for item in self.series_history(user_id, series_reference)}
        if from_version not in versions or to_version not in versions:
            raise NotFoundError("Series version not found")
        return diff_values(versions[from_version].snapshot, versions[to_version].snapshot)

    def rollback_series(self, user_id: str, series_reference: str, version: int) -> Series:
        """Restore a series revision as a new current revision."""
        versions = {item.version: item for item in self.series_history(user_id, series_reference)}
        if version not in versions:
            raise NotFoundError("Series version not found")
        current = self.get_series(user_id, series_reference)
        values = versions[version].snapshot
        values.update(
            {
                "id": current.id,
                "user_id": current.user_id,
                "current_version": current.current_version + 1,
                "updated_at": self.clock().isoformat(),
            }
        )
        restored = Series.model_validate(values)
        self._write_series_version(restored, f"Rollback to version {version}")
        return restored

    # ---- characters -------------------------------------------------
    def _character_path(self, user_id: str, series_id: str, character_id: str) -> Path:
        self.workspace._validate_id(character_id, "character")
        return self.workspace.series_dir(user_id, series_id) / "characters" / f"{character_id}.json"

    def add_character(
        self,
        user_id: str,
        series_reference: str,
        name: str,
        *,
        aliases: list[str] | None = None,
        role: str = "supporting",
        age_group: str = "adult",
        gender: str = "unspecified",
        languages: list[str] | None = None,
        personality_traits: list[str] | None = None,
        catchphrases: list[str] | None = None,
        visual_description: str = "",
        default_outfits: list[str] | None = None,
    ) -> Character:
        "Persist the character operation."
        series = self.get_series(user_id, series_reference)
        validate_entity_name(name)
        normalized = normalize_name(name)
        for existing in self.list_characters(user_id, series.id):
            if existing.normalized_name == normalized or normalized in {
                normalize_name(a) for a in existing.aliases
            }:
                raise AlreadyExistsError("Character name or alias already exists")
        character = Character(
            id=new_id("char"),
            series_id=series.id,
            name=name,
            normalized_name=normalized,
            aliases=aliases or [],
            role=role,
            age_group=age_group,
            gender=gender,
            languages=languages or ["en"],
            personality_traits=personality_traits or [],
            catchphrases=catchphrases or [],
            visual_description=visual_description,
            default_outfits=default_outfits or [],
            created_at=self.clock(),
            updated_at=self.clock(),
        )
        self._save_new_character(user_id, character, "Initial character definition")
        return character

    def _save_new_character(self, user_id: str, character: Character, changelog: str) -> None:
        path = self._character_path(user_id, character.series_id, character.id)
        self._write(path, character)
        version = CharacterVersion(
            character_id=character.id,
            version=character.current_version,
            changelog=changelog,
            snapshot=snapshot(character),
            created_at=self.clock(),
        )
        self._write(
            path.with_suffix("") / "versions" / f"{character.current_version}.json", version
        )

    def list_characters(self, user_id: str, series_reference: str) -> list[Character]:
        "Return characters."
        series = self.get_series(user_id, series_reference)
        root = self.workspace.series_dir(user_id, series.id) / "characters"
        result: list[Character] = []
        for path in sorted(root.glob("*.json")):
            result.append(Character.model_validate(self._read(path)))
        return sorted(result, key=lambda item: item.name.casefold())

    def get_character(self, user_id: str, series_reference: str, character_id: str) -> Character:
        "Return character."
        series = self.get_series(user_id, series_reference)
        path = self._character_path(user_id, series.id, character_id)
        character = Character.model_validate(self._read(path))
        if character.series_id != series.id:
            raise NotFoundError("Character does not belong to series")
        return character

    def update_character(
        self,
        user_id: str,
        series_reference: str,
        character_id: str,
        changes: dict[str, Any],
        changelog: str = "Updated character",
    ) -> Character:
        "Persist the character operation."
        current = self.get_character(user_id, series_reference, character_id)
        forbidden = {"id", "series_id", "current_version", "created_at"}
        if forbidden.intersection(changes):
            raise ValidationError("Immutable character fields cannot be changed")
        if "name" in changes:
            validate_entity_name(str(changes["name"]))
        values = snapshot(current)
        values.update(changes)
        values["current_version"] = current.current_version + 1
        values["updated_at"] = self.clock().isoformat()
        updated = Character.model_validate(values)
        self._write(self._character_path(user_id, current.series_id, character_id), updated)
        version = CharacterVersion(
            character_id=character_id,
            version=updated.current_version,
            changelog=changelog,
            snapshot=snapshot(updated),
            created_at=self.clock(),
        )
        self._write(
            self._character_path(user_id, current.series_id, character_id).with_suffix("")
            / "versions"
            / f"{updated.current_version}.json",
            version,
        )
        return updated

    def character_history(
        self, user_id: str, series_reference: str, character_id: str
    ) -> list[CharacterVersion]:
        "Perform the character history operation."
        self.get_character(user_id, series_reference, character_id)
        series = self.get_series(user_id, series_reference)
        root = self._character_path(user_id, series.id, character_id).with_suffix("") / "versions"
        return [
            CharacterVersion.model_validate(self._read(path))
            for path in sorted(root.glob("*.json"), key=lambda p: int(p.stem))
        ]

    def diff_character(
        self,
        user_id: str,
        series_reference: str,
        character_id: str,
        from_version: int,
        to_version: int,
    ) -> list[dict[str, str]]:
        "Perform the diff character operation."
        versions = {
            item.version: item
            for item in self.character_history(user_id, series_reference, character_id)
        }
        if from_version not in versions or to_version not in versions:
            raise NotFoundError("Character version not found")
        return diff_values(versions[from_version].snapshot, versions[to_version].snapshot)

    def rollback_character(
        self, user_id: str, series_reference: str, character_id: str, version: int
    ) -> Character:
        "Perform the rollback character operation."
        versions = {
            item.version: item
            for item in self.character_history(user_id, series_reference, character_id)
        }
        if version not in versions:
            raise NotFoundError("Character version not found")
        current = self.get_character(user_id, series_reference, character_id)
        values = versions[version].snapshot
        values["id"] = current.id
        values["series_id"] = current.series_id
        values["current_version"] = current.current_version + 1
        values["updated_at"] = self.clock().isoformat()
        restored = Character.model_validate(values)
        self._write(self._character_path(user_id, current.series_id, character_id), restored)
        record = CharacterVersion(
            character_id=character_id,
            version=restored.current_version,
            changelog=f"Rollback to version {version}",
            snapshot=snapshot(restored),
            created_at=self.clock(),
        )
        self._write(
            self._character_path(user_id, current.series_id, character_id).with_suffix("")
            / "versions"
            / f"{restored.current_version}.json",
            record,
        )
        return restored

    def remove_character(self, user_id: str, series_reference: str, character_id: str) -> None:
        "Persist the character operation."
        character = self.get_character(user_id, series_reference, character_id)
        path = self._character_path(user_id, character.series_id, character_id)
        path.unlink()
        import shutil

        shutil.rmtree(path.with_suffix(""), ignore_errors=True)

    # ---- voices -----------------------------------------------------
    def _voice_path(self, user_id: str, series_id: str, profile_id: str) -> Path:
        self.workspace._validate_id(profile_id, "voice")
        return self.workspace.series_dir(user_id, series_id) / "voices" / f"{profile_id}.json"

    def add_voice_profile(
        self, user_id: str, series_reference: str, profile: VoiceProfile
    ) -> VoiceProfile:
        "Persist the voice profile operation."
        series = self.get_series(user_id, series_reference)
        if profile.series_id != series.id:
            raise ValidationError("Voice profile belongs to another series")
        if profile.character_id:
            self.get_character(user_id, series.id, profile.character_id)
        if profile.default_effect_chain_id:
            self.get_preset(user_id, series.id, profile.default_effect_chain_id)
        self._write(self._voice_path(user_id, series.id, profile.id), profile)
        self._write(
            self._voice_path(user_id, series.id, profile.id).with_suffix("")
            / "versions"
            / "1.json",
            VoiceProfileVersion(
                profile_id=profile.id,
                version=1,
                changelog="Initial voice profile",
                snapshot=snapshot(profile),
                created_at=self.clock(),
            ),
        )
        return profile

    def list_voices(self, user_id: str, series_reference: str) -> list[VoiceProfile]:
        "Return voices."
        series = self.get_series(user_id, series_reference)
        root = self.workspace.series_dir(user_id, series.id) / "voices"
        return [
            VoiceProfile.model_validate(self._read(path)) for path in sorted(root.glob("*.json"))
        ]

    def get_voice(self, user_id: str, series_reference: str, profile_id: str) -> VoiceProfile:
        "Return voice."
        series = self.get_series(user_id, series_reference)
        profile = VoiceProfile.model_validate(
            self._read(self._voice_path(user_id, series.id, profile_id))
        )
        if profile.series_id != series.id:
            raise NotFoundError("Voice profile not found")
        return profile

    def update_voice_profile(
        self,
        user_id: str,
        series_reference: str,
        profile_id: str,
        changes: dict[str, Any],
        changelog: str = "Updated voice",
    ) -> VoiceProfile:
        "Persist the voice profile operation."
        current = self.get_voice(user_id, series_reference, profile_id)
        if {"id", "series_id", "current_version", "created_at"}.intersection(changes):
            raise ValidationError("Immutable voice fields cannot be changed")
        values = snapshot(current)
        values.update(changes)
        values["current_version"] = current.current_version + 1
        values["updated_at"] = self.clock().isoformat()
        updated = VoiceProfile.model_validate(values)
        if updated.default_effect_chain_id:
            self.get_preset(user_id, current.series_id, updated.default_effect_chain_id)
        self._write(self._voice_path(user_id, current.series_id, profile_id), updated)
        self._write(
            self._voice_path(user_id, current.series_id, profile_id).with_suffix("")
            / "versions"
            / f"{updated.current_version}.json",
            VoiceProfileVersion(
                profile_id=profile_id,
                version=updated.current_version,
                changelog=changelog,
                snapshot=snapshot(updated),
                created_at=self.clock(),
            ),
        )
        return updated

    def voice_history(
        self, user_id: str, series_reference: str, profile_id: str
    ) -> list[VoiceProfileVersion]:
        "Perform the voice history operation."
        self.get_voice(user_id, series_reference, profile_id)
        series = self.get_series(user_id, series_reference)
        root = self._voice_path(user_id, series.id, profile_id).with_suffix("") / "versions"
        return [
            VoiceProfileVersion.model_validate(self._read(path))
            for path in sorted(root.glob("*.json"), key=lambda p: int(p.stem))
        ]

    def diff_voice(
        self,
        user_id: str,
        series_reference: str,
        profile_id: str,
        from_version: int,
        to_version: int,
    ) -> list[dict[str, str]]:
        """Return a diff between two voice-profile revisions."""
        versions = {
            item.version: item for item in self.voice_history(user_id, series_reference, profile_id)
        }
        if from_version not in versions or to_version not in versions:
            raise NotFoundError("Voice version not found")
        return diff_values(versions[from_version].snapshot, versions[to_version].snapshot)

    def rollback_voice(
        self, user_id: str, series_reference: str, profile_id: str, version: int
    ) -> VoiceProfile:
        "Perform the rollback voice operation."
        versions = {
            item.version: item for item in self.voice_history(user_id, series_reference, profile_id)
        }
        if version not in versions:
            raise NotFoundError("Voice version not found")
        current = self.get_voice(user_id, series_reference, profile_id)
        values = versions[version].snapshot
        values.update(
            {
                "id": current.id,
                "series_id": current.series_id,
                "current_version": current.current_version + 1,
                "updated_at": self.clock().isoformat(),
            }
        )
        restored = VoiceProfile.model_validate(values)
        self._write(self._voice_path(user_id, current.series_id, profile_id), restored)
        self._write(
            self._voice_path(user_id, current.series_id, profile_id).with_suffix("")
            / "versions"
            / f"{restored.current_version}.json",
            VoiceProfileVersion(
                profile_id=profile_id,
                version=restored.current_version,
                changelog=f"Rollback to version {version}",
                snapshot=snapshot(restored),
                created_at=self.clock(),
            ),
        )
        return restored

    # ---- effect presets --------------------------------------------
    def _preset_path(self, user_id: str, series_id: str, preset_id: str) -> Path:
        self.workspace._validate_id(preset_id, "preset")
        return self.workspace.series_dir(user_id, series_id) / "effects" / f"{preset_id}.json"

    def add_effect_preset(
        self, user_id: str, series_reference: str, preset: EffectPreset
    ) -> EffectPreset:
        "Persist the effect preset operation."
        series = self.get_series(user_id, series_reference)
        if preset.series_id != series.id:
            raise ValidationError("Preset belongs to another series")
        self._write(self._preset_path(user_id, series.id, preset.id), preset)
        self._write(
            self._preset_path(user_id, series.id, preset.id).with_suffix("")
            / "versions"
            / "1.json",
            EffectPresetVersion(
                preset_id=preset.id,
                version=1,
                changelog="Initial effect preset",
                snapshot=snapshot(preset),
                created_at=self.clock(),
            ),
        )
        return preset

    def list_presets(self, user_id: str, series_reference: str) -> list[EffectPreset]:
        "Return presets."
        series = self.get_series(user_id, series_reference)
        root = self.workspace.series_dir(user_id, series.id) / "effects"
        return [
            EffectPreset.model_validate(self._read(path)) for path in sorted(root.glob("*.json"))
        ]

    def get_preset(self, user_id: str, series_reference: str, preset_id: str) -> EffectPreset:
        "Return preset."
        series = self.get_series(user_id, series_reference)
        return EffectPreset.model_validate(
            self._read(self._preset_path(user_id, series.id, preset_id))
        )

    def update_effect_preset(
        self,
        user_id: str,
        series_reference: str,
        preset_id: str,
        changes: dict[str, Any],
        changelog: str = "Updated preset",
    ) -> EffectPreset:
        "Persist the effect preset operation."
        current = self.get_preset(user_id, series_reference, preset_id)
        values = snapshot(current)
        values.update(changes)
        values["current_version"] = current.current_version + 1
        values["updated_at"] = self.clock().isoformat()
        updated = EffectPreset.model_validate(values)
        self._write(self._preset_path(user_id, current.series_id, preset_id), updated)
        self._write(
            self._preset_path(user_id, current.series_id, preset_id).with_suffix("")
            / "versions"
            / f"{updated.current_version}.json",
            EffectPresetVersion(
                preset_id=preset_id,
                version=updated.current_version,
                changelog=changelog,
                snapshot=snapshot(updated),
                created_at=self.clock(),
            ),
        )
        return updated

    def preset_history(
        self, user_id: str, series_reference: str, preset_id: str
    ) -> list[EffectPresetVersion]:
        "Perform the preset history operation."
        self.get_preset(user_id, series_reference, preset_id)
        series = self.get_series(user_id, series_reference)
        root = self._preset_path(user_id, series.id, preset_id).with_suffix("") / "versions"
        return [
            EffectPresetVersion.model_validate(self._read(path))
            for path in sorted(root.glob("*.json"), key=lambda p: int(p.stem))
        ]

    def diff_preset(
        self,
        user_id: str,
        series_reference: str,
        preset_id: str,
        from_version: int,
        to_version: int,
    ) -> list[dict[str, str]]:
        """Return a diff between two effect-preset revisions."""
        versions = {
            item.version: item for item in self.preset_history(user_id, series_reference, preset_id)
        }
        if from_version not in versions or to_version not in versions:
            raise NotFoundError("Preset version not found")
        return diff_values(versions[from_version].snapshot, versions[to_version].snapshot)

    def rollback_preset(
        self, user_id: str, series_reference: str, preset_id: str, version: int
    ) -> EffectPreset:
        "Perform the rollback preset operation."
        versions = {
            item.version: item for item in self.preset_history(user_id, series_reference, preset_id)
        }
        if version not in versions:
            raise NotFoundError("Preset version not found")
        current = self.get_preset(user_id, series_reference, preset_id)
        values = versions[version].snapshot
        values.update(
            {
                "id": current.id,
                "series_id": current.series_id,
                "current_version": current.current_version + 1,
                "updated_at": self.clock().isoformat(),
            }
        )
        restored = EffectPreset.model_validate(values)
        self._write(self._preset_path(user_id, current.series_id, preset_id), restored)
        self._write(
            self._preset_path(user_id, current.series_id, preset_id).with_suffix("")
            / "versions"
            / f"{restored.current_version}.json",
            EffectPresetVersion(
                preset_id=preset_id,
                version=restored.current_version,
                changelog=f"Rollback to version {version}",
                snapshot=snapshot(restored),
                created_at=self.clock(),
            ),
        )
        return restored

    # ---- locations, props, continuity, episodes ---------------------
    def _location_path(self, user_id: str, series_id: str, location_id: str) -> Path:
        self.workspace._validate_id(location_id, "location")
        return (
            self.workspace.series_dir(user_id, series_id)
            / "library"
            / "locations"
            / f"{location_id}.json"
        )

    def _prop_path(self, user_id: str, series_id: str, prop_id: str) -> Path:
        self.workspace._validate_id(prop_id, "prop")
        return (
            self.workspace.series_dir(user_id, series_id) / "library" / "props" / f"{prop_id}.json"
        )

    def add_location(
        self,
        user_id: str,
        series_reference: str,
        name: str,
        aliases: list[str] | None = None,
        description: str = "",
        references: list[str] | None = None,
    ) -> Location:
        """Create a location and its initial immutable version."""
        series = self.get_series(user_id, series_reference)
        validate_entity_name(name)
        location = Location(
            id=new_id("loc"),
            series_id=series.id,
            name=name,
            normalized_name=normalize_name(name),
            aliases=aliases or [],
            description=description,
            references=references or [],
        )
        self._write(self._location_path(user_id, series.id, location.id), location)
        self._write(
            self._location_path(user_id, series.id, location.id).with_suffix("")
            / "versions"
            / "1.json",
            LocationVersion(
                location_id=location.id,
                version=1,
                changelog="Initial location definition",
                snapshot=snapshot(location),
                created_at=self.clock(),
            ),
        )
        return location

    def list_locations(self, user_id: str, series_reference: str) -> list[Location]:
        """List locations belonging to a series."""
        series = self.get_series(user_id, series_reference)
        root = self.workspace.series_dir(user_id, series.id) / "library" / "locations"
        values = (
            [Location.model_validate(self._read(path)) for path in sorted(root.glob("*.json"))]
            if root.exists()
            else []
        )
        return sorted(values, key=lambda item: item.name.casefold())

    def get_location(self, user_id: str, series_reference: str, location_id: str) -> Location:
        """Get one location and verify its series ownership."""
        series = self.get_series(user_id, series_reference)
        location = Location.model_validate(
            self._read(self._location_path(user_id, series.id, location_id))
        )
        if location.series_id != series.id:
            raise NotFoundError("Location does not belong to series")
        return location

    def update_location(
        self,
        user_id: str,
        series_reference: str,
        location_id: str,
        changes: dict[str, Any],
        changelog: str = "Updated location",
    ) -> Location:
        """Update a location and append an immutable version."""
        current = self.get_location(user_id, series_reference, location_id)
        if {"id", "series_id", "current_version"}.intersection(changes):
            raise ValidationError("Immutable location fields cannot be changed")
        if "name" in changes:
            validate_entity_name(str(changes["name"]))
        values = snapshot(current)
        values.update(changes)
        if "name" in changes:
            values["normalized_name"] = normalize_name(str(changes["name"]))
        values["current_version"] = current.current_version + 1
        updated = Location.model_validate(values)
        self._write(self._location_path(user_id, current.series_id, location_id), updated)
        self._write(
            self._location_path(user_id, current.series_id, location_id).with_suffix("")
            / "versions"
            / f"{updated.current_version}.json",
            LocationVersion(
                location_id=location_id,
                version=updated.current_version,
                changelog=changelog,
                snapshot=snapshot(updated),
                created_at=self.clock(),
            ),
        )
        return updated

    def location_history(
        self, user_id: str, series_reference: str, location_id: str
    ) -> list[LocationVersion]:
        """Return all location revisions in ascending order."""
        self.get_location(user_id, series_reference, location_id)
        series = self.get_series(user_id, series_reference)
        root = self._location_path(user_id, series.id, location_id).with_suffix("") / "versions"
        return [
            LocationVersion.model_validate(self._read(path))
            for path in sorted(root.glob("*.json"), key=lambda p: int(p.stem))
        ]

    def diff_location(
        self,
        user_id: str,
        series_reference: str,
        location_id: str,
        from_version: int,
        to_version: int,
    ) -> list[dict[str, str]]:
        """Return a diff between two location revisions."""
        versions = {
            item.version: item
            for item in self.location_history(user_id, series_reference, location_id)
        }
        if from_version not in versions or to_version not in versions:
            raise NotFoundError("Location version not found")
        return diff_values(versions[from_version].snapshot, versions[to_version].snapshot)

    def rollback_location(
        self, user_id: str, series_reference: str, location_id: str, version: int
    ) -> Location:
        """Restore a location revision as a new current revision."""
        versions = {
            item.version: item
            for item in self.location_history(user_id, series_reference, location_id)
        }
        if version not in versions:
            raise NotFoundError("Location version not found")
        current = self.get_location(user_id, series_reference, location_id)
        values = versions[version].snapshot
        values.update(
            {
                "id": current.id,
                "series_id": current.series_id,
                "current_version": current.current_version + 1,
            }
        )
        restored = Location.model_validate(values)
        self._write(self._location_path(user_id, current.series_id, location_id), restored)
        self._write(
            self._location_path(user_id, current.series_id, location_id).with_suffix("")
            / "versions"
            / f"{restored.current_version}.json",
            LocationVersion(
                location_id=location_id,
                version=restored.current_version,
                changelog=f"Rollback to version {version}",
                snapshot=snapshot(restored),
                created_at=self.clock(),
            ),
        )
        return restored

    def remove_location(self, user_id: str, series_reference: str, location_id: str) -> None:
        """Remove a location and its version directory."""
        location = self.get_location(user_id, series_reference, location_id)
        path = self._location_path(user_id, location.series_id, location.id)
        path.unlink()
        import shutil

        shutil.rmtree(path.with_suffix(""), ignore_errors=True)

    def add_prop(
        self,
        user_id: str,
        series_reference: str,
        name: str,
        aliases: list[str] | None = None,
        description: str = "",
        references: list[str] | None = None,
    ) -> Prop:
        """Create a prop and its initial immutable version."""
        series = self.get_series(user_id, series_reference)
        validate_entity_name(name)
        prop = Prop(
            id=new_id("prop"),
            series_id=series.id,
            name=name,
            normalized_name=normalize_name(name),
            aliases=aliases or [],
            description=description,
            references=references or [],
        )
        self._write(self._prop_path(user_id, series.id, prop.id), prop)
        self._write(
            self._prop_path(user_id, series.id, prop.id).with_suffix("") / "versions" / "1.json",
            PropVersion(
                prop_id=prop.id,
                version=1,
                changelog="Initial prop definition",
                snapshot=snapshot(prop),
                created_at=self.clock(),
            ),
        )
        return prop

    def list_props(self, user_id: str, series_reference: str) -> list[Prop]:
        """List props belonging to a series."""
        series = self.get_series(user_id, series_reference)
        root = self.workspace.series_dir(user_id, series.id) / "library" / "props"
        values = (
            [Prop.model_validate(self._read(path)) for path in sorted(root.glob("*.json"))]
            if root.exists()
            else []
        )
        return sorted(values, key=lambda item: item.name.casefold())

    def get_prop(self, user_id: str, series_reference: str, prop_id: str) -> Prop:
        """Get one prop and verify its series ownership."""
        series = self.get_series(user_id, series_reference)
        prop = Prop.model_validate(self._read(self._prop_path(user_id, series.id, prop_id)))
        if prop.series_id != series.id:
            raise NotFoundError("Prop does not belong to series")
        return prop

    def update_prop(
        self,
        user_id: str,
        series_reference: str,
        prop_id: str,
        changes: dict[str, Any],
        changelog: str = "Updated prop",
    ) -> Prop:
        """Update a prop and append an immutable version."""
        current = self.get_prop(user_id, series_reference, prop_id)
        if {"id", "series_id", "current_version"}.intersection(changes):
            raise ValidationError("Immutable prop fields cannot be changed")
        if "name" in changes:
            validate_entity_name(str(changes["name"]))
        values = snapshot(current)
        values.update(changes)
        if "name" in changes:
            values["normalized_name"] = normalize_name(str(changes["name"]))
        values["current_version"] = current.current_version + 1
        updated = Prop.model_validate(values)
        self._write(self._prop_path(user_id, current.series_id, prop_id), updated)
        self._write(
            self._prop_path(user_id, current.series_id, prop_id).with_suffix("")
            / "versions"
            / f"{updated.current_version}.json",
            PropVersion(
                prop_id=prop_id,
                version=updated.current_version,
                changelog=changelog,
                snapshot=snapshot(updated),
                created_at=self.clock(),
            ),
        )
        return updated

    def prop_history(self, user_id: str, series_reference: str, prop_id: str) -> list[PropVersion]:
        """Return all prop revisions in ascending order."""
        self.get_prop(user_id, series_reference, prop_id)
        series = self.get_series(user_id, series_reference)
        root = self._prop_path(user_id, series.id, prop_id).with_suffix("") / "versions"
        return [
            PropVersion.model_validate(self._read(path))
            for path in sorted(root.glob("*.json"), key=lambda p: int(p.stem))
        ]

    def diff_prop(
        self,
        user_id: str,
        series_reference: str,
        prop_id: str,
        from_version: int,
        to_version: int,
    ) -> list[dict[str, str]]:
        """Return a diff between two prop revisions."""
        versions = {
            item.version: item for item in self.prop_history(user_id, series_reference, prop_id)
        }
        if from_version not in versions or to_version not in versions:
            raise NotFoundError("Prop version not found")
        return diff_values(versions[from_version].snapshot, versions[to_version].snapshot)

    def rollback_prop(
        self, user_id: str, series_reference: str, prop_id: str, version: int
    ) -> Prop:
        """Restore a prop revision as a new current revision."""
        versions = {
            item.version: item for item in self.prop_history(user_id, series_reference, prop_id)
        }
        if version not in versions:
            raise NotFoundError("Prop version not found")
        current = self.get_prop(user_id, series_reference, prop_id)
        values = versions[version].snapshot
        values.update(
            {
                "id": current.id,
                "series_id": current.series_id,
                "current_version": current.current_version + 1,
            }
        )
        restored = Prop.model_validate(values)
        self._write(self._prop_path(user_id, current.series_id, prop_id), restored)
        self._write(
            self._prop_path(user_id, current.series_id, prop_id).with_suffix("")
            / "versions"
            / f"{restored.current_version}.json",
            PropVersion(
                prop_id=prop_id,
                version=restored.current_version,
                changelog=f"Rollback to version {version}",
                snapshot=snapshot(restored),
                created_at=self.clock(),
            ),
        )
        return restored

    def remove_prop(self, user_id: str, series_reference: str, prop_id: str) -> None:
        """Remove a prop and its version directory."""
        prop = self.get_prop(user_id, series_reference, prop_id)
        path = self._prop_path(user_id, prop.series_id, prop.id)
        path.unlink()
        import shutil

        shutil.rmtree(path.with_suffix(""), ignore_errors=True)

    def append_continuity(
        self, user_id: str, series_reference: str, entry: ContinuityEntry
    ) -> ContinuityEntry:
        "Perform the append continuity operation."
        series = self.get_series(user_id, series_reference)
        if entry.series_id != series.id:
            raise ValidationError("Continuity entry belongs to another series")
        self.workspace._validate_id(entry.id, "continuity")
        path = self.workspace.series_dir(user_id, series.id) / "continuity" / f"{entry.id}.json"
        self._write(path, entry)
        return entry

    def list_continuity(self, user_id: str, series_reference: str) -> list[ContinuityEntry]:
        "Return continuity."
        series = self.get_series(user_id, series_reference)
        root = self.workspace.series_dir(user_id, series.id) / "continuity"
        return (
            [
                ContinuityEntry.model_validate(self._read(path))
                for path in sorted(root.glob("*.json"), key=lambda p: p.name)
            ]
            if root.exists()
            else []
        )

    def _episode_path(self, user_id: str, series_id: str, episode_id: str) -> Path:
        return self.workspace.episode_dir(user_id, series_id, episode_id) / "episode.json"

    def create_episode(self, episode: Episode) -> Episode:
        "Persist the episode operation."
        self.get_series(episode.user_id, episode.series_id)
        self._write(self._episode_path(episode.user_id, episode.series_id, episode.id), episode)
        return episode

    def get_episode(self, user_id: str, series_reference: str, episode_id: str) -> Episode:
        "Return episode."
        series = self.get_series(user_id, series_reference)
        episode = Episode.model_validate(
            self._read(self._episode_path(user_id, series.id, episode_id))
        )
        if episode.user_id != user_id or episode.series_id != series.id:
            raise NotFoundError("Episode not found")
        return episode

    def save_episode(self, episode: Episode) -> None:
        "Persist the episode operation."
        self._write(self._episode_path(episode.user_id, episode.series_id, episode.id), episode)

    def list_episodes(self, user_id: str, series_reference: str) -> list[Episode]:
        "Return episodes."
        series = self.get_series(user_id, series_reference)
        root = self.workspace.series_dir(user_id, series.id) / "episodes"
        result: list[Episode] = []
        for path in sorted(root.glob("*/episode.json")):
            result.append(Episode.model_validate(self._read(path)))
        return result

    def export_snapshot(self, user_id: str, series_reference: str) -> dict[str, Any]:
        """Collect all portable Series Memory records into one JSON value."""
        series = self.get_series(user_id, series_reference)
        result: dict[str, Any] = {
            "schema_version": 1,
            "series": snapshot(series),
            "series_versions": [snapshot(v) for v in self.series_history(user_id, series.id)],
            "characters": [snapshot(x) for x in self.list_characters(user_id, series.id)],
            "character_versions": [
                snapshot(v)
                for c in self.list_characters(user_id, series.id)
                for v in self.character_history(user_id, series.id, c.id)
            ],
            "voices": [snapshot(x) for x in self.list_voices(user_id, series.id)],
            "voice_versions": [
                snapshot(v)
                for p in self.list_voices(user_id, series.id)
                for v in self.voice_history(user_id, series.id, p.id)
            ],
            "presets": [snapshot(x) for x in self.list_presets(user_id, series.id)],
            "preset_versions": [
                snapshot(v)
                for p in self.list_presets(user_id, series.id)
                for v in self.preset_history(user_id, series.id, p.id)
            ],
            "locations": [snapshot(x) for x in self.list_locations(user_id, series.id)],
            "location_versions": [
                snapshot(v)
                for item in self.list_locations(user_id, series.id)
                for v in self.location_history(user_id, series.id, item.id)
            ],
            "props": [snapshot(x) for x in self.list_props(user_id, series.id)],
            "prop_versions": [
                snapshot(v)
                for item in self.list_props(user_id, series.id)
                for v in self.prop_history(user_id, series.id, item.id)
            ],
            "continuity": [snapshot(x) for x in self.list_continuity(user_id, series.id)],
            "episodes": [snapshot(x) for x in self.list_episodes(user_id, series.id)],
            "assets": [],
        }
        asset_root = self.workspace.ensure_user_dir(user_id) / "library" / "assets"
        for path in sorted(asset_root.glob("*/*.json")):
            try:
                asset = Asset.model_validate(self._read(path))
            except (ValidationError, NotFoundError):
                continue
            if asset.series_id == series.id:
                result["assets"].append(snapshot(asset))
        return result

    def import_snapshot(self, user_id: str, payload: dict[str, Any]) -> Series:
        """Validate and persist a portable payload into a new user workspace.

        No pickle, dynamic import, or executable content is accepted.  Every ID
        is checked before it becomes a filename.
        """
        if not isinstance(payload, dict):
            raise ValidationError("Series payload must be an object")
        if payload.get("schema_version") != 1:
            raise ValidationError("Unsupported series payload schema")
        try:
            series = Series.model_validate(payload["series"]).model_copy(
                update={"user_id": user_id}
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError(f"Invalid series payload: {exc}") from exc
        self.workspace._validate_id(series.id, "series")
        asset_values = payload.get("assets", [])
        if not isinstance(asset_values, list):
            raise ValidationError("assets must be a list")
        for value in asset_values:
            if not isinstance(value, dict):
                raise ValidationError("assets entries must be objects")
            asset = Asset.model_validate(value)
            if asset.series_id != series.id:
                raise ValidationError("Asset series ID mismatch")
            self.workspace._validate_id(asset.id, "asset")

        # Validate the complete payload before creating any files.  In
        # particular, an imported record must never point at another series.
        record_specs: list[tuple[str, Any, str]] = [
            ("characters", Character, "id"),
            ("voices", VoiceProfile, "id"),
            ("presets", EffectPreset, "id"),
            ("locations", Location, "id"),
            ("props", Prop, "id"),
            ("continuity", ContinuityEntry, "id"),
            ("episodes", Episode, "id"),
        ]
        for collection, model, id_field in record_specs:
            values = payload.get(collection, [])
            if not isinstance(values, list):
                raise ValidationError(f"{collection} must be a list")
            for value in values:
                if not isinstance(value, dict):
                    raise ValidationError(f"{collection} entries must be objects")
                record = model.model_validate(value)
                if record.series_id != series.id:
                    raise ValidationError(f"{collection} series ID mismatch")
                self.workspace._validate_id(str(getattr(record, id_field)), collection)
        version_specs: list[tuple[str, Any, str]] = [
            ("series_versions", SeriesVersion, "series_id"),
            ("character_versions", CharacterVersion, "character_id"),
            ("voice_versions", VoiceProfileVersion, "profile_id"),
            ("preset_versions", EffectPresetVersion, "preset_id"),
            ("location_versions", LocationVersion, "location_id"),
            ("prop_versions", PropVersion, "prop_id"),
        ]
        for collection, model, id_field in version_specs:
            values = payload.get(collection, [])
            if not isinstance(values, list):
                raise ValidationError(f"{collection} must be a list")
            for value in values:
                if not isinstance(value, dict):
                    raise ValidationError(f"{collection} entries must be objects")
                version = model.model_validate(value)
                self.workspace._validate_id(str(getattr(version, id_field)), collection)
                if collection == "series_versions":
                    if version.series_id != series.id:
                        raise ValidationError("Series version ID mismatch")
                elif version.snapshot.get("series_id") not in (None, series.id):
                    raise ValidationError(f"{collection} series ID mismatch")

        self.workspace.ensure_series_dir(user_id, series.id)
        self._write(self._series_path(user_id, series.id), series)
        self._write(
            self.workspace.series_dir(user_id, series.id) / "bible" / "series_bible.json",
            series.bible,
        )
        self._write(
            self.workspace.series_dir(user_id, series.id) / "bible" / "series_version_1.json",
            SeriesVersion(
                series_id=series.id,
                version=1,
                changelog="Imported series",
                snapshot=snapshot(series),
                created_at=self.clock(),
            ),
        )
        for value in payload.get("series_versions", []):
            version = SeriesVersion.model_validate(value)
            self._write(
                self.workspace.series_dir(user_id, series.id)
                / "bible"
                / f"series_version_{version.version}.json",
                version,
            )
        # Index history by entity ID and version so no versions are lost.
        character_versions_by_id: dict[str, list[dict[str, Any]]] = {}
        for value in payload.get("character_versions", []):
            character_versions_by_id.setdefault(value["character_id"], []).append(value)
        for value in payload.get("characters", []):
            character = Character.model_validate(value)
            self.workspace._validate_id(character.id, "character")
            if character.series_id != series.id:
                raise ValidationError("Character series ID mismatch")
            self._write(self._character_path(user_id, series.id, character.id), character)
            for version_data in character_versions_by_id.get(character.id, []):
                character_version = CharacterVersion.model_validate(version_data)
                self._write(
                    self._character_path(user_id, series.id, character.id).with_suffix("")
                    / "versions"
                    / f"{character_version.version}.json",
                    character_version,
                )
            if not character_versions_by_id.get(character.id):
                self._write(
                    self._character_path(user_id, series.id, character.id).with_suffix("")
                    / "versions"
                    / "1.json",
                    CharacterVersion(
                        character_id=character.id,
                        version=character.current_version,
                        changelog="Imported character",
                        snapshot=snapshot(character),
                        created_at=self.clock(),
                    ),
                )
        voice_versions: dict[str, list[dict[str, Any]]] = {}
        for value in payload.get("voice_versions", []):
            voice_versions.setdefault(value["profile_id"], []).append(value)
        for value in payload.get("voices", []):
            profile = VoiceProfile.model_validate(value)
            self.workspace._validate_id(profile.id, "voice")
            self._write(self._voice_path(user_id, series.id, profile.id), profile)
            for version_data in voice_versions.get(profile.id, []):
                voice_version = VoiceProfileVersion.model_validate(version_data)
                self._write(
                    self._voice_path(user_id, series.id, profile.id).with_suffix("")
                    / "versions"
                    / f"{voice_version.version}.json",
                    voice_version,
                )
            if not voice_versions.get(profile.id):
                self._write(
                    self._voice_path(user_id, series.id, profile.id).with_suffix("")
                    / "versions"
                    / "1.json",
                    VoiceProfileVersion(
                        profile_id=profile.id,
                        version=profile.current_version,
                        changelog="Imported voice",
                        snapshot=snapshot(profile),
                        created_at=self.clock(),
                    ),
                )
        preset_versions: dict[str, list[dict[str, Any]]] = {}
        for value in payload.get("preset_versions", []):
            preset_versions.setdefault(value["preset_id"], []).append(value)
        for value in payload.get("presets", []):
            preset = EffectPreset.model_validate(value)
            self.workspace._validate_id(preset.id, "preset")
            self._write(self._preset_path(user_id, series.id, preset.id), preset)
            for version_data in preset_versions.get(preset.id, []):
                preset_version = EffectPresetVersion.model_validate(version_data)
                self._write(
                    self._preset_path(user_id, series.id, preset.id).with_suffix("")
                    / "versions"
                    / f"{preset_version.version}.json",
                    preset_version,
                )
            if not preset_versions.get(preset.id):
                self._write(
                    self._preset_path(user_id, series.id, preset.id).with_suffix("")
                    / "versions"
                    / "1.json",
                    EffectPresetVersion(
                        preset_id=preset.id,
                        version=preset.current_version,
                        changelog="Imported preset",
                        snapshot=snapshot(preset),
                        created_at=self.clock(),
                    ),
                )
        location_versions_by_id: dict[str, list[dict[str, Any]]] = {}
        for value in payload.get("location_versions", []):
            location_versions_by_id.setdefault(value["location_id"], []).append(value)
        for value in payload.get("locations", []):
            location = Location.model_validate(value)
            self._write(self._location_path(user_id, series.id, location.id), location)
            versions = location_versions_by_id.get(location.id, [])
            for version_data in versions:
                version = LocationVersion.model_validate(version_data)
                self._write(
                    self._location_path(user_id, series.id, location.id).with_suffix("")
                    / "versions"
                    / f"{version.version}.json",
                    version,
                )
            if not versions:
                self._write(
                    self._location_path(user_id, series.id, location.id).with_suffix("")
                    / "versions"
                    / "1.json",
                    LocationVersion(
                        location_id=location.id,
                        version=location.current_version,
                        changelog="Imported location",
                        snapshot=snapshot(location),
                        created_at=self.clock(),
                    ),
                )
        prop_versions_by_id: dict[str, list[dict[str, Any]]] = {}
        for value in payload.get("prop_versions", []):
            prop_versions_by_id.setdefault(value["prop_id"], []).append(value)
        for value in payload.get("props", []):
            prop = Prop.model_validate(value)
            self._write(self._prop_path(user_id, series.id, prop.id), prop)
            versions = prop_versions_by_id.get(prop.id, [])
            for version_data in versions:
                version = PropVersion.model_validate(version_data)
                self._write(
                    self._prop_path(user_id, series.id, prop.id).with_suffix("")
                    / "versions"
                    / f"{version.version}.json",
                    version,
                )
            if not versions:
                self._write(
                    self._prop_path(user_id, series.id, prop.id).with_suffix("")
                    / "versions"
                    / "1.json",
                    PropVersion(
                        prop_id=prop.id,
                        version=prop.current_version,
                        changelog="Imported prop",
                        snapshot=snapshot(prop),
                        created_at=self.clock(),
                    ),
                )
        for value in payload.get("continuity", []):
            entry = ContinuityEntry.model_validate(value)
            self.workspace._validate_id(entry.id, "continuity")
            self._write(
                self.workspace.series_dir(user_id, series.id) / "continuity" / f"{entry.id}.json",
                entry,
            )
        for value in payload.get("episodes", []):
            episode = Episode.model_validate(value).model_copy(update={"user_id": user_id})
            self.workspace._validate_id(episode.id, "episode")
            self._write(self._episode_path(user_id, series.id, episode.id), episode)
        return series
