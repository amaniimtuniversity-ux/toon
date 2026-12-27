"""Small synchronous event bus used for progress and lifecycle events."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class Event:
    """An immutable event envelope."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        "Perform the to dict operation."
        return {
            "type": self.type,
            "data": self.data,
            "timestamp": self.timestamp.isoformat(),
        }


class EventBus:
    """A dependency-injected, synchronous pub/sub bus (no global state)."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[[Event], None]]] = {}

    def subscribe(self, event_type: str, callback: Callable[[Event], None]) -> None:
        "Perform the subscribe operation."
        self._subscribers.setdefault(event_type, []).append(callback)

    def publish(self, event_type: str, data: dict[str, Any] | None = None) -> Event:
        "Perform the publish operation."
        event = Event(event_type, data or {})
        for callback in self._subscribers.get(event_type, []):
            callback(event)
        for callback in self._subscribers.get("*", []):
            if event_type != "*":
                callback(event)
        return event
