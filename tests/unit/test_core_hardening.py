from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import jsonschema
import pytest

from toonforge.accounts.service import AccountService
from toonforge.config.schema import ProviderPreference
from toonforge.core.errors import ValidationError
from toonforge.core.events import EventBus
from toonforge.core.models import (
    Capability,
    Episode,
    HardwareProfileName,
    Job,
    ProviderKind,
    ProviderSpec,
    ResolvedContext,
    SeriesBible,
)
from toonforge.env.hardware import HardwareInfo
from toonforge.jobs.checkpoints import CheckpointStore
from toonforge.jobs.context import StageContext
from toonforge.jobs.engine import (
    COLAB_TIME_BUDGET_SECONDS,
    KAGGLE_TIME_BUDGET_SECONDS,
    JobEngine,
)
from toonforge.jobs.pipeline import Pipeline, Stage
from toonforge.providers.mock import MockProvider
from toonforge.providers.registry import ProviderRegistry
from toonforge.providers.reliability import ModelManager
from toonforge.providers.resolver import ProviderResolver
from toonforge.storage.cache import ContentAddressedCache


def test_model_eviction_calls_unload() -> None:
    class Model:
        def __init__(self) -> None:
            self.unloaded = False

        def unload(self) -> None:
            self.unloaded = True

    manager = ModelManager(10)
    first = Model()
    second = Model()
    manager.acquire("first", lambda: (first, 6))
    manager.acquire("second", lambda: (second, 6))
    assert first.unloaded is True
    assert manager.loaded() == ["second"]


def test_mock_text_validates_schema_and_fails_closed() -> None:
    provider = MockProvider()
    schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "minLength": 5, "maxLength": 8},
            "count": {"type": "integer", "minimum": 2, "maximum": 3},
        },
        "required": ["title", "count"],
        "additionalProperties": False,
    }
    value = provider.generate_text("hello", schema)
    jsonschema.validate(value, schema)
    assert 5 <= len(value["title"]) <= 8
    assert 2 <= value["count"] <= 3
    with pytest.raises(ValidationError):
        provider.generate_text(
            "bad",
            {
                "type": "object",
                "properties": {"value": {"type": "string", "pattern": "^a+$"}},
                "required": ["value"],
            },
        )


def test_resolver_preferences_order_and_disable() -> None:
    registry = ProviderRegistry()
    local = ProviderSpec(
        name="local",
        capabilities=[Capability.TEXT],
        kind=ProviderKind.LOCAL,
    )
    remote = ProviderSpec(
        name="remote",
        capabilities=[Capability.TEXT],
        kind=ProviderKind.API,
    )
    mock = ProviderSpec(name="mock", capabilities=[Capability.TEXT], kind=ProviderKind.MOCK)
    registry.register_instance(local, object())
    registry.register_instance(remote, object())
    registry.register_instance(mock, object())
    hardware = HardwareInfo(
        platform="Linux",
        ram_gb=16,
        disk_gb=100,
        internet=True,
        profile=HardwareProfileName.STANDARD,
    )
    result = ProviderResolver(registry, hardware).resolve(
        Capability.TEXT,
        preferences=[
            ProviderPreference(provider="local", enabled=True),
            ProviderPreference(provider="remote", enabled=False),
        ],
    )
    assert result.chain[0].name == "local"
    assert "remote" not in [spec.name for spec in result.chain]
    remote_choice = next(choice for choice in result.choices if choice.spec.name == "remote")
    assert remote_choice.feasible is False
    assert "disabled by provider preference" in remote_choice.reason
    assert "enabled preference rank 1" in result.explanation


def test_engine_cache_identity_covers_provider_version_and_parameters(
    workspace, repository, registry
) -> None:
    engine = JobEngine(workspace, repository, registry)
    job = Job(
        id="job_cache",
        user_id="user",
        series_id="series",
        episode_id="episode",
        inputs={"prompt": "one"},
    )
    stage = Stage(
        "generate",
        handler=lambda ctx: {"value": {}},
        provider="provider-a",
        model_version="v1",
        parameters={"temperature": 0},
    )
    original = engine.cache_key_for(stage, "pipeline", job)
    assert original != engine.cache_key_for(replace(stage, provider="provider-b"), "pipeline", job)
    assert original != engine.cache_key_for(replace(stage, model_version="v2"), "pipeline", job)
    assert original != engine.cache_key_for(
        replace(stage, parameters={"temperature": 1}), "pipeline", job
    )
    assert original != engine.cache_key_for(
        stage, "pipeline", job.model_copy(update={"inputs": {"prompt": "two"}})
    )


