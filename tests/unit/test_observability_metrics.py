from __future__ import annotations

from toonforge.core.events import EventBus
from toonforge.observability import MetricsRecorder


def test_instance_metrics_tracing_and_redaction() -> None:
    events = EventBus()
    first = MetricsRecorder(events)
    second = MetricsRecorder()
    first.increment("jobs.completed", 2)
    first.gauge("jobs.active", 1)
    first.trace("provider", {"api_key": "secret", "model": "mock"})
    events.publish("provider.call", {"token": "secret", "provider": "mock"})
    snapshot = first.snapshot()
    assert snapshot["counters"] == {"jobs.completed": 2, "event.provider.call": 1}
    assert snapshot["gauges"] == {"jobs.active": 1}
    assert snapshot["traces"][0]["data"] == {"api_key": "[REDACTED]", "model": "mock"}
    assert snapshot["traces"][1]["data"]["token"] == "[REDACTED]"
    snapshot["counters"]["jobs.completed"] = 100
    assert first.snapshot()["counters"]["jobs.completed"] == 2
    assert second.snapshot() == {"counters": {}, "gauges": {}, "traces": []}
