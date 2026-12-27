from __future__ import annotations

from datetime import datetime, timedelta, timezone

from toonforge.accounts.service import AccountService
from toonforge.core.models import Episode, ResolvedContext, SeriesBible
from toonforge.jobs.engine import JobEngine
from toonforge.jobs.pipeline import Pipeline, Stage


def _setup(workspace, repository, registry):
    account = AccountService(workspace)
    user = account.register("control-user", "abcdefghijkl1")
    series = repository.create_series(user.id, "Control", SeriesBible(title="Control"))
    context = ResolvedContext(series_id=series.id, series_name=series.name, bible=series.bible)
    episode = Episode(
        id="ep_control",
        user_id=user.id,
        series_id=series.id,
        name="Control",
        prompt="x",
        resolved_context=context,
    )
    repository.create_episode(episode)
    return user, series, episode


def test_cancel_and_time_budget(workspace, repository, registry) -> None:
    user, series, episode = _setup(workspace, repository, registry)
    engine = JobEngine(workspace, repository, registry)
    engine.register_pipeline(
        Pipeline("control", [Stage("one", handler=lambda ctx: {"one": {}}, outputs=("one",))])
    )
    job = engine.create_job(episode.id, user.id, series.id, pipeline="control")
    engine.request_cancel(user.id, series.id, episode.id)
    # A new run is a resume operation and must still honor a pending cancellation.
    assert engine.run(user.id, series.id, episode.id).status == "cancelled"
    job.cancellation_requested = False
    job.time_budget_seconds = 1
    job.started_at = datetime.now(timezone.utc) - timedelta(seconds=2)
    from toonforge.storage.atomic import atomic_write_json

    atomic_write_json(
        workspace.episode_dir(user.id, series.id, episode.id) / "logs" / "job.json",
        job.model_dump(mode="json"),
    )
    assert engine.run(user.id, series.id, episode.id).status == "paused"
