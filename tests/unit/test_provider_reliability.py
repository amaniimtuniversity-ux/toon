from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from toonforge.core.events import EventBus
from toonforge.core.models import Capability, ProviderSpec, RateLimitSpec
from toonforge.providers.reliability import ProviderRunner, RetryPolicy


def _spec(name: str, *, rate_limit: RateLimitSpec | None = None) -> ProviderSpec:
    return ProviderSpec(
        name=name,
        capabilities=[Capability.TEXT],
        rate_limit=rate_limit or RateLimitSpec(requests_per_minute=60000, burst=100),
    )


def test_timeout_fallback_provenance_and_redaction(tmp_path: Path) -> None:
    release = threading.Event()
    log = tmp_path / "calls.jsonl"
    events = EventBus()
    fallback_events = []
    events.subscribe("provider.fallback", fallback_events.append)
    runner = ProviderRunner(
        events=events,
        retry=RetryPolicy(max_retries=0, jitter=False),
        timeout_seconds=0.01,
        call_log=log,
        sleeper=lambda _: None,
    )

    def operation(name: str) -> str:
        if name == "slow":
            release.wait(2)
            return "slow"
        return "ok"

    try:
        result = runner.execute(
            Capability.TEXT,
            [_spec("slow"), _spec("good")],
            operation,
            idempotency_key="request-1",
            asset_id="asset-1",
            input_hash="input-hash",
            metadata={"api_key": "secret"},
        )
    finally:
        release.set()
    assert result == "ok"
    time.sleep(0.02)
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert records[0]["status"] == "failed"
    assert "timeout" in records[0]["error"]
    assert records[1]["status"] == "succeeded"
    assert records[1]["fallback_from"] == "slow"
    assert records[1]["asset_id"] == "asset-1"
    assert records[1]["input_hash"] == "input-hash"
    assert "secret" not in log.read_text(encoding="utf-8")
    assert fallback_events


def test_idempotent_replay_does_not_repeat_operation() -> None:
    runner = ProviderRunner(retry=RetryPolicy(max_retries=0, jitter=False))
    calls = []

    def operation(name: str) -> str:
        calls.append(name)
        return "value"

    specs = [_spec("good")]
    assert (
        runner.execute(Capability.TEXT, specs, operation, idempotency_key="same-request") == "value"
    )
    assert (
        runner.execute(Capability.TEXT, specs, operation, idempotency_key="same-request") == "value"
    )
    assert calls == ["good"]
    runner.execute(Capability.TEXT, specs, operation, idempotency_key="different-request")
    assert calls == ["good", "good"]


def test_rate_limit_falls_back_and_emits_provenance_event() -> None:
    events = EventBus()
    fallbacks = []
    events.subscribe("provider.fallback", fallbacks.append)
    runner = ProviderRunner(
        events=events,
        retry=RetryPolicy(max_retries=0, jitter=False),
        sleeper=lambda _: None,
    )
    limited = _spec("limited", rate_limit=RateLimitSpec(requests_per_minute=60, burst=1))
    specs = [limited, _spec("good")]

    def operation(name: str) -> str:
        return name

    assert runner.execute(Capability.TEXT, specs, operation, idempotency_key="one") == "limited"
    assert runner.execute(Capability.TEXT, specs, operation, idempotency_key="two") == "good"
    assert fallbacks[-1].data["from"] == "limited"
