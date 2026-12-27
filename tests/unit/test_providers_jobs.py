from __future__ import annotations

from pathlib import Path

import pytest

from toonforge.core.errors import CircuitOpenError, ProviderError, RateLimitError, ValidationError
from toonforge.core.events import EventBus
from toonforge.core.models import Capability, HardwareProfileName, ProviderResources, ProviderSpec
from toonforge.env.hardware import HardwareInfo
from toonforge.jobs.engine import JobEngine
from toonforge.jobs.pipeline import Pipeline, Stage
from toonforge.providers.registry import ProviderRegistry
from toonforge.providers.reliability import (
    CircuitBreaker,
    ModelManager,
    ProviderRunner,
    RetryPolicy,
    TokenBucket,
)
from toonforge.providers.resolver import ProviderResolver
from toonforge.storage.workspace import Workspace


def _hardware(**kwargs) -> HardwareInfo:
    values = dict(
        platform="Linux",
        ram_gb=16,
        disk_gb=100,
        internet=True,
        gpus=(),
        profile=HardwareProfileName.STANDARD,
    )
    values.update(kwargs)
    return HardwareInfo(**values)


def test_resolver_explanations_and_fallback() -> None:
    registry = ProviderRegistry()
    from toonforge.providers.mock import build_mock_registry

    build_mock_registry(registry)
    api = ProviderSpec(
        name="remote",
        capabilities=[Capability.TEXT],
        kind="api",
        requires_api_key=True,
        resources=ProviderResources(needs_internet=True),
    )
    local = ProviderSpec(
        name="local",
        capabilities=[Capability.TEXT],
        kind="local",
        resources=ProviderResources(needs_gpu=True, vram_gb=8),
    )
    registry.register_instance(api, object())
    registry.register_instance(local, object())
    resolver = ProviderResolver(registry, _hardware(internet=False), secret_getter=lambda _: None)
    result = resolver.resolve(Capability.TEXT)
    assert result.chain[-1].name.startswith("mock-")
    assert "internet is unavailable" in result.explanation
    assert any("needs a GPU" in choice.reason for choice in result.choices)


def test_retry_backoff_rate_limit_and_circuit_breaker() -> None:
    policy = RetryPolicy(max_retries=2, base_seconds=1, max_seconds=3, jitter=False)
    assert [policy.delay(i) for i in range(3)] == [1, 2, 3]
    clock = [0.0]
    bucket = TokenBucket(60, 1, clock=lambda: clock[0])
    bucket.acquire()
    with pytest.raises(RateLimitError):
        bucket.acquire()
    clock[0] = 1.0
    bucket.acquire()
    breaker = CircuitBreaker(failure_threshold=2, recovery_seconds=5, clock=lambda: clock[0])
    breaker.record_failure()
    breaker.record_failure()
    with pytest.raises(CircuitOpenError):
        breaker.before_call()
    clock[0] = 6.0
    breaker.before_call()
    breaker.record_success()
    assert breaker.opened_at is None


def test_provider_runner_fallback_and_redaction(tmp_path: Path) -> None:
    events = EventBus()
    log = tmp_path / "calls.jsonl"
    runner = ProviderRunner(
        events=events,
        retry=RetryPolicy(max_retries=0, jitter=False),
        call_log=log,
        sleeper=lambda _: None,
    )
    specs = [
        ProviderSpec(name="bad", capabilities=[Capability.TEXT]),
        ProviderSpec(name="good", capabilities=[Capability.TEXT]),
    ]

    def operation(name: str) -> str:
        if name == "bad":
            raise ProviderError("bad key")
        return "ok"

    assert runner.execute(Capability.TEXT, specs, operation, metadata={"api_key": "secret"}) == "ok"
    assert "secret" not in log.read_text()
    assert len(log.read_text().splitlines()) == 2


def test_model_manager_budget() -> None:
    manager = ModelManager(10)
    assert manager.acquire("a", lambda: ("A", 6)) == "A"
    assert manager.acquire("b", lambda: ("B", 6)) == "B"
    assert manager.loaded() == ["b"]
    manager.unload("b")
    assert manager.loaded() == []
    with pytest.raises(ProviderError):
        manager.acquire("huge", lambda: ("x", 11))


def test_dag_validation_and_atomic_resume(
    workspace: Workspace, repository, registry: ProviderRegistry
) -> None:
    from toonforge.core.models import Episode, ResolvedContext, SeriesBible

    user = repository.workspace.ensure_user_dir("12345678-1234-5678-1234-567812345678")
    del user
    # Use the normal repository series setup for a real job.
    from toonforge.accounts.service import AccountService

    account = AccountService(workspace)
    owner = account.register("job-user", "abcdefghijkl1")
    series = repository.create_series(owner.id, "Jobs", SeriesBible(title="Jobs"))
    context = ResolvedContext(series_id=series.id, series_name=series.name, bible=series.bible)
    episode = Episode(
        id="ep_jobs",
        user_id=owner.id,
        series_id=series.id,
        name="Job",
        prompt="test",
        resolved_context=context,
    )
    repository.create_episode(episode)
    calls: list[str] = []

    def first(ctx) -> dict:
        calls.append("first")
        ctx.save_item("first", "item", {"value": 1})
        return {"one": {"value": 1}}

    def second(ctx) -> dict:
        calls.append("second")
        return {"two": ctx.state["outputs"]["one"]}

    pipeline = Pipeline(
        "test",
        [
            Stage("first", handler=first, outputs=("one",)),
            Stage(
                "second", handler=second, outputs=("two",), depends_on=("first",), inputs=("one",)
            ),
        ],
    )
    engine = JobEngine(workspace, repository, registry)
    engine.register_pipeline(pipeline)
    engine.create_job(episode.id, owner.id, series.id, pipeline="test")
    assert engine.run(owner.id, series.id, episode.id).status == "completed"
    assert calls == ["first", "second"]
    assert engine.run(owner.id, series.id, episode.id).status == "completed"
    assert calls == ["first", "second"]
    with pytest.raises(ValidationError):
        Pipeline(
            "cycle",
            [
                Stage("a", handler=first, depends_on=("b",)),
                Stage("b", handler=second, depends_on=("a",)),
            ],
        ).ordered()


def test_job_resume_after_item_checkpoint(
    workspace: Workspace, repository, registry: ProviderRegistry
) -> None:
    from toonforge.accounts.service import AccountService
    from toonforge.core.models import Episode, ResolvedContext, SeriesBible

    account = AccountService(workspace)
    owner = account.register("resume-user", "abcdefghijkl1")
    series = repository.create_series(owner.id, "Resume", SeriesBible(title="Resume"))
    context = ResolvedContext(series_id=series.id, series_name=series.name, bible=series.bible)
    episode = Episode(
        id="ep_resume",
        user_id=owner.id,
        series_id=series.id,
        name="Resume",
        prompt="test",
        resolved_context=context,
    )
    repository.create_episode(episode)
    attempts = [0]

    def flaky(ctx) -> dict:
        attempts[0] += 1
        if attempts[0] == 1:
            ctx.save_item("flaky", "done", {"ok": True})
            raise RuntimeError("simulated crash")
        assert ctx.item_complete("flaky", "done")
        return {"done": {"ok": True}}

    engine = JobEngine(workspace, repository, registry)
    engine.register_pipeline(Pipeline("resume", [Stage("flaky", handler=flaky, outputs=("done",))]))
    engine.create_job(episode.id, owner.id, series.id, pipeline="resume")
    assert engine.run(owner.id, series.id, episode.id).status == "failed"
    assert engine.run(owner.id, series.id, episode.id).status == "completed"
    assert attempts[0] == 2
