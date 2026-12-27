"""Instance-scoped metrics and redacted tracing hooks."""

from __future__ import annotations

from typing import Any

from toonforge.config.secrets import redact
from toonforge.core.events import Event, EventBus


class MetricsRecorder:
    """Collect counters, gauges, and traces without process-global state."""

    def __init__(self, events: EventBus | None = None) -> None:
        self._counters: dict[str, float] = {}
        self._gauges: dict[str, float] = {}
        self._traces: list[dict[str, Any]] = []
        if events is not None:
            events.subscribe("*", self.record_event)

    def increment(self, name: str, amount: float = 1) -> None:
        """Increment a named counter."""
        self._counters[name] = self._counters.get(name, 0) + amount

    def gauge(self, name: str, value: float) -> None:
        """Set the latest value of a named gauge."""
        self._gauges[name] = value

    def trace(self, name: str, data: dict[str, Any] | None = None) -> None:
        """Append a trace entry with recursively redacted data."""
        self._traces.append({"name": name, "data": redact(data or {})})

    def record_event(self, event: Event) -> None:
        """Record an event-bus envelope as a counter and trace."""
        self.increment(f"event.{event.type}")
        self.trace(event.type, event.data)

    def snapshot(self) -> dict[str, Any]:
        """Return an isolated snapshot suitable for logs or an API response."""
        return {
            "counters": dict(self._counters),
            "gauges": dict(self._gauges),
            "traces": list(self._traces),
        }
