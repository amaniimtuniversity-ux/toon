from __future__ import annotations

from pathlib import Path

import pytest

from toonforge.core.errors import ValidationError
from toonforge.core.events import EventBus
from toonforge.core.models import Job, ProvenanceRecord
from toonforge.core.paths import safe_relative_path
from toonforge.jobs.checkpoints import CheckpointStore
from toonforge.jobs.context import StageContext
from toonforge.library.voices import VoiceService
from toonforge.storage.cache import ContentAddressedCache
from toonforge.storage.provenance import AssetStore


@pytest.mark.parametrize("value", ["../escape", "/etc/passwd", "C:\\escape", "\\rooted", "a\\b"])
def test_unsafe_relative_paths_are_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        safe_relative_path(value)


def test_account_export_rejects_symlinks(accounts, tmp_path: Path) -> None:
    user = accounts.register("symlink-user", "abcdefghijkl1")
    token = accounts.create_session(user.id)
    user_dir = accounts.workspace.user_dir(user.id)
    external = tmp_path / "external.txt"
    external.write_text("do not export", encoding="utf-8")
    try:
        (user_dir / "linked.txt").symlink_to(external)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable on this platform")
    with pytest.raises(ValidationError):
        accounts.delete_user(token, tmp_path / "export.zip")
    assert not (tmp_path / "export.zip").exists() or external.read_text() == "do not export"
    assert accounts.whoami(token).id == user.id


def test_stage_artifact_and_asset_paths_cannot_escape(
    workspace, repository, registry, series_env
) -> None:
    user, series = series_env
    job = Job(
        id="job_security",
        user_id=user.id,
        series_id=series.id,
        episode_id="episode_security",
    )
    context = StageContext(
        job=job,
        workspace=workspace,
        repository=repository,
        registry=registry,
        events=EventBus(),
        checkpoints=CheckpointStore(workspace, user.id, series.id, job.episode_id),
        cache=ContentAddressedCache(workspace),
    )
    with pytest.raises(ValidationError):
        context.write_json("../escape.json", {"bad": True})
    with pytest.raises(ValidationError):
        AssetStore(workspace).save(
            user.id,
            b"data",
            provenance=ProvenanceRecord(provider="mock", model="test"),
            extension="/../../escape",
        )


def test_entity_names_and_candidate_ids_are_path_safe(repository, series_env) -> None:
    user, series = series_env
    for name in ("../escape", "a/b", "a\\b", "line\nbreak"):
        with pytest.raises(ValidationError):
            repository.add_character(user.id, series.id, name)
        with pytest.raises(ValidationError):
            repository.add_location(user.id, series.id, name)
        with pytest.raises(ValidationError):
            repository.add_prop(user.id, series.id, name)
    with pytest.raises(ValidationError):
        VoiceService(repository).reject(user.id, series.id, "../outside")
