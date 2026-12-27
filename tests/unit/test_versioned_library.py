from __future__ import annotations

from pathlib import Path

import pytest

from toonforge.core.errors import ValidationError
from toonforge.library.bundle import SeriesBundleService
from toonforge.library.repository import LibraryRepository
from toonforge.storage.workspace import Workspace


def test_series_location_and_prop_version_workflows(repository, series_env) -> None:
    user, series = series_env
    updated_series = repository.update_series(
        user.id,
        series.id,
        {"bible": series.bible.model_copy(update={"logline": "A new logline"})},
        "Revised premise",
    )
    assert updated_series.current_version == 2
    assert len(repository.series_history(user.id, series.id)) == 2
    assert repository.diff_series(user.id, series.id, 1, 2)
    restored_series = repository.rollback_series(user.id, series.id, 1)
    assert restored_series.bible.logline == series.bible.logline
    assert restored_series.current_version == 3

    location = repository.add_location(user.id, series.id, "Park", description="old")
    repository.update_location(user.id, series.id, location.id, {"description": "new"})
    assert len(repository.location_history(user.id, series.id, location.id)) == 2
    assert repository.diff_location(user.id, series.id, location.id, 1, 2)
    assert repository.rollback_location(user.id, series.id, location.id, 1).description == "old"

    prop = repository.add_prop(user.id, series.id, "Ring", description="old")
    repository.update_prop(user.id, series.id, prop.id, {"description": "new"})
    assert len(repository.prop_history(user.id, series.id, prop.id)) == 2
    assert repository.diff_prop(user.id, series.id, prop.id, 1, 2)
    assert repository.rollback_prop(user.id, series.id, prop.id, 1).description == "old"


def test_bundle_preserves_series_location_and_prop_histories(
    repository, series_env, tmp_path: Path
) -> None:
    user, series = series_env
    repository.update_series(
        user.id, series.id, {"bible": series.bible.model_copy(update={"tone": "bold"})}
    )
    location = repository.add_location(user.id, series.id, "Park")
    repository.update_location(user.id, series.id, location.id, {"description": "v2"})
    prop = repository.add_prop(user.id, series.id, "Ring")
    repository.update_prop(user.id, series.id, prop.id, {"description": "v2"})
    source = SeriesBundleService(repository).export(
        user.id, series.id, tmp_path / "versioned.toonseries"
    )
    other_workspace = Workspace(tmp_path / "other").ensure()
    other = LibraryRepository(other_workspace)
    imported = SeriesBundleService(other).import_bundle(user.id, source)
    assert len(other.series_history(user.id, imported.id)) == 2
    assert len(other.location_history(user.id, imported.id, location.id)) == 2
    assert len(other.prop_history(user.id, imported.id, prop.id)) == 2


def test_import_rejects_cross_series_record_before_writing(tmp_path: Path) -> None:
    first_workspace = Workspace(tmp_path / "first").ensure()
    first = LibraryRepository(first_workspace)
    from toonforge.accounts.service import AccountService
    from toonforge.core.models import SeriesBible

    user = AccountService(first_workspace).register("version-user", "abcdefghijkl1")
    series = first.create_series(user.id, "Safe", SeriesBible(title="Safe"))
    first.add_location(user.id, series.id, "Park")
    payload = first.export_snapshot(user.id, series.id)
    payload["locations"][0]["series_id"] = "series_other"
    second_workspace = Workspace(tmp_path / "second").ensure()
    second = LibraryRepository(second_workspace)
    with pytest.raises(ValidationError):
        second.import_snapshot(user.id, payload)
    assert not (second_workspace.root / "users" / user.id / "series" / series.id).exists()
