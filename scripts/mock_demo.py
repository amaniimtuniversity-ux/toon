"""Run a small, deterministic mock episode for hosted quickstart notebooks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from toonforge.accounts.service import AccountService
from toonforge.core.errors import JobError
from toonforge.core.models import Episode, SeriesBible
from toonforge.jobs.engine import JobEngine
from toonforge.jobs.episode import build_mock_episode_pipeline
from toonforge.library.repository import LibraryRepository
from toonforge.library.resolver import EntityResolver
from toonforge.providers.mock import build_mock_registry
from toonforge.providers.registry import ProviderRegistry
from toonforge.storage.workspace import Workspace


def run_mock_demo(workspace: Path) -> dict[str, Any]:
    """Create or resume one notebook episode using only deterministic mocks."""
    ws = Workspace(workspace).ensure()
    accounts = AccountService(ws)
    user = accounts.get_or_create_solo_user()
    repository = LibraryRepository(ws)
    series = next(
        (
            item
            for item in repository.list_series(user.id)
            if item.normalized_name == "notebook demo"
        ),
        None,
    )
    if series is None:
        series = repository.create_series(
            user.id, "Notebook Demo", SeriesBible(title="Notebook Demo")
        )
    if not repository.list_characters(user.id, series.id):
        repository.add_character(
            user.id,
            series.id,
            "Chintu",
            aliases=["चिंटू"],
            languages=["hi", "en"],
        )
    prompt = "चिंटू goes to the park"
    resolved = EntityResolver(repository).resolve(user.id, series.id, prompt)
    if resolved.context is None:
        raise RuntimeError(resolved.message or "The notebook demo could not resolve Chintu")
    episode = next(
        (
            item
            for item in repository.list_episodes(user.id, series.id)
            if item.id == "notebook-demo"
        ),
        None,
    )
    if episode is None:
        episode = Episode(
            id="notebook-demo",
            user_id=user.id,
            series_id=series.id,
            name="Notebook mock demo",
            prompt=prompt,
            resolved_context=resolved.context,
            entity_versions=resolved.context.pinned_versions,
        )
        repository.create_episode(episode)

    registry = ProviderRegistry()
    build_mock_registry(registry)
    engine = JobEngine(ws, repository, registry)
    engine.register_pipeline(build_mock_episode_pipeline(ws, repository, registry))
    try:
        engine.load_job(user.id, series.id, episode.id)
    except JobError:
        engine.create_job(
            episode.id,
            user.id,
            series.id,
            inputs={
                "resolved_context": resolved.context.model_dump(mode="json"),
                "prompt": prompt,
                "context_hash": "notebook-mock-demo",
            },
        )
    job = engine.run(user.id, series.id, episode.id, resume=True)
    if job.status != "completed":
        raise RuntimeError(f"Notebook mock demo ended at {job.status}/{job.current_stage}")
    return {
        "status": job.status,
        "stage": job.current_stage,
        "video": job.outputs.get("final", {}).get("video", "render/final.mp4"),
        "provider": "mock",
        "episode_id": episode.id,
    }