def test_stage_progress_contains_item_percent_and_eta(workspace, repository, registry) -> None:
    bus = EventBus()
    seen = []
    bus.subscribe("job.progress", seen.append)
    user_id = "12345678-1234-5678-1234-567812345678"
    job = Job(id="job_progress", user_id=user_id, series_id="s", episode_id="e")
    context = StageContext(
        job=job,
        workspace=workspace,
        repository=repository,
        registry=registry,
        events=bus,
        checkpoints=CheckpointStore(workspace, user_id, "s", "e"),
        cache=ContentAddressedCache(workspace),
        stage_index=0,
        stage_count=2,
        stage_started_at=datetime.now(timezone.utc) - timedelta(seconds=2),
    )
    payload = context.progress(1, 2, "scene-1")
    assert payload["percent"] == 25.0
    assert payload["item"] == "scene-1"
    assert payload["eta_seconds"] is not None
    assert seen[0].data["eta_seconds"] == payload["eta_seconds"]


def _control_episode(workspace, repository):
    account = AccountService(workspace)
    user = account.register("control-user-2", "abcdefghijkl1")
    series = repository.create_series(user.id, "Control 2", SeriesBible(title="Control 2"))
    context = ResolvedContext(series_id=series.id, series_name=series.name, bible=series.bible)
    episode = Episode(
        id="episode_control_2",
        user_id=user.id,
        series_id=series.id,
        name="Control 2",
        prompt="test",
        resolved_context=context,
    )
    repository.create_episode(episode)
    return user, series, episode


def test_midstage_cancellation_is_persistent(workspace, repository, registry) -> None:
    user, series, episode = _control_episode(workspace, repository)
    engine = JobEngine(workspace, repository, registry)

    def handler(ctx) -> dict:
        ctx.save_item("work", "before-cancel", {"ok": True})
        engine.request_cancel(user.id, series.id, episode.id)
        ctx.check_controls()
        return {"value": {}}

    engine.register_pipeline(
        Pipeline("control", [Stage("work", handler=handler, outputs=("value",))])
    )
    engine.create_job(episode.id, user.id, series.id, pipeline="control")
    result = engine.run(user.id, series.id, episode.id)
    assert result.status == "cancelled"
    assert engine.load_job(user.id, series.id, episode.id).cancellation_requested is True
    assert (
        workspace.episode_dir(user.id, series.id, episode.id)
        / "checkpoints/items/work/before-cancel.json"
    ).exists()


def test_midstage_time_budget_and_hosted_defaults(workspace, repository, registry) -> None:
    user, series, episode = _control_episode(workspace, repository)
    engine = JobEngine(workspace, repository, registry)

    def handler(ctx) -> dict:
        persistent = engine.load_job(user.id, series.id, episode.id)
        persistent.started_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        engine._save_job(persistent)
        ctx.check_controls()
        return {"value": {}}

    engine.register_pipeline(
        Pipeline("budget", [Stage("work", handler=handler, outputs=("value",))])
    )
    engine.create_job(episode.id, user.id, series.id, pipeline="budget", time_budget_seconds=1)
    assert engine.run(user.id, series.id, episode.id).status == "paused"
    colab = JobEngine(workspace, repository, registry, environ={"COLAB_GPU": "T4"})
    kaggle = JobEngine(
        workspace, repository, registry, environ={"KAGGLE_KERNEL_RUN_TYPE": "Interactive"}
    )
    assert colab.default_time_budget_seconds == COLAB_TIME_BUDGET_SECONDS
    assert kaggle.default_time_budget_seconds == KAGGLE_TIME_BUDGET_SECONDS
